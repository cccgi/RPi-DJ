"""Mix Point Link transition director: pure planning logic (no audio, no Mixxx).

The same plan drives the offline renderer (t_mpl0.py) and, later, the live director on the Pi, which turns it
into bridge commands. Everything is in BEATS OF THE OUTGOING DECK (A), counted from the transition start t0, so
the live version only needs to know A's beat position, never wall-clock time.

Design: plans/MIX-POINT-LINK.md section 4.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .constants import camelot_compatible

DROP_CLASS = {"drop", "chorus", "post_chorus"}
CALM_IN = {"intro", "groove", "instrumental", "breakdown", "break", "bridge"}
CALM_OUT = {"outro", "groove", "instrumental", "breakdown", "break", "bridge"}
MAX_STRETCH = 0.08          # above this tempo gap a long blend sounds stretched -> echo out / cut
PHRASE = 16                 # beats


# ----------------------------------------------------------------------------- track view

class TrackView:
    """What the director needs from one analysed track."""

    def __init__(self, tid: str, bpm: float, beats: np.ndarray, downbeat_sec: float, music_end: float,
                 sections: List[Dict[str, Any]], energy: float, title: str = ""):
        self.id, self.title = tid, title
        self.bpm = float(bpm)
        self.beat = 60.0 / self.bpm
        self.t_first = float(beats[0]) if len(beats) else 0.0
        self.downbeat = float(downbeat_sec)
        self.music_end = float(music_end)
        self.sections = [s for s in sections if s.get("kind") != "trim"]
        self.energy = float(energy)

    # beat index on the constant grid (beat 0 = downbeat, phrases every 16)
    def beat_of(self, t: float) -> float:
        return (t - self.downbeat) / self.beat

    def time_of(self, b: float) -> float:
        return self.downbeat + b * self.beat

    def phrase_snap(self, t: float) -> int:
        return int(PHRASE * round(self.beat_of(t) / PHRASE))

    def beats_left(self, from_beat: int) -> int:
        return int(math.floor(self.beat_of(self.music_end))) - from_beat

    def section_at(self, t: float) -> Optional[Dict[str, Any]]:
        for s in self.sections:
            if s["start_sec"] - 1e-3 <= t < s["end_sec"]:
                return s
        return None


def tempo_match(a_bpm: float, b_bpm: float) -> Tuple[float, float]:
    """Return (multiplier m in {0.5,1,2}, speed s) so B at speed s plays at A's tempo, with B's beat count x m.
    m = 2 means B is half-time against A (87 vs 174): every B beat counts as two A beats."""
    best = None
    for m in (0.5, 1.0, 2.0):
        s = a_bpm / (b_bpm * m)
        if best is None or abs(math.log(s)) < abs(math.log(best[1])):
            best = (m, s)
    return best  # type: ignore[return-value]


# ----------------------------------------------------------------------------- fit / suggestions

def _parse_camelot(k: Any) -> Optional[Tuple[int, str]]:
    s = str(k or "").strip().upper()
    if len(s) < 2 or s[-1] not in "AB" or not s[:-1].isdigit():
        return None
    n = int(s[:-1])
    return (n, s[-1]) if 1 <= n <= 12 else None


def key_relation(key_a: Any, key_b: Any) -> Dict[str, Any]:
    """Graded key fit 0-100 + relation name + smallest key shift (-2..+2 semitones on B) that fixes a clash.
    Port of PulseCrate automix_planner.camelot_compatibility (plans/MIX-POINT-LINK.md section 9)."""
    pa, pb = _parse_camelot(key_a), _parse_camelot(key_b)
    if not pa or not pb:
        return {"score": 55.0, "relation": "unknown", "shift_st": 0}
    (na, ma), (nb, mb) = pa, pb
    cw, dist, same = (nb - na) % 12, min((nb - na) % 12, (na - nb) % 12), ma == mb
    if dist == 0 and same:
        sc, rel = 100.0, "same key"
    elif dist == 0:
        sc, rel = 94.0, "relative major/minor"
    elif dist == 1 and same:
        sc, rel = 91.0, "neighbour"
    elif cw == 2 and same:
        sc, rel = 84.0, "energy boost +2"
    elif dist == 1:
        sc, rel = 78.0, "diagonal"
    elif cw == 7 and same:
        sc, rel = 74.0, "semitone up"
    elif dist == 2 and same:
        sc, rel = 72.0, "energy step -2"
    else:
        sc, rel = max(18.0, 62.0 - dist * 8.0 - (0.0 if same else 6.0)), "clash"
    shift = 0
    if sc < 88.0:
        best = sc
        for st in (-1, 1, -2, 2):
            ns = ((nb - 1 + 7 * st) % 12) + 1
            d = min((ns - na) % 12, (na - ns) % 12)
            s2 = 100.0 if (d == 0 and mb == ma) else 94.0 if d == 0 else 90.0 if (d == 1 and mb == ma) else 50.0
            if s2 - 3.0 * abs(st) > best:
                best, shift = s2 - 3.0 * abs(st), st
    return {"score": sc, "relation": rel, "shift_st": shift}


SUSTAIN_MIN_KEY = 91.0      # sustain profiles hold A's vocal/chords over B's chords: only same/relative/neighbour keys


def fit_score(a_sec: Dict[str, Any], b_sec: Dict[str, Any], a_energy: float, b_energy: float) -> Dict[str, Any]:
    ka, kb = a_sec.get("camelot_key", ""), b_sec.get("camelot_key", "")
    key_ok = bool(ka and kb and camelot_compatible(ka, kb))
    kr = key_relation(ka, kb)
    ea, eb = a_sec.get("energy_score", a_energy), b_sec.get("energy_score", b_energy)
    vocal_clash = bool(a_sec.get("has_vocals") and b_sec.get("has_vocals"))
    a_k, b_k = a_sec["kind"], b_sec["kind"]
    pairing = 2.0 if (a_k in CALM_OUT and b_k in CALM_IN) else 1.5 if (a_k in DROP_CLASS and b_k in DROP_CLASS) else 0.0
    score = 3.0 * key_ok + pairing - 0.5 * abs(ea - eb) - 2.0 * vocal_clash
    return {"score": round(score, 2), "key_ok": key_ok, "key_a": ka, "key_b": kb, "energy_a": ea, "energy_b": eb,
            "vocal_clash": vocal_clash, "key_score": kr["score"], "key_relation": kr["relation"],
            "key_shift_st": kr["shift_st"],
            "a_vocals": bool(a_sec.get("has_vocals")), "b_vocals": bool(b_sec.get("has_vocals"))}


def suggest_in_sections(A: TrackView, a_sec: Dict[str, Any], B: TrackView, top: int = 4) -> List[Dict[str, Any]]:
    """SHIFT+SELECT on the incoming deck: B's sections ranked against A's chosen out-section.
    Only sections in B's first 60 % with at least 8 bars of music after them are offered."""
    out = []
    for s in B.sections:
        if s["start_sec"] > 0.6 * B.music_end or B.beats_left(B.phrase_snap(s["start_sec"])) < 32:
            continue
        f = fit_score(a_sec, s, A.energy, B.energy)
        out.append({**f, "section": s})
    out.sort(key=lambda x: -x["score"])
    return out[:top]


