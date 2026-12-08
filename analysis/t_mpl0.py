"""T-MPL0: offline test of the Mix Point Link transition director (plans/MIX-POINT-LINK.md section 7).

For 200 random track pairs from the T0 validation set (features cached in t0_out/), it:
  1. picks an out-section on A and an in-section on B (140 pairs "auto": auto Mix Out + top suggestion;
     60 pairs "any": random sections, like a DJ picking whatever they want),
  2. plans the transition with rpidj_analysis.mpl,
  3. renders it (Rubber Band time-stretch like Mixxx's key lock, 3-band EQ + volume automation, echo),
  4. measures: beat phase error between the two decks, bassline overlap, bar alignment against PulseCrate's own
     downbeats (an independent reference), key fit and style choice.
10 transitions are also rendered as 44.1 kHz stereo MP3s to listen to.

    python t_mpl0.py run [--workers 10] [--pairs 200]
Outputs: renders/t_mpl0/*.mp3 + index.md, t_mpl0_results.json, docs/research/t-mpl0.md
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import scipy.signal as sps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rpidj_analysis import automix, mpl, rules  # noqa: E402

CACHE = HERE / "t0_out"
PARAMS = json.loads((HERE / "t0_params.json").read_text(encoding="utf-8"))
RENDER_DIR = HERE / "renders" / "t_mpl0"
RESULTS = HERE / "t_mpl0_results.json"
REPORT = HERE.parent / "docs" / "research" / "t-mpl0.md"
PC_DB = "file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro"
PRE_BEATS, POST_BEATS = 32, 32


# ----------------------------------------------------------------------------- data

def load_tracks() -> Dict[str, Dict[str, Any]]:
    con = sqlite3.connect(PC_DB, uri=True)
    con.row_factory = sqlite3.Row
    pc = {r["id"]: dict(r) for r in con.execute("select id, file_path, artist, title, bpm, downbeat_sec from tracks")}
    out = {}
    for p in sorted(CACHE.glob("*.pkl")):
        f = pickle.load(open(p, "rb"))
        r = rules.analyze(f, PARAMS)
        pid = p.stem
        if pid not in pc or not r["sections"]:
            continue
        out[pid] = {"feat": {k: f[k] for k in ("path", "bpm", "beats", "downbeat_sec", "music_end", "duration_sec")},
                    "sections": r["sections"], "cues": r["cues"], "energy": r["energy"], "pc": pc[pid]}
    return out


def view(tid: str, t: Dict[str, Any]) -> mpl.TrackView:
    f = t["feat"]
    title = f"{t['pc'].get('artist') or ''} - {t['pc'].get('title') or ''}".strip(" -")
    return mpl.TrackView(tid, f["bpm"], f["beats"], f["downbeat_sec"], f["music_end"], t["sections"], t["energy"], title)


def auto_out_section(A: mpl.TrackView, t: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    mo = [c for c in t["cues"] if c["name"].startswith("Mix Out")]
    if mo:
        s = A.section_at(mo[0]["time_sec"])
        if s and A.beats_left(A.phrase_snap(s["start_sec"])) >= 16:
            return s
    cands = [s for s in A.sections if s["start_sec"] > 0.5 * A.music_end and A.beats_left(A.phrase_snap(s["start_sec"])) >= 16]
    calm = [s for s in cands if s["kind"] in mpl.CALM_OUT]
    return (calm or cands or [None])[-1]


def track_row(tid: str, t: Dict[str, Any]) -> Dict[str, Any]:
    """Library row for Smart Match: first / last musical section keys stand in for Fluid Key in / out."""
    mus = [s for s in t["sections"] if s["kind"] != "trim"] or t["sections"]
    return {"id": tid, "bpm": t["feat"]["bpm"], "energy": t["energy"],
            "key_first": mus[0].get("camelot_key"), "key_last": mus[-1].get("camelot_key")}


def make_pairs(T: Dict[str, Dict[str, Any]], n_pairs: int, seed: int = 7) -> List[Dict[str, Any]]:
    rng = np.random.default_rng(seed)
    ids = sorted(T)
    views = {i: view(i, T[i]) for i in ids}
    pairs: List[Dict[str, Any]] = []
    tries = 0
    while len(pairs) < n_pairs and tries < 20 * n_pairs:
        tries += 1
        mode = "auto" if len(pairs) < int(0.7 * n_pairs) else "any"
        a = ids[rng.integers(len(ids))]
        A = views[a]
        hard = rng.random() < 0.15  # ~15 % of pairs ignore tempo, to exercise echo/cut fallbacks
        cands = [b for b in ids if b != a and (hard or abs(mpl.tempo_match(A.bpm, views[b].bpm)[1] - 1) <= mpl.MAX_STRETCH)]
        if not cands:
            continue
        if mode == "auto" and not hard:
            # like the live unit: B comes from Smart Match (mix-out key -> mix-in key, tempo, energy), random of top 10
            top = automix.smart_match(track_row(a, T[a]), [track_row(b, T[b]) for b in cands], limit=10)
            b = top[rng.integers(len(top))]["id"]
        else:
            b = cands[rng.integers(len(cands))]
        B = views[b]
        if mode == "auto":
            a_sec = auto_out_section(A, T[a])
            sug = mpl.suggest_in_sections(A, a_sec, B) if a_sec else []
            b_sec = sug[0]["section"] if sug else None
        else:
            a_c = [s for s in A.sections if s["start_sec"] > 0.4 * A.music_end and A.beats_left(A.phrase_snap(s["start_sec"])) >= 16]
            b_c = [s for s in B.sections if s["start_sec"] < 0.6 * B.music_end and B.beats_left(B.phrase_snap(s["start_sec"])) >= 32]
            a_sec = a_c[rng.integers(len(a_c))] if a_c else None
            b_sec = b_c[rng.integers(len(b_c))] if b_c else None
        if a_sec is None or b_sec is None:
            continue
        p = mpl.plan(A, a_sec, B, b_sec)
        pairs.append({"n": len(pairs), "mode": mode, "a": a, "b": b, "plan": p, "a_sec": a_sec, "b_sec": b_sec})
    return pairs


# ----------------------------------------------------------------------------- audio

def decode(path: str, start: float, dur: float, sr: int, ch: int, tempo: float = 1.0) -> np.ndarray:
    """Decode [start, start+dur) of the source (source time), optionally Rubber-Band-stretched to `tempo`."""
    af = [] if abs(tempo - 1.0) < 1e-6 else ["-af", f"rubberband=tempo={tempo:.6f}"]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, start):.6f}", "-t", f"{dur:.6f}", "-i", path,
           *af, "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32).reshape(-1, ch)
    if start < 0:  # pad silence before the file start
        x = np.vstack([np.zeros((int(round(-start / tempo * sr)), ch), np.float32), x])
    return x


def fit_len(x: np.ndarray, n: int) -> np.ndarray:
    if len(x) >= n:
        return x[:n]
    return np.vstack([x, np.zeros((n - len(x), x.shape[1]), np.float32)])


def bands(x: np.ndarray, sr: int):
    """Linkwitz-Riley 4th-order 3-band split at 250 Hz / 2.5 kHz (Mixxx's default EQ is also LR-based)."""
    # Mid is a real LR4 band-pass. The old 'x - low - high' left most of the bass in 'mid' (the LR low band is
    # phase-shifted, so the subtraction does not cancel it): a killed low EQ still leaked A's bassline.
    def lr4(f, kind, y):
        s = sps.butter(2, f, kind, fs=sr, output="sos")
        return sps.sosfilt(s, sps.sosfilt(s, y, axis=0), axis=0)
    low = lr4(250, "low", x)
    high = lr4(2500, "high", x)
    mid = lr4(2500, "low", lr4(250, "high", x))
    return low, mid, high


def echo(send: np.ndarray, delay: int, fb: float = 0.55, taps: int = 10) -> np.ndarray:
    out = np.zeros_like(send)
    g = 1.0
    for k in range(1, taps + 1):
        g *= fb
        if k * delay >= len(send):
            break
        out[k * delay:] += g * send[:len(send) - k * delay]
    return out


def grid_offset(y: np.ndarray, sr: int, grid_t: np.ndarray, beat: float) -> float:
    """Where (seconds, +-half beat) this signal's onsets sit relative to the given beat grid."""
    import librosa
    hop = 64
    # Kicks only. Low-pass alone is not enough: club basslines often sit on the offbeat in the same range.
    # So: percussive part (HPSS) of 40-150 Hz -> short transients = kicks, sustained bass removed.
    import warnings
    y = sps.sosfilt(sps.butter(4, [40, 150], "band", fs=sr, output="sos"), y).astype(np.float32)
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop))
    _, P = librosa.decompose.hpss(S, kernel_size=(31, 9), margin=2.0)
    env = np.maximum(0.0, np.diff(np.log1p(P.sum(axis=0) * 100.0), prepend=0.0))
    env = np.convolve(env, np.hanning(5) / np.hanning(5).sum(), mode="same")
    half = int(beat / 2 * sr / hop)
    base = np.round(grid_t * sr / hop).astype(int)
    scores = []
    for lag in range(-half, half + 1):
        idx = base + lag
        idx = idx[(idx >= 0) & (idx < len(env))]
        scores.append(env[idx].sum() if len(idx) else 0.0)
    s = np.array(scores)
    k = int(np.argmax(s))
    if 0 < k < len(s) - 1:
        a, b, c = s[k - 1], s[k], s[k + 1]
        d = a - 2 * b + c
        k = k + (0.5 * (a - c) / d if d != 0 else 0.0)
    return (k - half) * hop / sr


