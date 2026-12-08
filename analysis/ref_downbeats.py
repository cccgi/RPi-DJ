"""Independent downbeat reference with beat_this (CPJKU 2024 neural beat/downbeat tracker), PC only.

    python ref_downbeats.py extract [--workers 4]   # resumable cache: ref_downbeats/<pulsecrate_id>.json
    python ref_downbeats.py compare                 # scores bar lines of our analyzer(s) and PulseCrate

Bar agreement per track = median circular distance (in beats, mod 4) between the reference downbeats and the
candidate's bar lines, over the whole track; agree if <= 0.25 beat. Also reports 'off by 1/2/3 beats'.
Candidates: every analysis/t0_out*/ folder (our analyzer versions) + PulseCrate's downbeat_sec/bpm.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REF = HERE / "ref_downbeats"
PC_DB = "file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro"

_F2B = None


def _init():
    global _F2B
    import torch
    torch.set_num_threads(max(1, (os.cpu_count() or 8) // 4))
    from beat_this.inference import File2Beats
    _F2B = File2Beats(checkpoint_path="final0", device="cpu", dbn=False)


def _one(args):
    pid, path = args
    out = REF / f"{pid}.json"
    if out.exists():
        return pid, "cached"
    t = time.perf_counter()
    try:
        beats, downs = _F2B(path)
        out.write_text(json.dumps({"beats": [round(float(x), 4) for x in beats],
                                   "downbeats": [round(float(x), 4) for x in downs]}), encoding="utf-8")
        return pid, f"{time.perf_counter() - t:.1f}s"
    except Exception as e:
        return pid, f"FAILED {type(e).__name__}: {e}"


def extract(workers: int) -> None:
    REF.mkdir(exist_ok=True)
    con = sqlite3.connect(PC_DB, uri=True)
    rows = [(i, p) for i, p in con.execute("select id, file_path from tracks") if p and Path(p).exists()]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        for k, (pid, msg) in enumerate(ex.map(_one, rows), 1):
            if k % 10 == 0 or msg.startswith("FAILED"):
                print(f"[{k}/{len(rows)}] {time.perf_counter() - t0:.0f}s {pid} {msg}", flush=True)
    print("extract done")


def bar_dist(ref_down: np.ndarray, downbeat: float, bpm: float) -> float:
    """Signed median circular distance (beats, in [-2, 2)) from candidate bar lines to reference downbeats."""
    beat = 60.0 / bpm
    d = ((ref_down - downbeat) / beat + 2.0) % 4.0 - 2.0
    # circular centre on a 4-beat circle, then the median of the values unwrapped around it
    ang = np.angle(np.mean(np.exp(1j * np.pi / 2 * d)))
    c = ang / (np.pi / 2)
    dd = (d - c + 2.0) % 4.0 - 2.0 + c
    return float(np.median(dd))


def compare() -> None:
    con = sqlite3.connect(PC_DB, uri=True)
    pc = {i: (b, d) for i, b, d in con.execute("select id, bpm, downbeat_sec from tracks")}
    cands = {"PulseCrate": {i: v for i, v in pc.items() if v[0] and v[1] is not None}}
    for d in sorted(HERE.glob("t0_out*")):
        c = {}
        for p in d.glob("*.pkl"):
            f = pickle.load(open(p, "rb"))
            c[p.stem] = (f["bpm"], f["downbeat_sec"])
        cands["ours:" + d.name] = c
    refs = {}
    for p in REF.glob("*.json"):
        r = json.loads(p.read_text(encoding="utf-8"))
        if len(r["downbeats"]) >= 16 and len(r["beats"]) >= 64:
            refs[p.stem] = r
    print(f"reference tracks: {len(refs)}")
    for name, c in cands.items():
        res, beat_ok = [], []
        for pid, r in refs.items():
            if pid not in c:
                continue
            bpm, db = c[pid]
            ref_bpm = 60.0 / float(np.median(np.diff(r["beats"])))
            if abs(bpm / ref_bpm - 1) > 0.03:        # tempo disagrees (half/double): bar test meaningless
                continue
            res.append(bar_dist(np.array(r["downbeats"]), db, bpm))
            bd = ((np.array(r["beats"]) - db) / (60.0 / bpm) + 0.5) % 1.0 - 0.5
            beat_ok.append(abs(float(np.median(bd))) <= 0.08)
        a = np.array(res)
        whole = np.abs(np.abs(a) - np.round(np.abs(a))) <= 0.25
        print(f"{name:32s} n={len(a):3d}  bar OK {100 * np.mean(np.abs(a) <= 0.25):5.1f} %  "
              f"off 1/2/3 beats {100 * np.mean(whole & (np.abs(a) > 0.75)):5.1f} %  beat phase OK {100 * np.mean(beat_ok):5.1f} %")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "compare"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    extract(a.workers) if a.cmd == "extract" else compare()


if __name__ == "__main__":
    sys.exit(main())
