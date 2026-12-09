"""FLX-10 BEAT FX section -> Pro Club FX (own ARM64 LV2 build) in Mixxx effect unit 1, slot 1.

Hardware (DDJ-FLX10 manual pp.54-57, 92-98; official MIDI list p.3; MIDI parsed by flxinput.py):
  BEAT FX select knob (14 detents)  -> which effect is loaded (same 14 names as rekordbox: LOW CUT ECHO ... MOBIUS TRI)
  BEAT FX CH select knob            -> where it applies: CH1-4 / MASTER (Mixxx unit routing); MIC = the FLX-10's own
                                       on-board effect (manual p.93), nothing to do here; SAMPLER = Mixxx samplers
  LEVEL/DEPTH knob                  -> the effect's LEVEL/DEPTH (Mixxx meta knob; Pro Club FX links meta -> level)
  BEAT < / BEAT >                   -> beat length 1/16 ... 16 (the LV2 'beat' enumeration = button_parameter1)
  SHIFT + BEAT <                    -> BPM AUTO: effect tempo = the routed deck's live BPM (default)
  SHIFT + BEAT >                    -> TAP: not supported here yet -> stays AUTO (toast says so)
  BEAT FX ON/OFF                    -> effect slot enabled (LED driven by the Mixxx mapping output 0x94 0x47)
  SHIFT + ON/OFF                    -> release: switch off immediately

Mixxx 2.6 facts (probed on the Pi 2026-12-08 with PC ECHO): knobs = bpm (parameter1, NATIVE units 0..300 BPM: Mixxx
`parameterN` is a ControlPotmeter value and the bridge uses engine.setValue; bpm/300 was a bug, 2026-12-08), level
(parameter2, follows meta), knob1, knob2; LV2 enumeration/toggle ports become button parameters: button_parameter1 =
beat index 0..9 (raw). loaded_effect = 1-based index in Mixxx's VISIBLE list = effects.xml order (2.6 prepends
built-ins missing from both lists: keep effects.xml complete, see plugins/proclub_fx_arm64/mixxx/effects.xml).

Audio never depends on this: if core dies the effect simply stays as it was; nothing here is in the audio path.
"""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .flxpanel import FxPanel

UNIT = "[EffectRack1_EffectUnit1]"
SLOT = "[EffectRack1_EffectUnit1_Effect1]"
STATE_FILE = Path("/var/lib/rpi-dj/beatfx.json")

# selector order on the hardware (notes 0x20..0x2D)
FX = (("low_cut_echo", "LOW CUT ECHO"), ("echo", "ECHO"), ("mt_delay", "MT DELAY"), ("spiral", "SPIRAL"),
      ("reverb", "REVERB"), ("trans", "TRANS"), ("enigma_jet", "ENIGMA JET"), ("flanger", "FLANGER"),
      ("phaser", "PHASER"), ("stretch", "STRETCH"), ("slip_roll", "SLIP ROLL"), ("roll", "ROLL"),
      ("mobius_saw", "MOBIUS SAW"), ("mobius_tri", "MOBIUS TRI"))
# Each effect's LV2 'beat' port scale points (lv2/proclub_fx.ttl): button_parameter1 = index into ITS list.
# (Until 2026-12-09 one 1/16..16 index was used for all: "1 beat" set FLANGER to 2, MOBIUS to -2, REVERB to 90 %.)
_B16 = ("1/16", "1/8", "1/4", "1/2", "3/4", "1", "2", "4", "8", "16")
_B16N = ("1/16", "1/8", "1/4", "1/2", "1", "2", "4", "8", "16")
_B64 = ("1/16", "1/8", "1/4", "1/2", "1", "2", "4", "8", "16", "32", "64")
_SIGNED = ("-64", "-32", "-16", "-8", "-4", "-2", "-1", "-1/2", "-1/4", "-1/8", "-1/16",
           "+1/16", "+1/8", "+1/4", "+1/2", "+1", "+2", "+4", "+8", "+16", "+32", "+64")