REF_DIR = HERE / "ref_downbeats"


def ref_offset(tid: str, t: Dict[str, Any], at: float, n_beats: int = 16) -> Optional[float]:
    """Signed offset (s) of beat_this's beats vs our grid around time `at` (median over +-n_beats).
    The mix-based kick measurement (grid_offset) cannot tell beats from offbeat basslines; this can."""
    p = REF_DIR / f"{tid}.json"
    if not p.exists():
        return None
    rb = np.array(json.loads(p.read_text(encoding="utf-8"))["beats"])
    f = t["feat"]
    beat = 60.0 / f["bpm"]
    rb = rb[(rb > at - n_beats * beat) & (rb < at + n_beats * beat)]
    if rb.size < 4:
        return None
    return float(np.median(((rb - f["downbeat_sec"]) / beat + 0.5) % 1.0 - 0.5)) * beat


def render(T: Dict[str, Dict[str, Any]], pair: Dict[str, Any], sr: int, ch: int, out_mp3: Optional[Path] = None) -> Dict[str, Any]:
    A, B = view(pair["a"], T[pair["a"]]), view(pair["b"], T[pair["b"]])
    p = pair["plan"]
    au = p["automation"]
    beat = A.beat
    t0, n = p["a_t0"], p["blend_beats"]
    w0 = t0 - PRE_BEATS * beat
    w1 = t0 + (n + POST_BEATS) * beat
    total = int(round((w1 - w0) * sr))
    off = int(round((t0 - w0) * sr))

    a_raw = fit_len(decode(T[pair["a"]]["feat"]["path"], w0, w1 - w0, sr, ch), total)
    v = p["b_speed"]
    b_seg = fit_len(decode(T[pair["b"]]["feat"]["path"], p["b_t0"], (w1 - t0) * v + 1.0, sr, ch, tempo=v), total - off)
    b_raw = np.zeros_like(a_raw)
    b_raw[off:] = b_seg

    bt = ((w0 + np.arange(total) / sr) - t0) / beat          # mix position in A beats from t0
    def g(key):
        return mpl.curve(au[key], bt)[:, None]
    al, am, ah = bands(a_raw, sr)
    bl, bm, bh = bands(b_raw, sr)
    a_out = (al * g("a_low") + am * g("a_mid") + ah * g("a_high")) * g("a_vol")
    b_out = (bl * g("b_low") + bm * g("b_mid") + bh * g("b_high")) * g("b_vol")
    b_out[:off] = 0.0
    send = a_raw * g("a_echo")
    if np.any(send):
        e = echo(send, int(round(beat / 2 * sr)))
        e = sps.sosfilt(sps.butter(2, 300, "high", fs=sr, output="sos"), e, axis=0)
        a_out = a_out + 0.6 * e
    mix = a_out + b_out

    # ---- metrics (mono)
    m: Dict[str, Any] = {"n": pair["n"], "style": p["style"], "mode": pair["mode"], "blend_beats": n,
                         "tempo_gap_pct": p["tempo_gap_pct"], "key_ok": p["fit"]["key_ok"], "vocal_clash": p["fit"]["vocal_clash"]}
    am_ = a_raw.mean(1)
    bm_ = b_raw.mean(1)
    synced = abs(v - 1.0) > 1e-6 or p["tempo_gap_pct"] < 0.05
    if synced:
        if n >= 16:
            lo, hi = t0, t0 + n * beat
            wa, wb = (lo, hi), (lo, hi)
        else:
            wa, wb = (t0 - 32 * beat, t0), (t0, t0 + 32 * beat)
        def seg(y, w):
            i0, i1 = int((w[0] - w0) * sr), int((w[1] - w0) * sr)
            return y[i0:i1], np.arange(0, w[1] - w[0] - 1e-6, beat)
        ya, ga = seg(am_, wa)
        yb, gb = seg(bm_, wb)
        oa, ob = grid_offset(ya, sr, ga, beat), grid_offset(yb, sr, gb, beat)
        e = (ob - oa + beat / 2) % beat - beat / 2
        m.update({"phase_err_ms": round(1000 * e, 1), "off_a_ms": round(1000 * oa, 1), "off_b_ms": round(1000 * ob, 1),
                  "phase_src": "kick"})
    ra, rb_ = ref_offset(pair["a"], T[pair["a"]], p["a_t0"]), ref_offset(pair["b"], T[pair["b"]], p["b_t0"])
    if ra is not None and rb_ is not None:
        # B's offset is in B's own time; it plays at speed v
        m.update({"phase_err_ms": round(1000 * (rb_ / v - ra), 1), "off_a_ms": round(1000 * ra, 1),
                  "off_b_ms": round(1000 * rb_ / v, 1), "phase_src": "beat_this"})
    # bassline overlap per beat inside the blend (swap beat excluded)
    lp = sps.butter(4, 150, "low", fs=sr, output="sos")
    la, lb = sps.sosfilt(lp, a_out.mean(1)), sps.sosfilt(lp, b_out.mean(1))
    span = max(n, 8)
    beat_rms = []
    for k in range(0, span):
        i0, i1 = off + int(k * beat * sr), off + int((k + 1) * beat * sr)
        beat_rms.append((np.sqrt(np.mean(la[i0:i1] ** 2)) if i1 > i0 else 0.0, np.sqrt(np.mean(lb[i0:i1] ** 2)) if i1 > i0 else 0.0))
    ref = max([max(x) for x in beat_rms] + [1e-9])
    swap = {int(n / 2), int(n / 2) + 1} if n else set()
    overlap = [k for k, (x, y) in enumerate(beat_rms)
               if k not in swap and min(x, y) > 0.15 * ref and min(x, y) >= 0.5 * max(x, y)]
    m["bass_overlap_beats"] = len(overlap)
    # bar alignment against PulseCrate's independent downbeats
    def on_bar(tv: mpl.TrackView, t: float, pc: Dict[str, Any], mult: float = 1.0) -> Optional[bool]:
        if not pc.get("bpm") or pc.get("downbeat_sec") is None:
            return None
        bpos = (t - pc["downbeat_sec"]) / (60.0 / pc["bpm"])
        d = (bpos + 2) % 4 - 2
        return abs(d) <= 0.25
    m["a_on_bar"] = on_bar(A, p["a_t0"], T[pair["a"]]["pc"])
    m["b_on_bar"] = on_bar(B, p["b_t0"], T[pair["b"]]["pc"])

    if out_mp3 is not None:
        peak = float(np.max(np.abs(mix))) or 1.0
        y = (mix / peak * 0.89).astype(np.float32)
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ac", str(ch), "-ar", str(sr), "-i", "-",
                        "-c:a", "libmp3lame", "-b:a", "256k", str(out_mp3)], input=y.tobytes(), check=True)
        m["file"] = out_mp3.name
        m["t0_in_file"] = round(t0 - w0, 2)
    return m


