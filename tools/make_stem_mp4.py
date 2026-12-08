#!/usr/bin/env python3
"""Pack a track + its 4 PulseCrate stems (drums, bass, other, vocals) into an NI-format .stem.mp4 for Mixxx 2.6.

Mixxx 2.6 (src/track/steminfoimporter.cpp, src/sources/soundsourcestem.cpp) needs:
  * 5 stereo audio streams with the same codec and sample rate: stream 0 = full mix, 1..4 = stems;
  * a JSON manifest in the moov/udta/stem box: {"version": 1, "stems": [{"name", "color"} x 4], "mastering_dsp": {...}}.

Usage:  make_stem_mp4.py <full mix audio> <stem dir with drums/bass/other/vocals.mp3> <out.stem.mp4>
ffmpeg writes moov after mdat (no faststart), so growing moov does not move any sample offsets.
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

STEMS = (("drums", "Drums", "#009E73"), ("bass", "Bass", "#D55E00"),
         ("other", "Melody", "#CC79A7"), ("vocals", "Vocals", "#56B4E9"))
MANIFEST = {
    "version": 1,
    "stems": [{"name": n, "color": c} for _, n, c in STEMS],
    "mastering_dsp": {
        "compressor": {"enabled": False, "ratio": 3, "output_gain": 0.5, "release": 0.3, "attack": 0.003,
                       "input_gain": 0.5, "threshold": 0, "hp_cutoff": 300, "dry_wet": 50},
        "limiter": {"enabled": False, "release": 0.05, "threshold": 0, "ceiling": -0.35},
    },
}


def boxes(buf: bytes, start: int, end: int):
    """Yield (type, box_start, box_size, header_size) for the boxes in buf[start:end]."""
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", buf[i:i + 8])
        hdr = 8
        if size == 1:
            size, hdr = struct.unpack(">Q", buf[i + 8:i + 16])[0], 16
        elif size == 0:
            size = end - i
        yield typ.decode("latin1"), i, size, hdr
        i += size


def add_stem_box(mp4: bytes) -> bytes:
    payload = json.dumps(MANIFEST).encode() + b"\0"
    stem = struct.pack(">I4s", 8 + len(payload), b"stem") + payload
    for typ, mo, msize, mhdr in boxes(mp4, 0, len(mp4)):
        if typ != "moov":
            continue
        if mo + msize != len(mp4):
            raise SystemExit("moov is not the last box (faststart file?): refusing to shift sample offsets")
        if mhdr != 8:
            raise SystemExit("64-bit moov size not supported")
        udta = next(((uo, us) for t, uo, us, uh in boxes(mp4, mo + 8, mo + msize) if t == "udta"), None)
        if udta:
            uo, us = udta
            body = mp4[:uo] + struct.pack(">I", us + len(stem)) + mp4[uo + 4:uo + us] + stem + mp4[uo + us:]
        else:
            body = mp4 + struct.pack(">I4s", 8 + len(stem), b"udta") + stem
        grown = len(body) - len(mp4)
        return body[:mo] + struct.pack(">I", msize + grown) + body[mo + 4:]
    raise SystemExit("no moov box")


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    mix, sdir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    ins = [mix] + [sdir / f"{s}.mp3" for s, _, _ in STEMS]
    for p in ins:
        if not p.is_file():
            raise SystemExit(f"missing {p}")
    tmp = out.with_suffix(".tmp.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for p in ins:
        cmd += ["-i", str(p)]
    for k in range(5):
        cmd += ["-map", f"{k}:a:0"]
    cmd += ["-c:a", "aac", "-b:a", "256k", "-ar", "44100", "-ac", "2", "-map_metadata", "0",
            "-disposition:a:0", "default"] + [x for k in range(1, 5) for x in (f"-disposition:a:{k}", "0")]
    cmd += ["-f", "mp4", str(tmp)]
    subprocess.run(cmd, check=True)
    out.write_bytes(add_stem_box(tmp.read_bytes()))
    tmp.unlink()
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
