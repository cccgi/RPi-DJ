"""Separate short audio windows into 4 stems with Demucs htdemucs on the GPU (PC only, T-MPL0 stem arm).

Runs in PulseCrate's conda env (torch + demucs + CUDA), NOT in analysis/.venv:
    C:\\Users\\Admin\\.conda\\envs\\beatremake\\python.exe stem_windows.py jobs.json
jobs.json: [{"path": ..., "start": sec, "dur": sec, "tempo": 1.0, "out": ".../x.npz"}, ...]
Each window is decoded with ffmpeg at 44.1 kHz stereo (Rubber Band time-stretch when tempo != 1, like
t_mpl0.decode), separated, and saved as float16 npz with keys drums, bass, other, vocals, mix (N x 2).
Existing outputs are skipped (resumable).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model

SR = 44100


def decode(path: str, start: float, dur: float, tempo: float) -> np.ndarray:
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, start):.4f}", "-t", f"{dur:.4f}", "-i", path]
    if abs(tempo - 1.0) > 1e-6:
        cmd += ["-af", f"rubberband=tempo={tempo:.6f}"]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    y = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.float32)
    return y.reshape(-1, 2).copy()


@torch.inference_mode()
def main() -> None:
    jobs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = get_model("htdemucs").to(dev).eval()
    names = list(model.sources)
    t_all = time.perf_counter()
    for j in jobs:
        out = Path(j["out"])
        if out.exists():
            continue
        y = decode(j["path"], j["start"], j["dur"], j.get("tempo", 1.0))
        wav = torch.from_numpy(y.T.copy())
        ref = wav.mean(0)
        mu, sd = ref.mean(), ref.std().clamp(min=1e-5)
        with torch.amp.autocast("cuda", dtype=torch.float16, enabled=dev.type == "cuda"):
            s = apply_model(model, ((wav - mu) / sd).unsqueeze(0), shifts=0, split=True, overlap=0.25,
                            progress=False, device=dev)[0]
        s = (s.float() * sd + mu).cpu().numpy()          # (4, 2, N)
        out.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(out, mix=y.astype(np.float16), **{n: s[i].T.astype(np.float16) for i, n in enumerate(names)})
        print(f"{out.name}: {len(y) / SR:.1f} s", flush=True)
    print(f"done {len(jobs)} jobs in {time.perf_counter() - t_all:.0f} s")


if __name__ == "__main__":
    main()
