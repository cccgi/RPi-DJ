"""Heavy, stem-free per-track feature extraction (the only CPU/RAM-expensive step).

Runs on the full mix at 11,025 Hz mono, so it fits a Raspberry Pi 5 (2 GB) next to a live Mixxx.
Ported from PulseCrate-AI (G:\\PulseCrate-AI\\backend\\music_intelligence.py + tracksense_engine.py),
replacing the Demucs stems with frequency bands of the mix and a DSP vocal-activity estimate.
Output is a plain dict; rules.py turns it into sections / energy / cues and can be re-run cheaply.
"""
from __future__ import annotations

import os
import subprocess
import time
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

import librosa
import xxhash

from .constants import CAMELOT_MAJOR, CAMELOT_MINOR, CAMELOT_NUMBER_TO_ROOTS, PITCH_CLASSES, SR

_MAJ_PROF = np.array([6.6, 2.0, 3.5, 2.2, 4.6, 4.0, 2.5, 5.2, 2.4, 3.7, 2.3, 3.4], dtype=np.float64)
_MIN_PROF = np.array([6.8, 2.5, 3.5, 5.4, 2.4, 3.6, 2.5, 5.2, 4.0, 2.6, 4.3, 3.1], dtype=np.float64)
_MAJ_PROF /= np.linalg.norm(_MAJ_PROF)
_MIN_PROF /= np.linalg.norm(_MIN_PROF)


# ----------------------------------------------------------------------------- io

def track_id(path: str) -> str:
    """Content-based ID: survives renames and the same file on different USB sticks."""
    size = os.path.getsize(path)
    h = xxhash.xxh64()
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
        if size > (2 << 20):
            f.seek(-(1 << 20), os.SEEK_END)
            h.update(f.read(1 << 20))
    h.update(str(size).encode())
    return h.hexdigest()


def decode_mono(path: str, sr: int = SR, timeout: float = 180.0) -> np.ndarray:
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vn",
           "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "1", "-ar", str(sr), "pipe:1"]
    raw = subprocess.run(cmd, capture_output=True, timeout=timeout, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def bandpass(x: np.ndarray, sr: int, lo: float, hi: float, order: int = 4) -> np.ndarray:
    nyq = 0.5 * sr
    sos = signal.butter(order, [max(lo / nyq, 1e-3), min(hi / nyq, 0.995)], btype="bandpass", output="sos")
    return signal.sosfiltfilt(sos, x).astype(np.float32)


def highpass(x: np.ndarray, sr: int, fc: float, order: int = 4) -> np.ndarray:
    sos = signal.butter(order, min(fc / (0.5 * sr), 0.99), btype="highpass", output="sos")
    return signal.sosfiltfilt(sos, x).astype(np.float32)


# ----------------------------------------------------------------------------- beats

def _global_tempo(onset: np.ndarray, fps: float, start_bpm: float = 134.0, lo: float = 60.0, hi: float = 200.0) -> float:
    """Autocorrelation of the whole onset envelope, weighted by librosa's log-normal tempo prior (1 octave std),
    with parabolic peak refinement."""
    x = onset.astype(np.float64) - float(np.mean(onset))
    n = x.size
    if n < 16:
        return start_bpm
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * n)) ** 2)[:n]
    lags = np.arange(n, dtype=np.float64)
    with np.errstate(divide="ignore"):
        bpms = 60.0 * fps / lags
    valid = (lags >= 1) & (bpms >= lo) & (bpms <= hi)
    if not np.any(valid):
        return start_bpm
    prior = np.exp(-0.5 * np.log2(np.where(valid, bpms, start_bpm) / start_bpm) ** 2)
    score = np.where(valid, ac * prior, -np.inf)
    k = int(np.argmax(score))
    if 1 <= k < n - 1 and np.isfinite(score[k - 1]) and np.isfinite(score[k + 1]):
        a, b, c = score[k - 1], score[k], score[k + 1]
        den = a - 2 * b + c
        k = k + (0.5 * (a - c) / den if den != 0 else 0.0)
    return float(60.0 * fps / k)


