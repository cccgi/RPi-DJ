"""Diagnostic: is our beat grid on the kicks, and is our downbeat on PulseCrate's bar line?

For every cached T0 track:
  - kick phase: where the kick-range onsets (< 150 Hz) sit relative to OUR beat grid (should be ~0 ms);
  - PulseCrate phase: our downbeat vs PulseCrate's downbeat, in beats (beat phase) and mod 4 (bar phase).
    python diag_phase.py [--workers 10]
"""
from __future__ import annotations

import argparse
import json
import pickle
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from t_mpl0 import decode, grid_offset  # noqa: E402

PC_DB = "file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro"


STEMS = Path(r"G:\PulseCrate-AI\data\stems_preview")


def one(args):
    pid, path, bpm, downbeat, dur, pc_bpm, pc_db = args
    beat = 60.0 / bpm
    sr = 11025
    meta = STEMS / pid / "meta.json"
    if meta.exists():
        # Demucs DRUMS stem (42 s preview): kicks with no bassline in the way -> clean reference
        mt = json.loads(meta.read_text(encoding="utf-8"))
        st = float(mt["start_sec"])
        d = decode(str(STEMS / pid / "drums.mp3"), 0.0, 60.0, sr, 1)[:, 0]
        y = np.zeros(int((st + len(d) / sr + 1) * sr), np.float32)
        y[int(st * sr):int(st * sr) + len(d)] = d
        t_a, t_b = st + 1.0, st + len(d) / sr - 1.0
    else:
        y = decode(path, 0.0, dur, sr, 1)[:, 0]
        t_a, t_b = 0.2 * dur, 0.8 * dur
    k0 = int(np.ceil((t_a - downbeat) / beat))
    grid = downbeat + beat * np.arange(k0, int((t_b - downbeat) / beat))
    seg0 = grid[0]
    kick = grid_offset(y[int(seg0 * sr):int(t_b * sr)], sr, grid - seg0, beat)
    out = {"id": pid, "bpm": bpm, "kick_off_ms": round(1000 * kick, 1), "kick_off_beats": round(kick / beat, 3)}
    if pc_bpm and pc_db is not None:
        pcb = 60.0 / pc_bpm
        d = (downbeat - pc_db) / pcb
        out["pc_beat_phase"] = round((d + 0.5) % 1 - 0.5, 3)     # fraction of a beat
        out["pc_bar_phase"] = round((d + 2) % 4 - 2, 2)          # beats off the bar line (-2..2)
        out["pc_bpm"] = pc_bpm
        # PulseCrate's own grid against the kicks, same method
        k1 = int(np.ceil((t_a - pc_db) / pcb))
        g2 = pc_db + pcb * np.arange(k1, int((t_b - pc_db) / pcb))
        out["pc_kick_off_ms"] = round(1000 * grid_offset(y[int(g2[0] * sr):int(t_b * sr)], sr, g2 - g2[0], pcb), 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=10)
    a = ap.parse_args()
    con = sqlite3.connect(PC_DB, uri=True)
    pc = {r[0]: (r[1], r[2]) for r in con.execute("select id, bpm, downbeat_sec from tracks")}
    jobs = []
    for p in sorted((HERE / "t0_out").glob("*.pkl")):
        f = pickle.load(open(p, "rb"))
        pb, pd = pc.get(p.stem, (None, None))
        jobs.append((p.stem, f["path"], f["bpm"], f["downbeat_sec"], f["duration_sec"], pb, pd))
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(one, jobs))
    (HERE / "diag_phase.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    ko = np.array([abs(r["kick_off_beats"]) for r in res])
    print(f"tracks {len(res)}")
    print(f"OUR grid vs kicks: |off| <= 0.08 beat {100 * np.mean(ko <= 0.08):.1f} %, near half beat (>=0.35) {100 * np.mean(ko >= 0.35):.1f} %, "
          f"median {np.median([abs(r['kick_off_ms']) for r in res]):.1f} ms")
    pk = np.array([abs(r["pc_kick_off_ms"]) * r["pc_bpm"] / 60000 for r in res if "pc_kick_off_ms" in r])
    print(f"PULSECRATE grid vs kicks: |off| <= 0.08 beat {100 * np.mean(pk <= 0.08):.1f} %, near half beat {100 * np.mean(pk >= 0.35):.1f} %")
    same_bpm = [r for r in res if "pc_beat_phase" in r and abs(r["bpm"] - r["pc_bpm"]) < 0.5]
    bp = np.array([abs(r["pc_beat_phase"]) for r in same_bpm])
    bar = np.array([abs(r["pc_bar_phase"]) for r in same_bpm])
    print(f"vs PulseCrate (same BPM, n={len(same_bpm)}): beat phase within 0.08 {100 * np.mean(bp <= 0.08):.1f} %, half-beat {100 * np.mean(bp >= 0.35):.1f} %; "
          f"bar line within 0.25 beat {100 * np.mean(bar <= 0.25):.1f} %, off by exactly 1/2/3 beats {100 * np.mean((bar > 0.75) & (np.abs(bar - np.round(bar)) <= 0.25)):.1f} %")


if __name__ == "__main__":
    main()