# ----------------------------------------------------------------------------- workers

_T: Dict[str, Dict[str, Any]] = {}


def _init():
    global _T
    _T = load_tracks()


def _work(args):
    pair, sr, ch, mp3 = args
    t = time.perf_counter()
    try:
        m = render(_T, pair, sr, ch, Path(mp3) if mp3 else None)
        m["ok"] = True
    except Exception as e:  # report, don't hide
        m = {"n": pair["n"], "ok": False, "error": f"{type(e).__name__}: {e}"}
    m["secs"] = round(time.perf_counter() - t, 2)
    return m


def pick_listening(pairs: List[Dict[str, Any]], k: int = 10) -> List[int]:
    want = {"blend": 2, "bass_swap": 2, "vocal_cut": 2, "vocal_sustain": 1, "cut": 1, "echo": 2}
    got: List[int] = []
    for style, cnt in want.items():
        got += [p["n"] for p in pairs if p["plan"]["style"] == style and p["n"] not in got][:cnt]
    for p in pairs:
        if len(got) >= k:
            break
        if p["n"] not in got:
            got.append(p["n"])
    return got[:k]


# ----------------------------------------------------------------------------- stem arm (EQ vs 3-stem vs 4-stem)

STEM_PY = r"C:\Users\Admin\.conda\envs\beatremake\python.exe"     # PulseCrate's env: torch + demucs + CUDA
STEM_CACHE = HERE / "stem_cache"
STEM_DIR = RENDER_DIR / "stems"


