"""python3 -m rpidj_core  -> run rpi-dj-core (as user dj). Waits for the bridge port / Mixxx instead of failing."""
from __future__ import annotations

import asyncio
import sys
import time

from .engine import Engine
from .server import SOCK, Server


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else SOCK
    engine = None
    while engine is None:
        try:
            engine = Engine()
        except (RuntimeError, OSError) as e:       # no snd-virmidi yet / library not deployed yet
            print(f"rpi-dj-core: waiting ({e})", flush=True)
            time.sleep(3)
    print(f"rpi-dj-core: serving {path}", flush=True)
    asyncio.run(Server(engine, path).run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