def detect_beats(mix: np.ndarray, sr: int = SR) -> Tuple[float, np.ndarray, float, float]:
    """BPM, constant 4/4 grid starting on the downbeat, downbeat time, stability %.
    Same steps as PulseCrate's detect_rhythm_and_beatgrid (half-time check, 32-beat-stride BPM,
    kick + bass downbeat phase) but on the mix, and the result is a constant grid like Mixxx's."""
    hop, n_fft = 128, 1024
    dur = mix.size / float(sr)
    onset = librosa.onset.onset_strength(y=mix, sr=sr, hop_length=hop, n_fft=n_fft, aggregate=np.median)
    # Tempo from one global autocorrelation (librosa's tempogram needs ~1.4 GB on an 8-min track; this needs ~2 MB),
    # then the beat tracker runs with that tempo fixed.
    tempo = _global_tempo(onset, sr / float(hop), start_bpm=134.0)
    _, frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop, bpm=tempo, tightness=130)
    bpm = float(tempo)
    bt = librosa.frames_to_time(frames, sr=sr, hop_length=hop)

    if 58.0 <= bpm <= 94.0 and bt.size >= 8:
        kick_env = librosa.onset.onset_strength(y=bandpass(mix, sr, 45.0, 105.0), sr=sr, hop_length=hop, n_fft=n_fft)
        on_e = float(np.median(kick_env[np.clip(frames, 0, kick_env.size - 1)])) + 1e-6
        mid = ((frames[:-1] + frames[1:]) // 2).astype(int)
        mid_e = float(np.median(kick_env[np.clip(mid, 0, kick_env.size - 1)]))
        if mid_e >= 0.48 * on_e:
            bpm *= 2.0
            d = np.empty(bt.size * 2 - 1)
            d[0::2] = bt
            d[1::2] = 0.5 * (bt[:-1] + bt[1:])
            bt = d

    if bt.size >= 40:
        med_ibi = float(np.median((bt[32:] - bt[:-32]) / 32.0))
        precise = 60.0 / med_ibi
        bpm = float(round(precise)) if abs(precise - round(precise)) < 0.22 else round(precise, 2)
        ibis = np.diff(bt)
        iqr = float(np.percentile(ibis, 75) - np.percentile(ibis, 25))
        stability = float(np.clip(1.0 - iqr / max(med_ibi * 0.16, 1e-4), 0.0, 1.0))
    elif bt.size >= 8:
        bpm = round(60.0 / max(float(np.median(np.diff(bt))), 0.25), 1)
        stability = 0.65
    else:
        bpm = max(bpm, 120.0)
        stability = 0.3

    beat_dur = 60.0 / bpm
    if bt.size:
        ang = 2.0 * np.pi * (bt % beat_dur) / beat_dur
        off = (float(np.angle(np.mean(np.exp(1j * ang)))) % (2.0 * np.pi)) / (2.0 * np.pi) * beat_dur
    else:
        off = 0.0
    # T-MPL0 found the median-onset phase drifts off the kick on ~23 % of tracks (hats / offbeat stabs pull it):
    # snap the grid onto kick transients instead.
    off = _kick_phase(mix, sr, beat_dur, off)
    grid = np.arange(off, dur, beat_dur)
    # Bar line + phrase start from where the music changes (beat-synchronous log-mel novelty at 4- and 16-beat
    # spacing). Scored against beat_this (CPJKU neural downbeat tracker, 290 tracks): this rule 44 % bar-exact,
    # the kick+bass 'strongest every 4th beat' rule (PulseCrate's) 16 % (PulseCrate itself 26 %).
    # The grid starts at the first BAR; the phrase offset is kept separately (phrase_offset_beats 0/4/8/12):
    # starting the grid at the phrase shifted every cue by up to 4 bars.
    o = _phrase_phase(mix, sr, grid)
    bar_p = o % 4
    aligned = grid[bar_p:]
    downbeat = float(aligned[0]) if aligned.size else 0.0
    detect_beats.phrase_offset_beats = int(o - bar_p)     # read by extract(); avoids changing the 4-tuple API
    return bpm, aligned, downbeat, round(stability * 100.0, 1)


def _kick_phase(mix: np.ndarray, sr: int, beat: float, off0: float) -> float:
    """Beat-grid offset that puts the grid on kick transients: percussive (HPSS) part of 40-150 Hz.
    The band is decimated x8 first (1378 Hz), so the STFT is tiny (~20 MB on an 8-minute track)."""
    from scipy.signal import resample_poly
    low = resample_poly(bandpass(mix, sr, 40.0, 150.0), 1, 8).astype(np.float32)
    lsr = sr / 8.0
    hop = 8                                        # 5.8 ms
    S = np.abs(librosa.stft(low, n_fft=64, hop_length=hop))
    _, P = librosa.decompose.hpss(S, kernel_size=(31, 9), margin=2.0)
    env = np.maximum(0.0, np.diff(np.log1p(100.0 * P.sum(axis=0)), prepend=0.0))
    fps = lsr / hop
    n_b = int((low.size / lsr - off0) / beat)
    if n_b < 16:
        return off0
    base = (off0 + beat * np.arange(n_b)) * fps
    half = int(beat / 2 * fps)
    s = np.empty(2 * half + 1)
    for j, lag in enumerate(range(-half, half + 1)):
        idx = np.round(base + lag).astype(int)
        idx = idx[(idx >= 0) & (idx < env.size)]
        s[j] = env[idx].sum()
    k = int(np.argmax(s))
    kf = float(k)
    if 0 < k < s.size - 1:
        a, b, c = s[k - 1], s[k], s[k + 1]
        d = a - 2 * b + c
        kf = k + (0.5 * (a - c) / d if d != 0 else 0.0)
    return float((off0 + (kf - half) / fps) % beat)


def _phrase_phase(mix: np.ndarray, sr: int, grid: np.ndarray) -> int:
    """Index (0..15) of the first phrase start on the grid. Club tracks change on bar and phrase lines
    (new bass note, drums in/out, crash, new chord), so score each offset by how much the sound changes
    there: 4-beat-before vs 4-beat-after contrast of beat-synchronous log-mel, at 16- and 4-beat spacing."""
    if grid.size < 48:
        return 0
    M = librosa.feature.melspectrogram(y=mix, sr=sr, n_fft=1024, hop_length=512, n_mels=24, fmax=5000.0)
    L = np.log1p(1000.0 * M)
    fr = np.clip(librosa.time_to_frames(grid, sr=sr, hop_length=512), 0, L.shape[1] - 1)
    # Explicit boundaries, pad=False: column k = beat k. With the default pad=True librosa adds a boundary at
    # frame 0, so column 0 was the audio BEFORE the grid and every bar line came out one beat late
    # (A/B on 80 tracks vs beat_this: bar OK 43.8 % -> 71.2 %, ab_phrase_sync.py).
    idx = np.unique(np.append(fr, L.shape[1]))
    B = librosa.util.sync(L, idx, aggregate=np.mean, pad=False)[:, :grid.size]   # (24, n_beats)
    nb = B.shape[1]
    cs = np.cumsum(np.pad(B, ((0, 0), (1, 0))), axis=1)
    nov = np.zeros(nb)
    for k in range(4, nb - 4):
        nxt = (cs[:, k + 4] - cs[:, k]) / 4.0
        prv = (cs[:, k] - cs[:, k - 4]) / 4.0
        nov[k] = float(np.linalg.norm(nxt - prv))
    s4 = np.array([nov[p::4].mean() for p in range(4)])
    s16 = np.array([nov[o::16].mean() for o in range(16)])
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    return int(np.argmax(z(s16) + z(s4)[np.arange(16) % 4]))


# ----------------------------------------------------------------------------- phrase key

def compute_fluid_keys(harm: np.ndarray, bass: np.ndarray, aligned_beats: np.ndarray, duration_sec: float,
                       sr: int = SR, min_segment_bars: int = 8, change_penalty: float = 0.55) -> Dict[str, Any]:
    """Port of PulseCrate compute_fluid_keys, taking 11,025 Hz signals directly.
    harm = harmonic band (+0.6 bass), bass = 32-220 Hz band."""
    hop = 512
    chroma = librosa.feature.chroma_cqt(y=harm, sr=sr, hop_length=hop, bins_per_octave=24, n_octaves=6)
    bass_chroma = librosa.feature.chroma_cqt(y=bass, sr=sr, hop_length=hop, fmin=librosa.note_to_hz("C1"),
                                             n_octaves=3, bins_per_octave=12)
    n_frames = min(chroma.shape[1], bass_chroma.shape[1])
    chroma, bass_chroma = chroma[:, :n_frames], bass_chroma[:, :n_frames]

    bar_starts = list(aligned_beats[0::4].astype(float)) if aligned_beats.size >= 8 else \
        list(np.arange(0.0, max(duration_sec - 1.0, 1.0), 2.0))
    if not bar_starts:
        bar_starts = [0.0]
    bar_edges = np.array(bar_starts + [float(duration_sec)])
    n_bars = len(bar_edges) - 1

    bar_harm = np.zeros((n_bars, 12))
    bar_bass = np.zeros((n_bars, 12))
    bar_pitched = np.zeros(n_bars, dtype=bool)
    for b in range(n_bars):
        f0 = int(np.clip(librosa.time_to_frames(bar_edges[b], sr=sr, hop_length=hop), 0, max(0, n_frames - 1)))
        f1 = int(np.clip(librosa.time_to_frames(bar_edges[b + 1], sr=sr, hop_length=hop), f0 + 1, n_frames))
        if f1 > f0:
            ch = np.mean(chroma[:, f0:f1], axis=1)
            bs = np.mean(bass_chroma[:, f0:f1], axis=1)
            e_ch = float(np.linalg.norm(ch))
            if e_ch > 0.08:
                bar_harm[b] = ch / e_ch
                e_bs = float(np.linalg.norm(bs))
                bar_bass[b] = (bs / e_bs) if e_bs > 0.05 else 0.0
                bar_pitched[b] = True

    scores_maj = np.zeros((n_bars, 12))
    scores_min = np.zeros((n_bars, 12))
    maj_rolls = np.stack([np.roll(_MAJ_PROF, r) for r in range(12)])  # (root, pc)
    min_rolls = np.stack([np.roll(_MIN_PROF, r) for r in range(12)])
    for b in range(n_bars):
        w_sum = 0.0
        ctx_h = np.zeros(12)
        ctx_b = np.zeros(12)
        for nb, w in ((b - 1, 0.25), (b, 0.50), (b + 1, 0.25)):
            if 0 <= nb < n_bars and bar_pitched[nb]:
                ctx_h += w * bar_harm[nb]
                ctx_b += w * bar_bass[nb]
                w_sum += w
        if w_sum <= 1e-6:
            continue
        ctx_h /= np.linalg.norm(ctx_h) + 1e-9
        if np.linalg.norm(ctx_b) > 1e-6:
            ctx_b /= np.linalg.norm(ctx_b) + 1e-9
        scores_maj[b] = maj_rolls @ ctx_h + 0.18 * ctx_b
        scores_min[b] = min_rolls @ ctx_h + 0.22 * ctx_b

    group_emit = np.zeros((n_bars, 12))
    for g in range(12):
        maj_r, min_r = CAMELOT_NUMBER_TO_ROOTS[g + 1]
        group_emit[:, g] = np.maximum(scores_maj[:, maj_r], scores_min[:, min_r])

    L = min(min_segment_bars, max(1, n_bars))
    if n_bars <= L:
        bar_groups = np.full(n_bars, int(np.argmax(group_emit.sum(axis=0))), dtype=int)
    else:
        prefix = np.vstack([np.zeros((1, 12)), np.cumsum(group_emit, axis=0)])
        neg_inf = -1e15
        dp = np.full((n_bars + 1, 12), neg_inf)
        back_b = np.zeros((n_bars + 1, 12), dtype=int)
        back_g = np.full((n_bars + 1, 12), -1, dtype=int)
        dp[L, :] = prefix[L, :] - prefix[0, :]
        for b in range(L + 1, n_bars + 1):
            dp[b, :] = dp[b - 1, :] + group_emit[b - 1, :]
            back_b[b, :] = back_b[b - 1, :]
            back_g[b, :] = back_g[b - 1, :]
            prev = dp[b - L, :]
            if np.max(prev) > neg_inf * 0.5:
                order = np.argsort(prev)[::-1]
                g1, g2 = int(order[0]), int(order[1])
                win = prefix[b, :] - prefix[b - L, :]
                for g in range(12):
                    gp = g2 if g == g1 else g1
                    cand = prev[gp] - change_penalty + win[g]
                    if cand > dp[b, g]:
                        dp[b, g] = cand
                        back_b[b, g] = b - L
                        back_g[b, g] = gp
        bar_groups = np.zeros(n_bars, dtype=int)
        cur_b, cur_g = n_bars, int(np.argmax(dp[n_bars, :]))
        while cur_b > 0:
            pb, pg = int(back_b[cur_b, cur_g]), int(back_g[cur_b, cur_g])
            bar_groups[pb:cur_b] = cur_g
            cur_b, cur_g = pb, pg

    key_segments: List[Dict[str, Any]] = []
    seg_start = 0
    for b in range(1, n_bars + 1):
        if b == n_bars or bar_groups[b] != bar_groups[seg_start]:
            g = int(bar_groups[seg_start])
            maj_r, min_r = CAMELOT_NUMBER_TO_ROOTS[g + 1]
            pitched = [k for k in range(seg_start, b) if bar_pitched[k]]
            if pitched:
                maj_ev = float(np.mean(scores_maj[pitched, maj_r]) + 0.14 * np.mean(bar_bass[pitched, maj_r]))
                min_ev = float(np.mean(scores_min[pitched, min_r]) + 0.17 * np.mean(bar_bass[pitched, min_r]))
                fp, lp = pitched[0], pitched[-1]
                maj_ev += 0.08 * float(bar_bass[fp, maj_r] + bar_bass[lp, maj_r])
                min_ev += 0.08 * float(bar_bass[fp, min_r] + bar_bass[lp, min_r])
            else:
                maj_ev, min_ev = 0.0, 0.01
            if min_ev >= maj_ev:
                pc = PITCH_CLASSES[min_r]
                std_key, cam_key = f"{pc}m", CAMELOT_MINOR[pc]
            else:
                pc = PITCH_CLASSES[maj_r]
                std_key, cam_key = f"{pc} Maj", CAMELOT_MAJOR[pc]
            sg = np.sort(group_emit[seg_start:b].mean(axis=0))[::-1]
            conf = float(np.clip(0.58 + (sg[0] - sg[1]) * 3.0, 0.40, 0.99))
            t0, t1 = round(float(bar_edges[seg_start]), 3), round(float(bar_edges[b]), 3)
            key_segments.append({
                "seq": len(key_segments), "start_bar": seg_start, "end_bar": b, "bars": b - seg_start,
                "start_sec": t0, "end_sec": t1, "pitched_bars": len(pitched), "camelot_number": g + 1,
                "camelot_key": cam_key, "standard_key": std_key, "confidence": round(conf, 3),
            })
            seg_start = b

    dur_by_key: Dict[str, float] = {}
    std_by: Dict[str, str] = {}
    conf_by: Dict[str, float] = {}
    for ks in key_segments:
        ck = ks["camelot_key"]
        dur_by_key[ck] = dur_by_key.get(ck, 0.0) + max(float(ks["pitched_bars"]), 0.25 * ks["bars"])
        std_by[ck] = ks["standard_key"]
        conf_by[ck] = max(conf_by.get(ck, 0.0), ks["confidence"])
    longest = max(dur_by_key.items(), key=lambda kv: kv[1])[0] if dur_by_key else "8A"
    pitched_segs = [ks for ks in key_segments if ks["pitched_bars"] >= 2] or key_segments
    return {
        "camelot_key": longest, "standard_key": std_by.get(longest, "Am"),
        "key_confidence": round(conf_by.get(longest, 0.75), 3),
        "key_first_camelot": pitched_segs[0]["camelot_key"], "key_first_standard": pitched_segs[0]["standard_key"],
        "key_last_camelot": pitched_segs[-1]["camelot_key"], "key_last_standard": pitched_segs[-1]["standard_key"],
        "has_key_change": len({ks["camelot_number"] for ks in pitched_segs}) > 1,
        "key_change_count": max(0, len(key_segments) - 1),
        "key_segments": key_segments,
    }


# ----------------------------------------------------------------------------- vocals (no stems)

def spectral_activity(mix: np.ndarray, sr: int = SR, block_sec: float = 30.0) -> Dict[str, Any]:
    """One harmonic/percussive pass, in 30 s blocks so memory stays flat (~20 MB) for any track length.

    Per 23 ms frame it returns:
      - kick_e : percussive energy 40-120 Hz   (stand-in for the drums stem's kick)
      - bass_e : harmonic (sustained) energy 40-200 Hz (stand-in for the bass stem)
      - tot_e  : total energy
      - vocal envelope (0..~1.5): of the sustained 300-3400 Hz content, pads are spectrally static while
        voices keep moving (phonemes, vibrato, glides), so activity = harmonic share x spectral motion.
    The 0.7 s harmonic median removes drums and short plucks."""
    n_fft, hop = 1024, 256
    fps = sr / float(hop)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    kb = (freqs >= 40.0) & (freqs <= 120.0)
    bb = (freqs >= 40.0) & (freqs <= 200.0)
    vb = (freqs >= 300.0) & (freqs <= 3400.0)
    n_frames = 1 + mix.size // hop
    kick_e = np.zeros(n_frames, np.float32)
    bass_e = np.zeros(n_frames, np.float32)
    tot_e = np.zeros(n_frames, np.float32)
    ratio = np.zeros(n_frames, np.float32)
    change = np.zeros(n_frames, np.float32)
    block = int(block_sec * fps)
    ctx = 48  # > half the 31-frame median and the 4-frame change lag
    lag = 4
    for k0 in range(0, n_frames, block):
        k1 = min(n_frames, k0 + block)
        a, b = max(0, k0 - ctx), min(n_frames, k1 + ctx)
        seg = mix[a * hop:(b - 1) * hop + 1]
        S = np.abs(librosa.stft(seg, n_fft=n_fft, hop_length=hop)).astype(np.float32)
        H, P = librosa.decompose.hpss(S, kernel_size=(31, 17))
        i0, i1 = k0 - a, k0 - a + (k1 - k0)
        e_t = np.sum(S * S, axis=0) + 1e-9
        tot_e[k0:k1] = e_t[i0:i1]
        kick_e[k0:k1] = np.sum(P[kb] ** 2, axis=0)[i0:i1]
        bass_e[k0:k1] = np.sum(H[bb] ** 2, axis=0)[i0:i1]
        Hv = H[vb]
        ratio[k0:k1] = np.sqrt(np.sum(Hv * Hv, axis=0) / e_t)[i0:i1]
        Hn = Hv / (np.linalg.norm(Hv, axis=0) + 1e-9)
        ch = np.zeros(Hn.shape[1], np.float32)
        ch[lag:] = 1.0 - np.sum(Hn[:, lag:] * Hn[:, :-lag], axis=0)
        change[k0:k1] = ch[i0:i1]
    act = uniform_filter1d(ratio * (0.25 + change), size=max(1, int(round(0.25 * fps))))
    lo, hi = np.percentile(act, [10, 95])
    env = np.clip((act - lo) / (hi - lo + 1e-9), 0.0, 1.5).astype(np.float32)
    return {"fps": fps, "vocal_env": env, "vocal_p95": float(hi), "kick_e": kick_e, "bass_e": bass_e, "tot_e": tot_e}


# ----------------------------------------------------------------------------- phrase stats

def phrase_stats(mix: np.ndarray, aligned_beats: np.ndarray, bpm: float, duration_sec: float,
                 spec: Dict[str, Any], sr: int = SR) -> Dict[str, Any]:
    """Per-16-beat phrase measurements (port of the first half of analyze_stems_and_structure).
    Stems are replaced by: kick = percussive 40-120 Hz share, bass = sustained 40-200 Hz share (both from
    spectral_activity, scaled like PulseCrate's stem-RMS / mix-RMS), hats >3.8 kHz, synth 280-5000 Hz,
    vocals = vocal envelope. The plain band RMS values are kept as *_band_rel for diagnostics."""
    voc_env, fps = spec["vocal_env"], spec["fps"]
    kick_e, bass_e, tot_e = spec["kick_e"], spec["bass_e"], spec["tot_e"]
    kick_sub = bandpass(mix, sr, 42.0, 98.0)
    hat_band = highpass(mix, sr, 3800.0)
    bass_sub = bandpass(mix, sr, 38.0, 195.0)
    synth_mid = bandpass(mix, sr, 280.0, 5000.0)
    g_rms = float(np.sqrt(np.mean(mix ** 2))) + 1e-6
    loudness_scale = float(np.clip((g_rms / 0.16) ** 0.25, 0.55, 1.12))

    def rms(x: np.ndarray) -> float:
        return float(np.sqrt(np.mean(x * x))) if x.size else 0.0

    n_ph = max(1, (len(aligned_beats) - 1) // 16)
    stats: List[Dict[str, Any]] = []
    offbeats: List[float] = []
    crests: List[float] = []
    for p in range(n_ph):
        b0, b1 = p * 16, min(len(aligned_beats) - 1, (p + 1) * 16)
        if b1 <= b0:
            continue
        t0, t1 = float(aligned_beats[b0]), float(aligned_beats[b1])
        s0, s1 = max(0, int(t0 * sr)), min(mix.size, int(t1 * sr))
        if s1 <= s0 + 1024:
            continue
        slot_bass = np.zeros(4)
        impulses: List[float] = []
        valid = 0
        for bi in range(b0, b1):
            bs0 = int(aligned_beats[bi] * sr)
            bs1 = min(mix.size, int(aligned_beats[bi + 1] * sr))
            blen = bs1 - bs0
            if blen < 100:
                continue
            valid += 1
            k_on = np.abs(kick_sub[bs0:bs0 + int(0.28 * blen)])
            k_tail = np.abs(kick_sub[bs0 + int(0.45 * blen):bs1])
            if k_on.size and k_tail.size:
                impulses.append(float(np.percentile(k_on, 92)) / (float(np.mean(k_tail)) + 0.02 * g_rms + 1e-5))
            q = blen // 4
            for sl in range(4):
                slot_bass[sl] += rms(bass_sub[bs0 + sl * q:bs0 + (sl + 1) * q])
        if valid:
            slot_bass /= valid
            offbeat = float((slot_bass[2] + 0.45 * slot_bass[3]) / (slot_bass[0] + 0.45 * slot_bass[1] + 1e-5))
            crest = float(np.median(impulses)) if impulses else 1.0
        else:
            offbeat, crest = 0.6, 1.0
        mid = (s0 + s1) // 2
        hf1 = rms(hat_band[s0:mid]) + rms(synth_mid[s0:mid])
        hf2 = rms(hat_band[mid:s1]) + rms(synth_mid[mid:s1])
        p_kick, p_bass, p_hat, p_synth = rms(kick_sub[s0:s1]), rms(bass_sub[s0:s1]), rms(hat_band[s0:s1]), rms(synth_mid[s0:s1])
        f0, f1 = int(t0 * fps), max(int(t0 * fps) + 1, int(t1 * fps))
        voc_raw = float(np.mean(voc_env[f0:f1])) if f0 < voc_env.size else 0.0
        et = float(np.sum(tot_e[f0:f1])) + 1e-9
        p_mix = rms(mix[s0:s1])
        kick_rel = float(np.sqrt(np.sum(kick_e[f0:f1]) / et)) * p_mix / g_rms
        bass_rel = float(np.sqrt(np.sum(bass_e[f0:f1]) / et)) * p_mix / g_rms
        st = {
            "idx": p, "start_sec": round(t0, 3), "end_sec": round(t1, 3), "bars": max(1, round((b1 - b0) / 4)),
            "kick_rel": kick_rel, "bass_rel": bass_rel, "hat_rel": p_hat / g_rms, "synth_rel": p_synth / g_rms,
            "kick_band_rel": p_kick / g_rms, "bass_band_rel": p_bass / g_rms,
            "voc_raw": voc_raw, "kick_crest": crest, "offbeat_ratio": offbeat,
            "riser_slope": float((hf2 - hf1) / g_rms),
            "bass_cut_tension": 1.0 if (bass_rel < 0.28 and hf2 > 0.24 * g_rms) else 0.0,
        }
        stats.append(st)
        if st["bass_rel"] > 0.20:
            offbeats.append(offbeat)
        if st["kick_rel"] > 0.16:
            crests.append(crest)

    # sidechain pumping depth locked to the beat frequency
    decim = max(1, sr // 200)
    env_sr = sr / float(decim)
    duck = np.abs(bass_sub[::decim]) + 0.75 * np.abs(synth_mid[::decim])
    beat_hz = bpm / 60.0
    pump_ratio = None
    if duck.size > int(env_sr * 8):
        f, pw = signal.welch(duck - np.mean(duck), fs=env_sr, nperseg=min(2048, duck.size // 2))
        band = (f >= beat_hz * 0.88) & (f <= beat_hz * 1.12)
        broad = (f >= 0.4) & (f <= 9.0)
        pump_ratio = float(np.sum(pw[band]) / (np.sum(pw[broad]) + 1e-9)) if np.any(band) else 0.0

    # leading / trailing non-music ("Trim"): 100 ms frames below -46 dBFS
    hop = max(1, sr // 10)
    nf = max(1, mix.size // hop)
    rms_db = 10.0 * np.log10(np.mean(mix[:nf * hop].reshape(nf, hop) ** 2, axis=1) + 1e-12)
    act = np.flatnonzero(rms_db > -46.0)
    music_start = round(float(act[0]) * 0.1, 3) if act.size else 0.0
    music_end = round(min(duration_sec, float(act[-1] + 1) * 0.1), 3) if act.size else duration_sec

    return {
        "phrases": stats, "offbeat_ratios": offbeats, "kick_crests": crests, "pump_ratio": pump_ratio,
        "loudness_scale": loudness_scale, "global_rms": g_rms, "music_start": music_start, "music_end": music_end,
    }


# ----------------------------------------------------------------------------- entry point

def extract(path: str) -> Dict[str, Any]:
    """Full heavy extraction for one file. Returns a picklable dict (vocal env stored as float16)."""
    t = {"start": time.perf_counter()}
    mix = decode_mono(path)
    t["decode"] = time.perf_counter()
    duration = mix.size / float(SR)
    bpm, beats, downbeat, stability = detect_beats(mix)
    t["beats"] = time.perf_counter()
    bass_band = bandpass(mix, SR, 32.0, 220.0)
    harm = bandpass(mix, SR, 130.0, 4200.0)
    harm += 0.60 * bass_band
    fluid = compute_fluid_keys(harm, bass_band, beats, duration)
    del harm, bass_band
    t["key"] = time.perf_counter()
    spec = spectral_activity(mix)
    voc_env, fps, voc_p95 = spec["vocal_env"], spec["fps"], spec["vocal_p95"]
    t["vocals"] = time.perf_counter()
    ph = phrase_stats(mix, beats, bpm, duration, spec)
    t["phrases"] = time.perf_counter()
    marks = ["start", "decode", "beats", "key", "vocals", "phrases"]
    timings = {marks[i]: round(t[marks[i]] - t[marks[i - 1]], 3) for i in range(1, len(marks))}
    timings["total"] = round(t["phrases"] - t["start"], 3)
    return {
        "id": track_id(path), "path": path, "duration_sec": round(duration, 3),
        "bpm": bpm, "downbeat_sec": round(downbeat, 3), "beat_stability": stability,
        "phrase_offset_beats": getattr(detect_beats, "phrase_offset_beats", 0),
        "beats": beats.astype(np.float32), "fluid": fluid,
        "vocal_env": voc_env.astype(np.float16), "vocal_fps": fps, "vocal_p95": voc_p95,
        **ph, "timings": timings,
    }