def _write_mp3(mix: np.ndarray, sr: int, path: Path) -> None:
    peak = float(np.max(np.abs(mix))) or 1.0
    y = (mix / peak * 0.89).astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ac", str(mix.shape[1]), "-ar", str(sr),
                    "-i", "-", "-c:a", "libmp3lame", "-b:a", "256k", str(path)], input=y.tobytes(), check=True)


def render_stems(A: mpl.TrackView, p: Dict[str, Any], sa: Dict[str, np.ndarray], sb: Dict[str, np.ndarray],
                 three: bool, sr: int = 44100) -> np.ndarray:
    """What a Mixxx 2.6 stem deck pair would play: per-part volume automation from plan['stems'].
    3-stem (FLX-10 VOCAL / INST / DRUMS buttons): bass and other move together on the bass curve.
    Echo Out: only other + vocals feed the echo (drums/bass stem volumes come before the deck FX)."""
    beat, n, st = A.beat, p["blend_beats"], p["stems"]
    off = int(round(PRE_BEATS * beat * sr))
    total = off + int(round((n + POST_BEATS) * beat * sr))
    bt = (np.arange(total) / sr) / beat - PRE_BEATS
    g = lambda k: mpl.curve(st[k], bt)[:, None]
    a_out = np.zeros((total, 2), np.float32)
    b_out = np.zeros((total, 2), np.float32)
    for part in mpl.PARTS:
        ck = "bass" if (three and part == "other") else part
        a_out += fit_len(sa[part].astype(np.float32), total) * g("a_" + ck)
        bb = np.zeros((total, 2), np.float32)
        bb[off:] = fit_len(sb[part].astype(np.float32), total - off)
        b_out += bb * g("b_" + ck)
    send = (fit_len(sa["other"].astype(np.float32), total) + fit_len(sa["vocals"].astype(np.float32), total)) * g("a_echo")
    if np.any(send):
        e = echo(send, int(round(0.75 * beat * sr)))            # dotted 1/8
        a_out = a_out + 0.6 * sps.sosfilt(sps.butter(2, 300, "high", fs=sr, output="sos"), e, axis=0)
    return a_out + b_out


