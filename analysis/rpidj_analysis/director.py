"""Live transition director: turns an mpl.plan into Mixxx control values, tick by tick (pure logic, no I/O).

rpi-dj-core calls `prepare()` once (when LINK arms / Automix pre-loads), then `tick(a_beat)` at 20 Hz with deck A's
position in beats from the plan's t0 (negative before the mix), and sends the returned (group, key, value)
commands over the engine bridge (patch 0005). It never reads wall-clock time, so a paused / nudged deck keeps the
automation in step.

Outputs (plans/MIX-POINT-LINK.md sections 4, 9, 10):
  - stems=True  (both decks hold stem files, Mixxx 2.6): [ChannelN_StemM],volume  M = 1 drums, 2 bass, 3 other, 4 vocals
  - stems=False (Mixxx 2.5 / MP3): [ChannelN],volume + EQ [EqualizerRack1_[ChannelN]_Effect1] parameter1/2/3
  - Echo Out on its own effect unit (unit 4, NOT unit 1 which the FLX-10 FX section drives)
  - B starts with sync + quantize so Mixxx lands its in-point exactly on A's beat; play is sent 1/4 beat early
  - Tempo Blend: after the mix, sync off and B's bpm eases to its own tempo (plan['tempo_ramp'])
  - Soft takeover: once the DJ touches a control the director owns, `release()` it and it is never written again
  - The crossfader is never automated (the DJ's hardware crossfader would fight it).
Control names are stock Mixxx 2.5 (stems: 2.6); verify on the pinned build in bench tests T-MPL1 / V7.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from .mpl import PARTS, curve

Cmd = Tuple[str, str, float]
EQ = {"low": "parameter1", "mid": "parameter2", "high": "parameter3"}
STEM = {"drums": 1, "bass": 2, "other": 3, "vocals": 4}
ECHO_UNIT = "[EffectRack1_EffectUnit4]"
ECHO_SLOT = "[EffectRack1_EffectUnit4_Effect1]"
ECHO_MIX = 0.65
EPS = 0.004                     # don't resend values that moved less than this


def eq_group(ch: str) -> str:
    return f"[EqualizerRack1_{ch}_Effect1]"


def stem_group(ch: str, part: str) -> str:
    return f"[{ch.strip('[]')}_Stem{STEM[part]}]"


class Director:
    def __init__(self, plan: Dict[str, Any], a_group: str = "[Channel1]", b_group: str = "[Channel2]",
                 b_native_bpm: Optional[float] = None, three_stem: bool = False, echo_index: Optional[int] = None):
        """echo_index: 1-based index of Mixxx's Echo in the visible effects list (find it once at startup with
        mixxx_bridge.find_effect(knobs=4, buttons=2)). Without it unit 4 may be EMPTY and Echo Out is a plain
        cut (seen live on the Pi: the unit had no effect loaded)."""
        self.p = plan
        self.echo_index = echo_index
        self.uses_echo = any(v > 0.01 for _, v in plan["automation"].get("a_echo", []))
        self.a, self.b = a_group, b_group
        self.stems = plan.get("output") == "stems"
        self.three = three_stem
        self.n = float(plan["blend_beats"])
        self.b_bpm = b_native_bpm
        self.released: Set[Tuple[str, str]] = set()
        self.sent: Dict[Tuple[str, str], float] = {}
        self.started = self.finished = self.ended = False
        self.echo_on = False
        ramp = plan.get("tempo_ramp") or []
        # B's curves can run past n (echo: B's bass comes in 1 bar after the drop): keep driving B until its last point
        src = plan["stems"] if self.stems else plan["automation"]
        self.b_end = max([self.n] + [pts[-1][0] for k, pts in src.items() if k.startswith("b_") and pts])
        self.b_done = False
        self.end_beat = max(self.b_end, ramp[-1][0] if ramp else self.n) + 0.5

    # ---- soft takeover
    def release(self, group: str, key: str) -> None:
        """The DJ touched this control: hand it back for good."""
        self.released.add((group, key))

    def _set(self, out: List[Cmd], group: str, key: str, v: float, force: bool = False) -> None:
        k = (group, key)
        if k in self.released:
            return
        if force or k not in self.sent or abs(self.sent[k] - v) > EPS:
            self.sent[k] = v
            out.append((group, key, round(float(v), 4)))

    # ---- once, before the mix
    def prepare(self, b_duration_sec: float) -> List[Cmd]:
        """Cue B at its in-point, armed with sync + quantize + keylock, all parts / bands at their start values."""
        out: List[Cmd] = []
        for key, v in (("quantize", 1.0), ("keylock", 1.0), ("sync_enabled", 1.0),
                       ("playposition", self.p["b_t0"] / max(b_duration_sec, 1e-3))):
            self._set(out, self.b, key, v, force=True)
        out += self._levels(-8.0, force=True)
        if self.uses_echo and self.echo_index:
            self._set(out, ECHO_SLOT, "loaded_effect", float(self.echo_index), force=True)
            self._set(out, ECHO_SLOT, "enabled", 1.0, force=True)
            self._set(out, ECHO_UNIT, f"group_{self.a}_enable", 0.0, force=True)   # armed, not yet fed
        return out

    # ---- every tick
    def tick(self, a_beat: float, b_beat: Optional[float] = None) -> List[Cmd]:
        """a_beat: A's position in beats from t0. b_beat: B's position in A beats from its in-point
        ((B time - b_t0) / B beat x tempo_mult). After the mix the director stops A, so A's clock freezes; from
        then on B's clock drives the rest (B's late curves, echo tail, tempo ramp). Without b_beat the director
        can never finish (found live on the Pi, T-MPL1 2026-12-08)."""
        out: List[Cmd] = []
        if self.finished:
            return out
        if self.ended and b_beat is not None:
            a_beat = b_beat
        if not self.started and a_beat >= -0.25:
            self._set(out, self.b, "play", 1.0, force=True)
            self.started = True
        if not self.ended:
            out += self._levels(a_beat)
        elif not self.b_done:
            if a_beat >= self.b_end:
                out += self._levels(self.b_end + 1.0, force=True, sides=("b",))
                self.b_done = True
            else:
                out += self._levels(a_beat, sides=("b",))
        # echo send on its own unit
        e = float(curve(self.p["automation"]["a_echo"], np.array([a_beat]))[0])
        if e > 0.01 and not self.echo_on and not self.ended:
            self._set(out, ECHO_UNIT, f"group_{self.a}_enable", 1.0, force=True)
            self._set(out, ECHO_UNIT, "mix", ECHO_MIX)
            self.echo_on = True
        # end of the mix: stop A, reset its controls, release B's sync for the tempo ramp
        if a_beat >= self.n + 0.02 and not self.ended:
            # land every curve on its end value first: a switch AT beat n may sit between two 20 Hz ticks
            out += self._levels(self.n + 1.0, force=True, sides=("a",))
            if self.b_end <= self.n:
                out += self._levels(self.n + 1.0, force=True, sides=("b",))
                self.b_done = True
            self.ended = True
            self._set(out, self.a, "play", 0.0, force=True)
            out += self._reset_a()
            if self.p.get("tempo_ramp"):
                self._set(out, self.b, "sync_enabled", 0.0, force=True)
        if self.echo_on and a_beat >= self.n + 16:            # let the tail ring 4 bars, then free the unit
            self._set(out, ECHO_UNIT, f"group_{self.a}_enable", 0.0, force=True)
            self.echo_on = False
        ramp = self.p.get("tempo_ramp")
        if ramp and self.b_bpm and a_beat >= ramp[0][0]:
            sp = float(np.interp(a_beat, [ramp[0][0], ramp[-1][0]], [ramp[0][1], ramp[-1][1]]))
            self._set(out, self.b, "bpm", self.b_bpm * sp)
        if a_beat >= self.end_beat and not self.echo_on:
            self.finished = True
        return out

    def done(self) -> bool:
        return self.finished

    # ---- helpers
    def _levels(self, beat: float, force: bool = False, sides: Tuple[str, ...] = ("a", "b")) -> List[Cmd]:
        out: List[Cmd] = []
        x = np.array([beat])
        decks = [(s, ch) for s, ch in (("a", self.a), ("b", self.b)) if s in sides]
        if self.stems:
            st = self.p["stems"]
            for side, ch in decks:
                for part in PARTS:
                    src = "bass" if (self.three and part == "other") else part
                    self._set(out, stem_group(ch, part), "volume", float(curve(st[f"{side}_{src}"], x)[0]), force)
        else:
            au = self.p["automation"]
            for side, ch in decks:
                self._set(out, ch, "volume", float(curve(au[f"{side}_vol"], x)[0]), force)
                for band, key in EQ.items():
                    self._set(out, eq_group(ch), key, float(curve(au[f"{side}_{band}"], x)[0]), force)
        return out

    def _reset_a(self) -> List[Cmd]:
        """A is stopped: put its volume / EQ / stems back to normal so the next track starts clean."""
        out: List[Cmd] = []
        if self.stems:
            for part in PARTS:
                self._set(out, stem_group(self.a, part), "volume", 1.0, force=True)
        else:
            self._set(out, self.a, "volume", 1.0, force=True)
            for key in EQ.values():
                self._set(out, eq_group(self.a), key, 1.0, force=True)
        return out
