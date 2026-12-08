"""Automix 2.0 = the Mix Point Link director with nobody pressing SELECT (plans/MIX-POINT-LINK.md sections 9-10).

One director (mpl.plan), two front doors: Mix Point Link (the DJ picks the sections) and Automix (this module
picks the out-section, the next track and its in-section). Also: Smart Match browser sort (port of PulseCrate
score_deck_b_candidates) and per-bar vocal flags for the vocal clash guard.

Track dicts (library rows): id, title, artist, bpm, energy, key (longest), key_first, key_last, sections, and for
the director a TrackView (mpl.TrackView). Pure logic; no audio, no Mixxx.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from . import mpl


# ----------------------------------------------------------------------------- Smart Match

def smart_match(deck: Dict[str, Any], tracks: Sequence[Dict[str, Any]], limit: int = 30) -> List[Dict[str, Any]]:
    """Rank tracks to play after `deck`: its mix-out key -> their mix-in key (graded), tempo (0.5/1/2x aware),
    and an energy lift of -0.5..+1.5. Weights from PulseCrate: key 0.50, tempo 0.32, energy 0.18."""
    ka = deck.get("key_last") or deck.get("key")
    ea = float(deck.get("energy") or 5.0)
    out = []
    for t in tracks:
        if t.get("id") == deck.get("id") or not t.get("bpm"):
            continue
        kr = mpl.key_relation(ka, t.get("key_first") or t.get("key"))
        _, s = mpl.tempo_match(float(deck["bpm"]), float(t["bpm"]))
        gap = abs(s - 1.0)
        if gap <= 0.02:
            tempo = 100.0
        elif gap <= 0.05:
            tempo = 90.0 - (gap - 0.02) * 500.0
        elif gap <= 0.10:
            tempo = 75.0 - (gap - 0.05) * 700.0
        else:
            tempo = max(10.0, 40.0 - (gap - 0.10) * 200.0)
        de = float(t.get("energy") or 5.0) - ea
        energy = 96.0 if -0.5 <= de <= 1.5 else max(30.0, 92.0 - abs(de - 0.5) * 14.0)
        score = 0.50 * kr["score"] + 0.32 * tempo + 0.18 * energy
        out.append({"id": t["id"], "score": round(score, 1), "key_score": kr["score"], "key_relation": kr["relation"],
                    "key_shift_st": kr["shift_st"], "tempo_gap_pct": round(100 * gap, 1), "energy_delta": round(de, 1)})
    out.sort(key=lambda x: (-x["score"], x["tempo_gap_pct"]))
    return out[:limit]


# ----------------------------------------------------------------------------- section picks

def auto_out_section(A: mpl.TrackView, from_sec: float = 0.0) -> Optional[Dict[str, Any]]:
    """Where A should mix out: the first calm section (outro / breakdown / groove) in A's last 45 % that still has
    >= 8 bars of music after its phrase start and starts after `from_sec` (the play position); else the last
    section that fits."""
    cands = [s for s in A.sections if s["start_sec"] >= max(from_sec, 0.55 * A.music_end)
             and A.beats_left(A.phrase_snap(s["start_sec"])) >= 32]
    calm = [s for s in cands if s["kind"] in mpl.CALM_OUT]
    if calm:
        return calm[0]
    if cands:
        return cands[-1]
    later = [s for s in A.sections if s["start_sec"] >= from_sec and A.beats_left(A.phrase_snap(s["start_sec"])) >= 16]
    return later[-1] if later else None


def plan_next(A: mpl.TrackView, B: mpl.TrackView, from_sec: float = 0.0, style: str = "auto", stems: bool = False,
              a_sec: Optional[Dict[str, Any]] = None, b_sec: Optional[Dict[str, Any]] = None,
              b_vocal_bars: Optional[List[bool]] = None) -> Optional[Dict[str, Any]]:
    """Plan A -> B. Any side the DJ picked (Mix Point Link) is used as is; the rest is chosen here."""
    a_sec = a_sec or auto_out_section(A, from_sec)
    if a_sec is None:
        return None
    if b_sec is None:
        sug = mpl.suggest_in_sections(A, a_sec, B)
        if not sug:
            return None
        b_sec = sug[0]["section"]
    p = mpl.plan(A, a_sec, B, b_sec, style=style, stems=stems, b_vocal_bars=b_vocal_bars)
    p["a_section_dict"], p["b_section_dict"] = a_sec, b_sec
    return p


def plan_queue(views: Sequence[mpl.TrackView], style: str = "auto", stems: bool = False) -> List[Dict[str, Any]]:
    """Plan every transition of a queue in order (Automix set preview). Each B mixes out after its own in-point."""
    plans: List[Dict[str, Any]] = []
    from_sec = 0.0
    for A, B in zip(views[:-1], views[1:]):
        p = plan_next(A, B, from_sec=from_sec, style=style, stems=stems)
        plans.append(p or {"style": None, "notes": [f"no plan for {A.id} -> {B.id}"]})
        # B's own mix-out must come after where B came in + the mix
        # blend_beats counts A beats; with tempo_mult m every B beat is m A beats
        from_sec = (p["b_t0"] + p["blend_beats"] / p["tempo_mult"] * B.beat) if p else 0.0
    return plans


# ----------------------------------------------------------------------------- per-bar vocal flags

def bar_vocal_flags(feat: Dict[str, Any], sections: Sequence[Dict[str, Any]], thr: float = 0.35) -> List[bool]:
    """Pi-quick per-bar 'someone sings' from our stem-free vocal envelope (feature dict: vocal_env, vocal_fps,
    beats). Bar = 4 beats from the downbeat (beats[0]).
    A bar counts only inside a section the validated classifier marked has_vocals: the envelope is scaled to the
    track's own p95, so on an instrumental track it alone would flag bars anyway. thr (fraction of p95) then finds
    WHERE in that section the singer is. Uncalibrated; the PC path should store per-bar Demucs vocal activity."""
    env = np.asarray(feat["vocal_env"], dtype=np.float32)
    fps = float(feat["vocal_fps"])
    ref = max(float(np.percentile(env, 95)) if env.size else 0.0, 1e-6)
    beats = np.asarray(feat["beats"], dtype=np.float64)
    voc_secs = [(s["start_sec"], s["end_sec"]) for s in sections if s.get("has_vocals")]
    out = []
    for i in range(0, len(beats) - 4, 4):
        mid = 0.5 * (beats[i] + beats[i + 4])
        if not any(a <= mid < b for a, b in voc_secs):
            out.append(False)
            continue
        a, b = int(beats[i] * fps), int(beats[i + 4] * fps)
        seg = env[a:b]
        out.append(bool(seg.size and float(np.mean(seg)) / ref >= thr))
    return out


def bars_from(flags: List[bool], downbeat: float, beat: float, t0: float, n_bars: int) -> List[bool]:
    """Slice per-bar flags starting at time t0 (B's in-point) for the director's clash guard."""
    i0 = int(round((t0 - downbeat) / (4 * beat)))
    return [flags[i] if 0 <= i < len(flags) else False for i in range(i0, i0 + n_bars)]