# ----------------------------------------------------------------------------- the plan

# ----------------------------------------------------------------------------- mix profiles (per part)
# Port of PulseCrate NEURAL_MIX_PROFILES (djay-style) + our own styles, one table for both outputs:
#   stems (Mixxx 2.6 stem deck: [ChannelN_StemM] volume) and EQ (any track: low/mid/high + deck volume).
# Per part: (a_at, a_width, b_at, b_width) = where A's part fades OUT / B's part fades IN, as a fraction of the
# window, and how wide the fade is. width <= HARD is a hard switch on a downbeat. All points are snapped to bars.
# "beats": default window length in A beats (0 = instant styles).
HARD = 0.06
PARTS = ("drums", "bass", "other", "vocals")
PROFILES: Dict[str, Dict[str, Any]] = {
    # ours
    "blend":            {"beats": 128, "drums": (.75, .50, .25, .50), "bass": (.50, .02, .50, .02),
                         "other": (.75, .50, .25, .50), "vocals": (.60, .30, .60, .30)},
    "bass_swap":        {"beats": 64,  "drums": (.94, .12, .03, .06), "bass": (.50, .02, .50, .02),
                         "other": (.90, .20, .03, .06), "vocals": (.50, .12, .56, .12)},
    "cut":              {"beats": 0},
    "echo":             {"beats": 0, "echo": True},
    # from PulseCrate / djay (fractions as shipped, then bar-snapped)
    "vocal_sustain":    {"beats": 32, "drums": (.45, .14, .42, .14), "bass": (.50, .04, .50, .04),
                         "other": (.56, .34, .48, .34), "vocals": (.78, .16, .80, .14), "sustain": True},
    "harmonic_sustain": {"beats": 32, "drums": (.48, .10, .45, .10), "bass": (.50, .04, .50, .04),
                         "other": (.80, .24, .44, .32), "vocals": (.22, .10, .62, .16), "sustain": True},
    "vocal_cut":        {"beats": 32, "drums": (.50, .12, .42, .14), "bass": (.50, .04, .50, .04),
                         "other": (.52, .28, .48, .28), "vocals": (.25, .04, .52, .06)},
    "drum_swap":        {"beats": 32, "drums": (.28, .12, .24, .12), "bass": (.50, .04, .50, .04),
                         "other": (.62, .28, .56, .28), "vocals": (.42, .12, .66, .14)},
    "drum_cut":         {"beats": 32, "drums": (.50, .025, .50, .025), "bass": (.50, .025, .50, .025),
                         "other": (.55, .22, .46, .22), "vocals": (.45, .06, .56, .08)},
    "fade":             {"beats": 32, "drums": (.40, .24, .36, .24), "bass": (.50, .06, .50, .06),
                         "other": (.54, .40, .48, .40), "vocals": (.44, .18, .60, .18)},
}
STYLE_NAMES = {"auto": "AUTO", "blend": "BLEND", "bass_swap": "BASS SWAP", "cut": "CUT", "echo": "ECHO OUT",
               "vocal_sustain": "VOCAL SUSTAIN", "harmonic_sustain": "CHORD SUSTAIN", "vocal_cut": "VOCAL CUT",
               "drum_swap": "DRUM SWAP", "drum_cut": "DRUM CUT", "fade": "FADE"}
