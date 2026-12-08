"""Phrase tools: phrase lines, Phrase Meter, Phrase Sync, Phrase Loop / Section Loop (pure logic, no audio).

Port of PulseCrate automix_planner (compute_phrase_lines, compute_phrase_sync_offset, snap_phrase_loop) and the
djay-derived spec (docs/PHRASE_SYNC_LOOPING_AND_AUTOMIX2_SPEC.md), with the fixes from plans/MIX-POINT-LINK.md
section 9:
  - every position is on OUR constant beat grid (downbeat + k * beat), so phrase lines are bar-exact;
  - the Phrase Sync jump is a WHOLE number of beats (a float jump after beatsync would break the beat lock);
  - a phrase loop always CONTAINS the play position (PulseCrate snapped to the nearest line, which can be ahead).
Commands are returned as (group, key, value) tuples for the engine bridge (patch 0005). Mixxx control names are
the stock 2.5 ones; check them on the pinned build (bench test).
Sections are the analyzer's / PulseCrate's segment dicts: kind, label, start_sec, end_sec, has_vocals, camelot_key.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

Cmd = Tuple[str, str, float]

SECTION_NAMES = {"intro": "INTRO", "buildup": "BUILD", "drop": "DROP", "verse": "VERSE", "chorus": "CHORUS",
                 "breakdown": "BREAK", "break": "BREAK", "groove": "GROOVE", "outro": "OUTRO", "bridge": "BRIDGE",
                 "instrumental": "INSTR", "post_chorus": "POST-CHORUS"}


class Grid:
    """Constant 4/4 grid of one track: beat k is at downbeat + k * beat (k may be negative)."""

    def __init__(self, bpm: float, downbeat_sec: float, duration_sec: float, phrase_offset_beats: int = 0):
        self.bpm = float(bpm)
        self.beat = 60.0 / self.bpm
        self.downbeat = float(downbeat_sec)
        self.duration = float(duration_sec)
        self.phrase0 = int(phrase_offset_beats)          # first phrase line, in beats after the downbeat

    def beat_at(self, t: float) -> float:
        return (t - self.downbeat) / self.beat

    def time_at(self, b: float) -> float:
        return self.downbeat + b * self.beat

    def bar_snap(self, t: float) -> float:
        return self.time_at(4.0 * round(self.beat_at(t) / 4.0))


def _musical(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [s for s in sections if str(s.get("kind", "")).lower() != "trim"]


def section_at(sections: List[Dict[str, Any]], t: float) -> Optional[Dict[str, Any]]:
    for s in _musical(sections):
        if s["start_sec"] - 1e-3 <= t < s["end_sec"]:
            return s
    return None


# ----------------------------------------------------------------------------- phrase lines

def phrase_lines(sections: List[Dict[str, Any]], g: Grid, phrase_bars: int = 8) -> List[Dict[str, Any]]:
    """Phrase lines anchored to section starts (bar-snapped), then every `phrase_bars` inside each section.
    Without sections: every phrase_bars from the grid's phrase offset."""
    plen = 4 * max(1, int(phrase_bars))
    lines: List[Dict[str, Any]] = []
    secs = _musical(sections)

    def add(t: float, label: str, kind: str, boundary: bool) -> None:
        if t < -1e-3 or t > g.duration - 0.25:
            return
        if lines and abs(t - lines[-1]["time_sec"]) < 2.0 * g.beat:
            if boundary and not lines[-1]["is_section_boundary"]:
                lines.pop()                                    # a section start beats a plain phrase line
            else:
                return
        lines.append({"time_sec": round(t, 4), "beat": int(round(g.beat_at(t))), "label": label, "kind": kind,
                      "is_section_boundary": boundary})

    if secs:
        for s in secs:
            kind = str(s.get("kind") or "groove").lower()
            name = SECTION_NAMES.get(kind, kind.upper())
            b0, b_end = round(g.beat_at(g.bar_snap(s["start_sec"]))), g.beat_at(s["end_sec"])
            add(g.time_at(b0), name, kind, True)
            k = 1
            while b0 + k * plen < b_end - 6:                       # no line in the last 1.5 bars of a section
                add(g.time_at(b0 + k * plen), f"{name} +{k * phrase_bars}", kind, False)
                k += 1
    else:
        b = g.phrase0
        while g.time_at(b) < g.duration - g.beat * 4:
            add(g.time_at(b), f"PHRASE {1 + (b - g.phrase0) // plen}", "groove", b == g.phrase0)
            b += plen
    return lines


# ----------------------------------------------------------------------------- phrase meter

def phrase_meter(t: float, sections: List[Dict[str, Any]], g: Grid, phrase_bars: int = 8) -> Dict[str, Any]:
    """Live readout for the deck view: 'BAR 5/8 · 4 BARS → DROP'."""
    lines = phrase_lines(sections, g, phrase_bars)
    cur = None
    for ln in lines:
        if ln["time_sec"] <= t + 1e-3:
            cur = ln
        else:
            break
    b = g.beat_at(t)
    start_b = g.phrase0 if cur is None else cur["beat"]
    into = b - start_b
    bar = int(math.floor(into / 4.0)) % max(1, phrase_bars) + 1 if into >= 0 else 1
    beat_in_bar = int(math.floor(b)) % 4 + 1
    nxt = next((s for s in _musical(sections) if s["start_sec"] > t + 1e-3), None)
    out: Dict[str, Any] = {"bar": bar, "of": phrase_bars, "beat": beat_in_bar,
                           "section": SECTION_NAMES.get(str((section_at(sections, t) or {}).get("kind", "")), "")}
    if nxt is not None:
        bars_to = max(0, int(math.ceil((g.beat_at(g.bar_snap(nxt["start_sec"])) - b) / 4.0 - 1e-6)))
        out.update({"next": SECTION_NAMES.get(nxt["kind"], nxt["kind"].upper()), "bars_to_next": bars_to})
        out["text"] = f"BAR {bar}/{phrase_bars} · {bars_to} BARS → {out['next']}"
    else:
        out["text"] = f"BAR {bar}/{phrase_bars}"
    return out