def stems_cmd() -> None:
    """For the listening pairs of the last run: separate the two windows on the 3090, then render each transition
    3 ways with the same sections: EQ (Pi on Mixxx 2.5 / MP3 tracks), 3-stem and 4-stem (Mixxx 2.6 stem decks)."""
    T = load_tracks()
    R = json.loads(RESULTS.read_text(encoding="utf-8"))
    pairs = {p["n"]: p for p in R["pairs"]}
    listen = [m["n"] for m in R["listening"]]
    todo, jobs = [], []
    for i, n in enumerate(listen):
        pr = pairs[n]
        A, B = view(pr["a"], T[pr["a"]]), view(pr["b"], T[pr["b"]])
        p_eq = mpl.plan(A, pr["a_sec"], B, pr["b_sec"])
        p_st = mpl.plan(A, pr["a_sec"], B, pr["b_sec"], stems=True)
        t0, nb, v = p_st["a_t0"], p_st["blend_beats"], p_st["b_speed"]
        ka, kb = STEM_CACHE / f"{n:03d}_a_{nb}.npz", STEM_CACHE / f"{n:03d}_b_{nb}.npz"
        jobs.append({"path": T[pr["a"]]["feat"]["path"], "start": t0 - PRE_BEATS * A.beat,
                     "dur": (PRE_BEATS + nb + POST_BEATS) * A.beat + 0.5, "tempo": 1.0, "out": str(ka)})
        jobs.append({"path": T[pr["b"]]["feat"]["path"], "start": p_st["b_t0"],
                     "dur": (nb + POST_BEATS) * A.beat * v + 1.0, "tempo": v, "out": str(kb)})
        todo.append((i, n, pr, A, p_eq, p_st, ka, kb))
    STEM_CACHE.mkdir(parents=True, exist_ok=True)
    jf = STEM_CACHE / "jobs.json"
    jf.write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    subprocess.run([STEM_PY, str(HERE / "stem_windows.py"), str(jf)], check=True)

    lines = ["# T-MPL0 stem arm: same transition, 3 ways", "",
             "Each row is one transition with the same sections. **EQ** = what the Pi does today (Mixxx 2.5, any track).",
             "**3-STEM** = FLX-10 VOCAL / INST / DRUMS (bass and chords move together). **4-STEM** = full stem decks (Mixxx 2.6).",
             "Every file: 32 beats of A alone, the mix (starts at t0), 32 beats of B.", "",
             "| # | EQ | 3-STEM | 4-STEM | t0 | A · out | B · in | Keys | Notes (stem plan) |", "|---|---|---|---|---|---|---|---|---|"]
    for i, n, pr, A, p_eq, p_st, ka, kb in todo:
        za, zb = np.load(ka), np.load(kb)
        sa = {k: za[k] for k in mpl.PARTS}
        sb = {k: zb[k] for k in mpl.PARTS}
        f_eq = STEM_DIR / f"{i + 1:02d}_eq_{p_eq['style']}.mp3"
        m = render(T, {**pr, "plan": p_eq}, 44100, 2, f_eq)
        f3 = STEM_DIR / f"{i + 1:02d}_3stem_{p_st['style']}.mp3"
        f4 = STEM_DIR / f"{i + 1:02d}_4stem_{p_st['style']}.mp3"
        _write_mp3(render_stems(A, p_st, sa, sb, three=True), 44100, f3)
        _write_mp3(render_stems(A, p_st, sa, sb, three=False), 44100, f4)
        ta, tb = T[pr["a"]]["pc"], T[pr["b"]]["pc"]
        f = p_st["fit"]
        lines.append(f"| {i + 1:02d} | {f_eq.name} ({p_eq['style_name']} {p_eq['blend_beats'] // 4} bars) | {f3.name} | "
                     f"{f4.name} ({p_st['style_name']} {p_st['blend_beats'] // 4} bars) | {round(PRE_BEATS * A.beat, 2)} s | "
                     f"{ta.get('artist') or ''} – {ta.get('title') or ''} · {p_st['a_section']} | "
                     f"{tb.get('artist') or ''} – {tb.get('title') or ''} · {p_st['b_section']} | "
                     f"{f['key_a']} → {f['key_b']} ({f['key_relation']}) | {'; '.join(p_st['notes'])} |")
        print(f"{i + 1:02d}: eq {p_eq['style']}, stems {p_st['style']}", flush=True)
    (STEM_DIR / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "stems"])
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--pairs", type=int, default=200)
    a = ap.parse_args()
    if a.cmd == "stems":
        stems_cmd()
        return

    T = load_tracks()
    pairs = make_pairs(T, a.pairs)
    listen = pick_listening(pairs)
    jobs = [(p, 22050, 1, None) for p in pairs]
    for i, n in enumerate(listen):
        p = pairs[n]["plan"]
        name = f"{i + 1:02d}_{p['style']}_{p['fit']['key_a']}-{p['fit']['key_b']}.mp3".replace("/", "")
        jobs.append((pairs[n], 44100, 2, str(RENDER_DIR / name)))
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.workers, initializer=_init) as ex:
        res = list(ex.map(_work, jobs))
    print(f"rendered {len(res)} jobs in {time.perf_counter() - t0:.0f} s")
    metrics = res[:len(pairs)]
    listen_res = res[len(pairs):]
    RESULTS.write_text(json.dumps({"pairs": [{k: v for k, v in p.items()} for p in pairs], "metrics": metrics,
                                   "listening": listen_res}, indent=1, default=str), encoding="utf-8")
    write_index(T, pairs, listen, listen_res)
    write_report(pairs, metrics, listen_res)