# With EQ only, some profiles sound the same (no way to split vocals from chords, or kick from bass).
EQ_STYLES = ("auto", "blend", "bass_swap", "vocal_cut", "vocal_sustain", "drum_cut", "echo", "cut")
STEM_STYLES = tuple(STYLE_NAMES)


def _style_auto(a_sec, b_sec, gap, fit, stems: bool = False) -> str:
    drop2 = a_sec["kind"] in DROP_CLASS and b_sec["kind"] in DROP_CLASS
    if gap > MAX_STRETCH:
        return "echo"
    if not fit["key_ok"]:
        return ("drum_cut" if stems else "cut") if drop2 else "echo"
    if drop2:
        return "drum_cut" if stems else "cut"
    if fit["a_vocals"] and fit["b_vocals"]:
        return "vocal_cut"
    if fit["a_vocals"] and fit["key_score"] >= SUSTAIN_MIN_KEY and b_sec["kind"] in CALM_IN | DROP_CLASS:
        return "vocal_sustain"
    if a_sec["kind"] in CALM_OUT and b_sec["kind"] in CALM_IN:
        return "blend"
    return "bass_swap"


def plan(A: TrackView, a_sec: Dict[str, Any], B: TrackView, b_sec: Dict[str, Any], style: str = "auto",
         stems: bool = False, b_vocal_bars: Optional[List[bool]] = None) -> Dict[str, Any]:
    """stems: both decks hold stem files (Mixxx 2.6 stem decks); else EQ output only.
    b_vocal_bars: optional per-bar 'B sings here' flags from B's in-point (PC Demucs per-bar activity, or the
    Pi vocal detector); lets the clash guard time A's vocal exit to the actual bar B's singer comes in."""
    m, s = tempo_match(A.bpm, B.bpm)
    gap = abs(s - 1.0)
    fit = fit_score(a_sec, b_sec, A.energy, B.energy)
    chosen = _style_auto(a_sec, b_sec, gap, fit, stems) if style == "auto" else style
    if chosen not in PROFILES:
        raise ValueError(chosen)

    a_beat0 = A.phrase_snap(a_sec["start_sec"])          # t0 on A's phrase grid
    b_beat0 = B.phrase_snap(b_sec["start_sec"])          # B's in-point on its phrase grid
    a_left = A.beats_left(a_beat0)
    b_left = int(B.beats_left(b_beat0) * m)              # in A beats

    notes: List[str] = []
    prof = PROFILES[chosen]
    if prof.get("sustain") and fit["key_score"] < SUSTAIN_MIN_KEY:
        notes.append(f"KEY WARNING: {STYLE_NAMES[chosen]} holds A over B's chords but keys are "
                     f"{fit['key_a']}/{fit['key_b']} ({fit['key_relation']})")
    n = int(prof["beats"])
    if n:
        while n > 16 and (n > a_left or n > b_left):
            n //= 2
        if n > a_left or n > b_left:
            notes.append(f"not enough music for {STYLE_NAMES[chosen]} (A {a_left}, B {b_left} beats left): echo out instead")
            chosen, n = "echo", 0
        elif gap > MAX_STRETCH:
            notes.append(f"tempo gap {100 * gap:.1f} % > {100 * MAX_STRETCH:.0f} %: B is stretched during the mix")
    if n > 32 and a_sec["kind"] in DROP_CLASS and b_sec["kind"] in DROP_CLASS:
        n = 32
        notes.append("both sections are drops: mix shortened to 8 bars")

    # B keeps A's tempo while both are audible, then (tempo blend) eases back to its own tempo over 8 bars.
    tempo_mode = "sync" if gap <= 0.05 else "tempo_blend"
    b_speed = s if (n or gap <= MAX_STRETCH) else 1.0
    # Tempo Blend: after the mix, sync is released and B's speed eases home (beat from t0, speed factor).
    # The live director sends it as [ChannelN],bpm = B's own bpm x speed (Mixxx keeps the grid in step).
    tempo_ramp = [(float(n), b_speed), (float(n) + 32.0, 1.0)] if (tempo_mode == "tempo_blend" and abs(b_speed - 1) > 1e-4) else []
    st = stem_automation(chosen, n, fit, b_vocal_bars, notes)
    autom = eq_from_stems(st, n, fit, chosen)
    return {
        "style": chosen, "style_name": STYLE_NAMES[chosen], "requested_style": style, "blend_beats": n,
        "output": "stems" if stems else "eq",
        "tempo_mult": m, "b_speed": round(b_speed, 5), "tempo_mode": tempo_mode, "tempo_ramp": tempo_ramp,
        "tempo_gap_pct": round(100 * gap, 2), "a_beat0": a_beat0, "b_beat0": b_beat0,
        "a_t0": round(A.time_of(a_beat0), 4), "b_t0": round(B.time_of(b_beat0), 4),
        "a_section": a_sec.get("label"), "b_section": b_sec.get("label"),
        "a_kind": a_sec["kind"], "b_kind": b_sec["kind"], "fit": fit, "notes": notes,
        "stems": st, "automation": autom,
    }


