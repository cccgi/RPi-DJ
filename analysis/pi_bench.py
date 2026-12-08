"""On-device analyzer benchmark (runs ON the Pi): extract every file in music/, one at a time, with timings and
peak RSS; writes out/<id>.pkl for comparison with the PC results.

  cd ~/rpi-dj-analyzer && nice -n 10 .venv/bin/python pi_bench.py
"""
import json
import pickle
import resource
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rpidj_analysis import features  # noqa: E402

OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
rows = []
for f in sorted((HERE / "music").iterdir()):
    t0 = time.perf_counter()
    feat = features.extract(str(f))
    sec = time.perf_counter() - t0
    with open(OUT / f"{f.stem}.pkl", "wb") as fh:
        pickle.dump(feat, fh, protocol=pickle.HIGHEST_PROTOCOL)
    row = {"id": f.stem, "dur": round(feat["duration_sec"], 1), "sec": round(sec, 1),
           "x_realtime": round(feat["duration_sec"] / sec, 1),
           "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
           "timings": feat.get("timings", {})}
    rows.append(row)
    print(json.dumps(row), flush=True)
(OUT / "bench.json").write_text(json.dumps(rows, indent=1))