SCALES = {"low_cut_echo": _B16, "echo": _B16, "mt_delay": _B16, "spiral": _B16,
          "reverb": ("1%", "10%", "25%", "50%", "75%", "90%", "100%"),
          "trans": _B16N, "enigma_jet": _SIGNED, "flanger": _B64, "phaser": _B64, "stretch": _B16N,
          "slip_roll": _B16N, "roll": _B16N, "mobius_saw": _SIGNED, "mobius_tri": _SIGNED}
DEFAULT_BEAT = {"reverb": "50%", "enigma_jet": "+1", "mobius_saw": "+1", "mobius_tri": "+1"}   # others: "1"


def beat_step(scale: tuple, cur: str, step: int) -> str:
    """BEAT < / > (Pioneer): < halves, > doubles the beat value (manual p.94-98); 3/4 is not on that ladder.
    Signed (ENIGMA JET, MOBIUS) and REVERB % walk their list in order (> = towards +64 / 100 %)."""
    ladder = [v for v in scale if v != "3/4"]
    i = ladder.index(cur) if cur in ladder else min(range(len(ladder)), key=lambda k: abs(k - len(ladder) // 2))
    return ladder[max(0, min(len(ladder) - 1, i + (1 if step > 0 else -1)))]
CH_NAMES = {"1": "CH 1", "2": "CH 2", "3": "CH 3", "4": "CH 4", "M": "MASTER", "MIC": "MIC", "SP": "SAMPLER"}
DECK_GROUPS = ("[Channel1]", "[Channel2]", "[Channel3]", "[Channel4]")
SAMPLERS = tuple(f"[Sampler{i}]" for i in range(1, 9))


class BeatFx:
    def __init__(self, link: Any, effect_index: Callable[[str], Optional[int]], say: Callable[[str], None],
                 values: Dict[Tuple[str, str], float], on_air: Callable[[int], bool]) -> None:
        self.link, self.effect_index, self.say, self.v, self.on_air = link, effect_index, say, values, on_air
        self.fx, self.ch, self.level, self.on = 1, "M", 0.5, False     # ECHO, MASTER
        self.beats: Dict[str, str] = {}      # per effect: its current BEAT value label (remembered per effect)
        self.loaded = -1                     # FX index currently loaded in the slot (-1 = unknown / after restart)
        self.last_bpm = -1.0
        self.ok = True                       # False = the effect could not be loaded (list mismatch, LV2 missing)
        self._lock = threading.Lock()
        try:
            s = json.loads(STATE_FILE.read_text())
            self.fx = int(s.get("fx", self.fx)) % len(FX)
            self.ch = s.get("ch", self.ch) if s.get("ch") in CH_NAMES else self.ch
            self.beats = {k: v for k, v in (s.get("beats") or {}).items() if k in SCALES and v in SCALES[k]}
        except (OSError, ValueError, TypeError):
            pass
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self.panel = FxPanel()                   # the FLX-10's own BEAT FX panel text (rekordbox SysEx, flxpanel.py)
        self._panel_sync()
        threading.Thread(target=self._bpm_loop, name="beatfx-bpm", daemon=True).start()
        threading.Thread(target=self._worker, name="beatfx", daemon=True).start()

    # ------------------------------------------------------------------ state
    def state(self) -> Dict[str, Any]:
        return {"fx": FX[self.fx][1], "ch": CH_NAMES[self.ch], "beat": self._beat(), "level": round(self.level, 2),
                "on": self.on, "ok": self.ok}

    def _save(self) -> None:
        try:
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"fx": self.fx, "ch": self.ch, "beats": self.beats}))
            tmp.replace(STATE_FILE)
        except OSError:
            pass

    def _beat(self) -> str:
        k = FX[self.fx][0]
        return self.beats.get(k) or DEFAULT_BEAT.get(k, "1")

    def _beat_index(self) -> float:
        return float(SCALES[FX[self.fx][0]].index(self._beat()))

    def _panel_sync(self) -> None:
        """The FLX-10 FX panel shows what rekordbox would: effect name, beat text, effect BPM."""
        self.panel.update(effect=FX[self.fx][1], beat=self._beat(), bpm=max(0.0, self.last_bpm))

    def _label(self) -> str:
        unit = "" if self._beat().endswith("%") else " BEAT"
        return f"BEAT FX {FX[self.fx][1]} · {self._beat()}{unit} · {CH_NAMES[self.ch]}"

    # ------------------------------------------------------------------ Mixxx side
    def _ensure_loaded(self) -> bool:
        if self.loaded == self.fx:
            return True
        urn = "urn:proclub:fx:" + FX[self.fx][0]
        ix = self.effect_index(urn)
        if not ix:
            self.ok = False
            self.say(f"BEAT FX: {FX[self.fx][1]} not in the Mixxx effect list")
            return False
        self.link.set([(SLOT, "enabled", 0.0), (SLOT, "loaded_effect", ix)])
        time.sleep(0.4)                                  # Mixxx loads the effect + its preset asynchronously
        r = self.link.get([(SLOT, "loaded_effect"), (SLOT, "num_button_parameters")], timeout=0.5)
        if r.get((SLOT, "loaded_effect")) != ix or not r.get((SLOT, "num_button_parameters")):
            self.ok = False
            self.say(f"BEAT FX: could not load {FX[self.fx][1]} (effect list out of step: restart the engine)")
            return False
        self.ok, self.loaded, self.last_bpm = True, self.fx, -1.0
        return True

    def _route(self) -> None:
        sets: List[Tuple[str, str, float]] = []
        for i, g in enumerate(DECK_GROUPS, 1):
            sets.append((UNIT, f"group_{g}_enable", 1.0 if self.ch == str(i) else 0.0))
        sets.append((UNIT, "group_[Master]_enable", 1.0 if self.ch == "M" else 0.0))
        for g in SAMPLERS:
            sets.append((UNIT, f"group_{g}_enable", 1.0 if self.ch == "SP" else 0.0))
        self.link.set(sets)

    def apply(self) -> None:
        """Push the whole Beat FX state to Mixxx (start-up, after a Mixxx restart, after an effect change)."""
        with self._lock:
            if not self._ensure_loaded():
                return
            self._route()
            self.link.set([(UNIT, "enabled", 1.0), (UNIT, "mix", 1.0), (UNIT, "mix_mode", 0.0),
                           (SLOT, "button_parameter1", self._beat_index()), (SLOT, "meta", self.level),
                           (SLOT, "enabled", 1.0 if self.on else 0.0)])
            self._push_bpm(force=True)

    def reset_after_restart(self) -> None:
        """Core start or Mixxx (re)start: Mixxx comes up with its own unit 1 contents -> push ours once it answers."""
        self.loaded, self.on = -1, False

        def later() -> None:
            for _ in range(60):
                time.sleep(3)
                try:
                    if self.link.ping(timeout=1.5):
                        time.sleep(3)                    # let Mixxx finish its controller/effects start-up
                        self.apply()
                        return
                except Exception:                        # noqa: BLE001
                    pass
        threading.Thread(target=later, name="beatfx-apply", daemon=True).start()

    # ------------------------------------------------------------------ BPM follow (AUTO)
    def _source_bpm(self) -> float:
        if self.ch in ("1", "2", "3", "4"):
            return self.v.get((f"[Channel{self.ch}]", "bpm"), 0.0)
        # MASTER / SAMPLER: the sync leader, else the first on-air deck
        for n in range(1, 5):
            if self.v.get((f"[Channel{n}]", "sync_leader"), 0) > 0 and self.v.get((f"[Channel{n}]", "play"), 0) > 0:
                return self.v.get((f"[Channel{n}]", "bpm"), 0.0)
        for n in range(1, 5):
            if self.on_air(n):
                return self.v.get((f"[Channel{n}]", "bpm"), 0.0)
        return 0.0

    def _push_bpm(self, force: bool = False) -> None:
        bpm = self._source_bpm()
        if bpm <= 0 or bpm > 300:
            bpm = 0.0                                    # 0 = the plugin's own auto BPM tracker
        if force or abs(bpm - self.last_bpm) >= 0.05:
            self.last_bpm = bpm
            self.link.set([(SLOT, "parameter1", bpm)])
            self.panel.update(bpm=bpm)

    def _bpm_loop(self) -> None:
        tick = 0
        while True:
            time.sleep(0.5)
            tick += 1
            if self.loaded < 0:
                continue
            try:
                self._push_bpm()
                if tick % 2 == 0:
                    # Mixxx re-enables a slot shortly after loading an effect into it (seen 2026-12-08: Echo left ON on
                    # MASTER after start-up). The FLX-10 ON/OFF state is the truth: enforce it.
                    want = 1.0 if self.on else 0.0
                    got = self.link.get([(SLOT, "enabled")], timeout=0.3).get((SLOT, "enabled"))
                    if got is not None and got != want:
                        self.link.set([(SLOT, "enabled", want)])
            except Exception:                            # noqa: BLE001 -- Mixxx away: retry next tick
                pass

    # ------------------------------------------------------------------ FLX-10 events
    def event(self, ev: tuple) -> None:
        """Called from the core event loop: queue it (loading an effect waits on Mixxx; never block the loop)."""
        if ev[0] == "fx_level":                          # knob turns: only the latest value matters
            self.level = float(ev[1])
        self._q.put(ev)

    def _worker(self) -> None:
        while True:
            ev = self._q.get()
            if ev[0] == "fx_level" and not self._q.empty():
                continue                                 # a newer knob value is queued
            try:
                self._handle(ev)
            except Exception as e:                       # noqa: BLE001 -- a Mixxx hiccup must not kill the worker
                print("beatfx:", ev, e, flush=True)

    def _handle(self, ev: tuple) -> None:
        kind = ev[0]
        if kind != "fx_level":                           # journal trail of what the FLX-10 actually sent
            print("beatfx event:", ev, flush=True)
        if kind == "fx_select":
            i = int(ev[1]) % len(FX)
            if i != self.fx:
                self.fx = i
                self._save()
                self._panel_sync()
                self.apply()
                self.say(self._label())
        elif kind == "fx_ch":
            if ev[1] != self.ch:
                self.ch = ev[1]
                self._save()
                with self._lock:
                    self._route()
                    self._push_bpm(force=True)
                self.say("BEAT FX → MIC: the FLX-10's own on-board effect" if self.ch == "MIC" else self._label())
        elif kind == "fx_level":
            self.level = float(ev[1])
            self.link.set([(SLOT, "meta", self.level)])
        elif kind == "fx_beat":
            k = FX[self.fx][0]
            b = beat_step(SCALES[k], self._beat(), int(ev[1]))
            if b != self._beat():
                self.beats[k] = b
                self._save()
                self._panel_sync()
                if self.loaded == self.fx:
                    self.link.set([(SLOT, "button_parameter1", self._beat_index())])
            self.say(self._label())
        elif kind in ("fx_on", "fx_state"):
            want = (not self.on) if kind == "fx_on" else bool(ev[1])   # fx_state = the FLX-10's absolute ON/OFF
            if want == self.on:
                return
            if want and not self._ensure_loaded():
                return
            self.on = want
            if self.on:
                with self._lock:
                    self._route()
                    self.link.set([(UNIT, "enabled", 1.0), (UNIT, "mix", 1.0),
                                   (SLOT, "button_parameter1", self._beat_index()), (SLOT, "meta", self.level)])
                    self._push_bpm(force=True)
            self.link.set([(SLOT, "enabled", 1.0 if self.on else 0.0)])
            msg = self._label() + (" · ON" if self.on else " · OFF")
            if self.on and self.ch in ("1", "2", "3", "4") and \
                    not self.v.get((f"[Channel{self.ch}]", "play"), 0.0):
                # 2026-12-08 user test: selector left on CH 4 with nothing playing there = "no effect at all"
                msg += f" · DECK {self.ch} IS NOT PLAYING: turn the CH selector to the playing deck or MASTER"
            self.say(msg)
        elif kind == "fx_release":
            self.on = False
            self.link.set([(SLOT, "enabled", 0.0)])
            self.say("BEAT FX released")
        elif kind == "fx_auto":
            self._push_bpm(force=True)
            self.say(f"BEAT FX tempo AUTO · {self.last_bpm:.1f} BPM" if self.last_bpm > 0 else "BEAT FX tempo AUTO")
        elif kind == "fx_tap":
            self.say("BEAT FX TAP is not supported yet · tempo stays AUTO (the deck's BPM)")