def _bar(x: float) -> float:
    return 4.0 * round(x / 4.0)


def _part_points(at: float, width: float, n: int, falling: bool) -> List[Tuple[float, float]]:
    """Breakpoints for one part on one deck, bar-snapped. Hard switches land ON a downbeat (0.2-beat ramp ~ the
    20 Hz live tick); soft fades run between bar lines with an equal-power midpoint."""
    hi, lo = (1.0, 0.0) if falling else (0.0, 1.0)
    if width <= HARD:
        c = min(max(_bar(at * n), 0.0), float(n))
        if c <= 0.0:
            return [(0.0, hi), (0.2, lo)]
        if c >= n:
            return [(0.0, hi), (n - 0.2, hi), (float(n), lo)]
        return [(0.0, hi), (c - 0.1, hi), (c + 0.1, lo)]
    s0 = max(0.0, _bar((at - width / 2) * n))
    s1 = min(float(n), max(s0 + 4.0, _bar((at + width / 2) * n)))
    mid = (s0 + s1) / 2
    return [(0.0, hi), (s0, hi), (mid, 0.7071), (s1, lo)]


def stem_automation(style: str, n: int, fit: Dict[str, Any], b_vocal_bars: Optional[List[bool]],
                    notes: List[str]) -> Dict[str, List[Tuple[float, float]]]:
    """Per-part breakpoints (beat from t0, gain 0..1): a_drums..a_vocals, b_drums..b_vocals, a_echo."""
    out: Dict[str, List[Tuple[float, float]]] = {}
    prof = PROFILES[style]
    if n == 0:                       # cut / echo: everything switches on t0
        for p in PARTS:
            out["a_" + p] = [(0.0, 1.0), (0.02, 0.0)]
            out["b_" + p] = [(0.0, 1.0)]
        if prof.get("echo"):
            # echo fed by A's last bar; with stems only vocals+other reach it (drums/bass muted first)
            out["a_echo"] = [(-4.0, 0.0), (-3.98, 1.0), (0.0, 1.0), (0.02, 0.0)]
            out["b_bass"] = [(0.0, 0.0), (4.0, 0.0), (4.5, 1.0)]
        else:
            out["a_echo"] = [(0.0, 0.0)]
        return out
    curves = {p: list(prof[p]) for p in PARTS}
    # Clash guard: A's vocals must be out before the bar where B's singer comes in.
    if fit["a_vocals"] and (b_vocal_bars is not None or fit["b_vocals"]):
        e = next((i for i, v in enumerate(b_vocal_bars) if v), None) if b_vocal_bars is not None else int(curves["vocals"][2] * n / 4)
        if e is not None and e * 4 < n:
            a_end = (curves["vocals"][0] + curves["vocals"][1] / 2) * n
            if a_end > e * 4 - 2:
                if e == 0:
                    notes.append("B sings from its first bar: A's vocals cut on t0 (pick an instrumental B section to avoid this)")
                    curves["vocals"][0], curves["vocals"][1] = 0.0, 0.02
                else:
                    w = min(curves["vocals"][1], 4.0 / n)
                    curves["vocals"][0], curves["vocals"][1] = max(0.0, (e * 4 - 4) / n + w / 2), w
                    notes.append(f"vocal guard: A's vocals out before bar {e + 1}, where B's singer comes in")
    for p in PARTS:
        a_at, a_w, b_at, b_w = curves[p]
        out["a_" + p] = _part_points(a_at, a_w, n, True)
        out["b_" + p] = _part_points(b_at, b_w, n, False)
    out["a_echo"] = [(0.0, 0.0)]
    return out


