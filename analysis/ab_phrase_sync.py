"""A/B: _phrase_phase with librosa.util.sync default padding (column k = beat k-1, suspected off-by-one)
vs explicit boundaries (column k = beat k). Scores the bar line against beat_this downbeats on N tracks.

  python ab_phrase_sync.py [N] [workers]
"""
import concurrent.futures as cf
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
REF = HERE / "ref_downbeats"


def _variant_fixed(mix, sr, grid):
    import librosa
    if grid.size < 48:
        return 0
    M = librosa.feature.melspectrogram(y=mix, sr=sr, n_fft=1024, hop_length=512, n_mels=24, fmax=5000.0)
    L = np.log1p(1000.0 * M)
    fr = np.clip(librosa.time_to_frames(grid, sr=sr, hop_length=512), 0, L.shape[1] - 1)
    idx = np.unique(np.append(fr, L.shape[1]))
    B = librosa.util.sync(L, idx, aggregate=np.mean, pad=False)[:, :grid.size]
    nb = B.shape[1]
    cs = np.cumsum(np.pad(B, ((0, 0), (1, 0))), axis=1)
    nov = np.zeros(nb)
    for k in range(4, nb - 4):
        nov[k] = float(np.linalg.norm((cs[:, k + 4] - cs[:, k]) / 4.0 - (cs[:, k] - cs[:, k - 4]) / 4.0))
    s4 = np.array([nov[p::4].mean() for p in range(4)])
    s16 = np.array([nov[o::16].mean() for o in range(16)])
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    return int(np.argmax(z(s16) + z(s4)[np.arange(16) % 4]))


def bar_err(downbeat, bpm, ref_db):
    """Beats (0..3) from our bar line to beat_this's downbeat phase (median over the track)."""
    beat = 60.0 / bpm
    d = ((np.asarray(ref_db) - downbeat) / beat) % 4.0
    return int(np.round(np.median(d))) % 4


def work(item):
    pid, path = item
    from rpidj_analysis import features as F
    ref = json.loads((REF / f"{pid}.json").read_text())
    mix = F.decode_mono(path)
    out = {}
    orig = F._phrase_phase
    for name, fn in (("current", orig), ("fixed", _variant_fixed)):
        F._phrase_phase = fn
        bpm, beats, db, _ = F.detect_beats(mix)
        out[name] = bar_err(db, bpm, ref["downbeats"])
    F._phrase_phase = orig
    return pid, out


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    c = sqlite3.connect("file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro", uri=True)
    rows = [(r[0], r[1]) for r in c.execute("SELECT id, file_path FROM tracks ORDER BY id")]
    rows = [r for r in rows if (REF / f"{r[0]}.json").exists()][:n]
    res = {"current": [], "fixed": []}
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for pid, o in ex.map(work, rows):
            for k, v in o.items():
                res[k].append(v)
    for k, v in res.items():
        v = np.array(v)
        print(f"{k:8s} n={v.size} bar OK {100 * np.mean(v == 0):.1f} %  off by +1/+2/+3 beats: "
              f"{100 * np.mean(v == 1):.1f} / {100 * np.mean(v == 2):.1f} / {100 * np.mean(v == 3):.1f} %")