# ----------------------------------------------------------------------------- phrase sync

def phrase_sync(master_t: float, master_secs: List[Dict[str, Any]], gm: Grid,
                slave_t: float, slave_secs: List[Dict[str, Any]], gs: Grid,
                slave_group: str = "[Channel2]", phrase_bars: int = 8) -> Dict[str, Any]:
    """Jump the slave deck so both decks are at the same place in their phrases (djay DJPhraseSyncCalculator).
    Phase inside the phrase is counted from each deck's current section start (bar-snapped), so 'bar 3 of the
    drop' meets 'bar 3 of the intro'. Result: whole-beat jump + bridge commands (beatsync first)."""
    P = 4 * max(1, int(phrase_bars))

    def phase(t: float, secs: List[Dict[str, Any]], g: Grid) -> Tuple[float, str]:
        s = section_at(secs, t) or (_musical(secs)[0] if _musical(secs) else None)
        anchor = g.beat_at(g.bar_snap(s["start_sec"])) if s else g.phrase0
        return (g.beat_at(t) - anchor) % P, SECTION_NAMES.get(str((s or {}).get("kind", "")), "GRID")

    pm, lm = phase(master_t, master_secs, gm)
    ps, ls = phase(slave_t, slave_secs, gs)
    delta = int(round(((pm - ps + P / 2) % P) - P / 2))          # whole beats, in [-P/2, P/2]
    cmds: List[Cmd] = [(slave_group, "beatsync", 1.0)]
    if delta:
        cmds += [(slave_group, "beatjump_size", float(abs(delta))),
                 (slave_group, "beatjump_forward" if delta > 0 else "beatjump_backward", 1.0)]
    return {"delta_beats": delta, "master_bar": int(pm // 4) + 1, "slave_bar": int(((ps + delta) % P) // 4) + 1,
            "master_section": lm, "slave_section": ls, "commands": cmds}


def phrase_nudge(slave_group: str, bars: int) -> List[Cmd]:
    """±1 bar (or more) on the slave deck, keeping the beat lock."""
    if not bars:
        return []
    return [(slave_group, "beatjump_size", 4.0 * abs(bars)),
            (slave_group, "beatjump_forward" if bars > 0 else "beatjump_backward", 1.0)]


# ----------------------------------------------------------------------------- phrase loop

def phrase_loop(t: float, sections: List[Dict[str, Any]], g: Grid, loop_bars: int = 8, section_mode: bool = False,
                group: str = "[Channel1]", sample_rate: int = 44100, loop_active: bool = False) -> Dict[str, Any]:
    """loop_active: a loop is already on (Mixxx [ChannelN],loop_enabled); the new bounds are just moved, because
    reloop_toggle would switch it off."""
    out = _phrase_loop(t, sections, g, loop_bars, section_mode, group, sample_rate)
    if loop_active:
        out["commands"] = [c for c in out["commands"] if c[1] != "reloop_toggle"]
    return out


def _phrase_loop(t: float, sections: List[Dict[str, Any]], g: Grid, loop_bars: int, section_mode: bool,
                 group: str, sample_rate: int) -> Dict[str, Any]:
    """Loop that CONTAINS position t and is phrase-aligned: loop-in = last phrase line at/before t, moved forward
    in whole loop lengths. section_mode loops the whole current section (bar-snapped ends).
    Mixxx loop positions are in samples (frames x 2 for stereo) — confirm on the pinned build."""
    if section_mode:
        s = section_at(sections, t)
        if s is not None:
            a, b = g.bar_snap(s["start_sec"]), g.bar_snap(s["end_sec"])
            if b <= a:
                b = a + 4 * g.beat
            bars = int(round((b - a) / (4 * g.beat)))
            return _loop_out(a, b, bars, f"SECTION LOOP · {SECTION_NAMES.get(s['kind'], s['kind'].upper())} ({bars} bars)",
                             group, sample_rate)
    L = 4 * max(1, int(loop_bars))
    lines = [ln for ln in phrase_lines(sections, g, max(4, min(16, loop_bars))) if ln["time_sec"] <= t + 1e-3]
    anchor_b = lines[-1]["beat"] if lines else g.phrase0
    b = g.beat_at(t)
    in_b = anchor_b + L * math.floor((b - anchor_b) / L)
    a = max(g.time_at(in_b), 0.0)
    return _loop_out(a, a + L * g.beat, int(loop_bars), f"PHRASE LOOP {loop_bars} bars", group, sample_rate)


def _loop_out(a: float, b: float, bars: int, label: str, group: str, sr: int) -> Dict[str, Any]:
    s_in, s_out = 2 * int(round(a * sr)), 2 * int(round(b * sr))
    return {"loop_in_sec": round(a, 4), "loop_out_sec": round(b, 4), "bars": bars, "label": label,
            "commands": [(group, "loop_start_position", float(s_in)), (group, "loop_end_position", float(s_out)),
                         (group, "reloop_toggle", 1.0)]}


def exit_loop_on_jump(target_sec: float, loop_in: float, loop_out: float, loop_enabled: bool,
                      group: str = "[Channel1]") -> List[Cmd]:
    """djay ExitLoopWhenJumpingOutsideOfLoop: a hot cue / needle jump outside the active loop ends the loop."""
    if loop_enabled and not (loop_in - 1e-3 <= target_sec < loop_out):
        return [(group, "loop_exit", 1.0)]
    return []