def write_index(T, pairs, listen, listen_res):
    lines = ["# T-MPL0 listening renders", "",
             "Each file: 32 beats of track A alone, the transition (starts at **t0**), then 32 beats of B.", "",
             "| File | t0 | Style | A (out section) | B (in section) | Keys | Tempo gap | Notes |", "|---|---|---|---|---|---|---|---|"]
    for n, m in zip(listen, listen_res):
        pr = pairs[n]
        p = pr["plan"]
        ta = T[pr["a"]]["pc"]
        tb = T[pr["b"]]["pc"]
        na = f"{ta.get('artist') or ''} – {ta.get('title') or ''}"
        nb = f"{tb.get('artist') or ''} – {tb.get('title') or ''}"
        lines.append(f"| {m.get('file', 'FAILED ' + m.get('error', ''))} | {m.get('t0_in_file', '')} s | {p['style']} {p['blend_beats'] // 4} bars | "
                     f"{na} · {p['a_section']} | {nb} · {p['b_section']} | {p['fit']['key_a']} → {p['fit']['key_b']} "
                     f"{'✓' if p['fit']['key_ok'] else '✗'} | {p['tempo_gap_pct']} % | {'; '.join(p['notes'])} |")
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    (RENDER_DIR / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_report(pairs, metrics, listen_res):
    ok = [m for m in metrics if m.get("ok")]
    bad = [m for m in metrics if not m.get("ok")]
    ph = [m for m in ok if "phase_err_ms" in m]
    errs = np.abs([m["phase_err_ms"] for m in ph]) if ph else np.array([0.0])
    styles = {}
    for m in ok:
        styles[m["style"]] = styles.get(m["style"], 0) + 1
    ov = [m for m in ok if m["bass_overlap_beats"] > 0]
    bars_a = [m["a_on_bar"] for m in ok if m["a_on_bar"] is not None]
    bars_b = [m["b_on_bar"] for m in ok if m["b_on_bar"] is not None]
    both = [m for m in ok if m["a_on_bar"] and m["b_on_bar"]]
    def keyrate(mode):
        xs = [m["key_ok"] for m in ok if m["mode"] == mode]
        return 100 * np.mean(xs) if xs else 0.0
    gate_phase = float(np.mean(errs <= 20.0) * 100)
    lines = [
        "# T-MPL0: offline test of the Mix Point Link director", "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `analysis/t_mpl0.py run`. Plan: `plans/MIX-POINT-LINK.md`.",
        f"Pairs: **{len(metrics)}** ({sum(1 for p in pairs if p['mode'] == 'auto')} auto-chosen sections, "
        f"{sum(1 for p in pairs if p['mode'] == 'any')} random 'any section' choices; ~15 % ignore tempo on purpose). "
        f"Rendered OK: {len(ok)}, failed: {len(bad)}.",
        "Analysis used: the Pi's own stem-free analyzer (T0 run 2), i.e. the on-the-go case, not the PC/3090 path.", "",
        "## Results", "",
        "| Check | Result | Target | |", "|---|---|---|---|",
        f"| Beat phase error between decks (our grids vs beat_this reference beats, n={len(ph)}; "
        f"{sum(1 for m in ph if m.get('phase_src') == 'kick')} fall back to kick detection) | median {np.median(errs):.1f} ms, p95 {np.percentile(errs, 95):.1f} ms, max {errs.max():.1f} ms; ≤ 20 ms: {gate_phase:.1f} % | 100 % ≤ 20 ms | {'PASS' if gate_phase >= 99.9 else 'FAIL'} |",
        f"| Bassline overlap outside the swap beat | {len(ov)} of {len(ok)} transitions, {sum(m['bass_overlap_beats'] for m in ok)} beats total | 0 | {'PASS' if not ov else 'FAIL'} |",
        f"| Start on a bar line per PulseCrate's downbeats (A out / B in / both) | {100 * np.mean(bars_a):.1f} % / {100 * np.mean(bars_b):.1f} % / {100 * len(both) / max(1, len(ok)):.1f} % | (info; independent check of our downbeats) | |",
        f"| Key fit at the chosen sections | auto {keyrate('auto'):.1f} %, any {keyrate('any'):.1f} % | (info) | |",
        f"| Your listening check of {len(listen_res)} renders (`analysis/renders/t_mpl0/index.md`) | pending | approve | |", "",
        f"- Styles chosen by AUTO: {', '.join(f'{k} {v}' for k, v in sorted(styles.items()))}.",
        f"- Vocal clashes flagged: {sum(1 for m in ok if m['vocal_clash'])}.",
        f"- Render time per pair (22 kHz mono, PC): median {np.median([m['secs'] for m in ok]):.1f} s.",
    ]
    worst = sorted(ph, key=lambda m: -abs(m["phase_err_ms"]))[:8]
    if worst:
        lines += ["", "Worst phase errors (pair n, style, error, A/B grid offsets):", ""]
        lines += [f"- n={m['n']} {m['style']} {m['phase_err_ms']} ms (A {m['off_a_ms']} ms, B {m['off_b_ms']} ms), gap {m['tempo_gap_pct']} %" for m in worst]
    if bad:
        lines += ["", "Failures:", ""] + [f"- n={m['n']}: {m['error']}" for m in bad[:10]]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