def eq_from_stems(st: Dict[str, List[Tuple[float, float]]], n: int, fit: Dict[str, Any], style: str
                  ) -> Dict[str, List[Tuple[float, float]]]:
    """Same mix on EQ only (Mixxx 2.5, MP3 decks): low <- bass, mid <- vocals (if that deck has vocals in the
    window) else other, high <- drums (hats/cymbals), deck volume <- loudest part. EQ gains are relative to the
    volume, so volume x EQ follows the part curve."""
    # 0.05-beat resolution: hard switches are 0.2-beat ramps; a coarser grid smeared the bass swap over ~half a beat
    grid = np.round(np.arange(-4.0, max(n, 1) + 4.5, 0.05), 4)
    out: Dict[str, List[Tuple[float, float]]] = {}
    for d in ("a", "b"):
        voc = fit[d + "_vocals"]
        c = {p: curve(st[f"{d}_{p}"], grid) for p in PARTS}
        mid_src = c["vocals"] if voc else c["other"]
        if voc:      # chords live in the mids too: the mid band follows whichever leaves later / arrives earlier
            mid_src = np.maximum(c["vocals"], c["other"]) if d == "a" and style != "vocal_cut" else c["vocals"]
        vol = np.maximum.reduce([c["drums"], c["bass"], c["other"], c["vocals"]])
        safe = np.maximum(vol, 1e-3)
        audible = vol > 1e-3
        bands = {"vol": vol}
        for name, src in (("low", c["bass"]), ("mid", mid_src), ("high", c["drums"])):
            # While the deck is silent its bands already sit at the values they will have when it becomes audible
            # (B's bass is killed BEFORE B's volume comes up; the live test showed B's low EQ ramping 1 -> 0 while
            # the volume ramped 0 -> 1, leaking ~50 ms of bassline). Silent after audible: hold the last value.
            bands[name] = _fill_silent(np.where(audible, src / safe, np.nan))
        bands = {k: np.nan_to_num(v, nan=1.0) for k, v in bands.items()}
        for k, v in bands.items():
            out[f"{d}_{k}"] = _compress(grid, np.clip(v, 0.0, 1.0))
    out["a_echo"] = st["a_echo"]
    return out


def _fill_silent(y: np.ndarray) -> np.ndarray:
    """NaN = deck silent: back-fill from the next audible value, then forward-fill the tail."""
    y = y.copy()
    idx = np.where(~np.isnan(y))[0]
    if idx.size == 0:
        return y
    nxt = np.searchsorted(idx, np.arange(y.size))           # next audible index for each point
    fill = np.where(nxt < idx.size, y[idx[np.minimum(nxt, idx.size - 1)]], y[idx[-1]])
    return np.where(np.isnan(y), fill, y)


def _compress(x: np.ndarray, y: np.ndarray, tol: float = 0.01) -> List[Tuple[float, float]]:
    """Fewest breakpoints whose straight segments stay within tol of EVERY original point (greedy).
    (The old version only checked one neighbour, so a slow curve collapsed into one straight line.)"""
    pts = [(float(x[0]), round(float(y[0]), 4))]
    i0, n = 0, len(x)
    while i0 < n - 1:
        j = i0 + 1
        while j + 1 < n:
            seg = slice(i0, j + 2)
            lin = y[i0] + (y[j + 1] - y[i0]) * (x[seg] - x[i0]) / (x[j + 1] - x[i0])
            if np.max(np.abs(y[seg] - lin)) > tol:
                break
            j += 1
        pts.append((float(x[j]), round(float(y[j]), 4)))
        i0 = j
    return pts


def curve(points: List[Tuple[float, float]], beats: np.ndarray) -> np.ndarray:
    xs = np.array([p[0] for p in points], dtype=np.float64)
    ys = np.array([p[1] for p in points], dtype=np.float64)
    return np.interp(beats, xs, ys).astype(np.float32)
