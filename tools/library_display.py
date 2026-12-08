#!/usr/bin/env python3
"""Read-only, low-memory secondary library display for the portrait HDMI panel.

This process deliberately never opens Mixxx's database and cannot load, play,
or alter tracks.  It presents the appliance music directory while the FLX-10
and main Mixxx window remain the sole control and audio owners.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import time

MUSIC_EXTENSIONS = {".aac", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
REFRESH_SECONDS = 2


def music_files(root: Path) -> list[Path]:
    try:
        return sorted((path for path in root.rglob("*")
                       if path.is_file() and path.suffix.lower() in MUSIC_EXTENSIONS),
                      key=lambda path: str(path).casefold())
    except OSError:
        return []


def render(root: Path) -> str:
    width, height = shutil.get_terminal_size((100, 45))
    files = music_files(root)
    rows = max(1, height - 5)
    header = f" RPi-DJ LIBRARY  •  {len(files)} TRACKS  •  {root}"
    rule = "─" * max(1, width - 1)
    lines = [header[:width], rule, " #    TRACK", rule]
    for number, path in enumerate(files[:rows], 1):
        label = str(path.relative_to(root))
        lines.append(f" {number:>3}  {label}"[:width])
    if not files:
        lines.append(" No supported audio files found. Add music under /srv/rpi-dj-music."[:width])
    elif len(files) > rows:
        lines.append(f" … {len(files) - rows} more tracks"[:width])
    return "\033[2J\033[H" + "\n".join(lines) + "\n"


def main() -> int:
    root = Path(os.environ.get("RPI_DJ_MUSIC", "/srv/rpi-dj-music"))
    while True:
        sys.stdout.write(render(root))
        sys.stdout.flush()
        time.sleep(REFRESH_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
