"""FLX-10 browse controls -> rpi-dj-core (phase 5).

Reads the FLX-10's ALSA sequencer port next to Mixxx (the sequencer fans out to several readers; proven live on
2026-10-01 by portrait_browser.py, whose parser this is) by running `aseqdump` and parsing its text. The Mixxx mapping
no longer binds these controls (they would move Mixxx's library selection, which core's patch-free loader owns).

MIDI identities (evidence/flx10-browser-capture.json, D1 live capture; aseqdump channels are 0-based):
  Browse rotate (both knobs)  CC   ch 6 #64  value 1 = CW (down), 127 = CCW (up)
  Left knob press  = LOAD L   Note ch 6 #70  (0x96 0x46)
  Right knob press = LOAD R   Note ch 6 #71  (0x96 0x47)
  BACK                        Note ch 6 #101 (0x96 0x65)
  VIEW                        Note ch 6 #122 (0x96 0x7A)
  Deck layer toggle left/right Note ch 2/3 #114 (0x92/0x93 0x72) -- flips 1<->3 / 2<->4
  SHIFT + jog platter turn    CC   ch 0..3 #31 (0xB0..0xB3 0x1F), 64 +- n = relative ticks -> jog screen ZOOM
                              (the Mixxx mapping ignores 0x1F since 2026-12-08: the user doesn't scratch/bend with SHIFT)
"""
from __future__ import annotations

import re
import subprocess
import threading
import time
from typing import Callable, Optional

CC_LINE = re.compile(r"Control change\s+(\d+),\s*controller\s+(\d+),\s*value\s+(\d+)")
NOTE_ON = re.compile(r"Note on\s+(\d+),\s*note\s+(\d+),\s*velocity\s+(\d+)")


def parse(line: str):
    """One aseqdump line -> event tuple or None."""
    m = CC_LINE.search(line)
    if m:
        ch, cc, v = (int(g) for g in m.groups())
        if cc == 31 and ch in (0, 1, 2, 3) and v != 64:
            return ("zoom", ch + 1, v - 64)        # deck number, signed ticks (CW = zoom in)
        if ch == 6 and cc == 64:
            if 1 <= v <= 63:
                return ("browse", v)
            if 65 <= v <= 127:
                return ("browse", v - 128)
        return None
    m = NOTE_ON.search(line)
    if m:
        ch, note, vel = (int(g) for g in m.groups())
        if vel == 0:
            return None
        if ch == 6:
            return {70: ("load", "L"), 71: ("load", "R"), 101: ("back",), 122: ("view",)}.get(note)
        if note == 114 and ch in (2, 3):
            return ("layer", "L" if ch == 2 else "R")
    return None


def find_port() -> Optional[str]:
    """FLX-10's sequencer client:port (the client number changes across replugs)."""
    try:
        out = subprocess.run(["aconnect", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("client ") and "DDJ-FLX10" in s:
            return s.split()[1].rstrip(":") + ":0"
    return None


def subscribed(pid: int) -> Optional[bool]:
    """Is the aseqdump with this pid still subscribed to the FLX-10? None = cannot tell.
    aseqdump does NOT exit when the FLX-10 auto-standbys/unplugs: the kernel drops the subscription and aseqdump
    waits forever on a dead port (seen 2026-12-08 15:23). So the listener has to check the subscription itself."""
    try:
        out = subprocess.run(["aconnect", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    me, flx, block = None, None, None
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("client "):
            cid = s.split()[1].rstrip(":")
            block = "flx" if "DDJ-FLX10" in s else None
            if f"pid={pid}]" in s:
                me = cid
        elif block == "flx" and s.startswith("Connecting To:"):
            flx = s
    if me is None:
        return False
    return flx is not None and re.search(rf"(^|[ ,]){me}:0", flx.split(":", 1)[1]) is not None


class FlxInput(threading.Thread):
    def __init__(self, cb: Callable[[tuple], None]) -> None:
        super().__init__(daemon=True, name="flx-input")
        self.cb = cb
        self.port: Optional[str] = None

    def run(self) -> None:
        while True:
            port = find_port()
            if not port:
                self.port = None
                time.sleep(2)
                continue
            self.port = port
            try:
                p = subprocess.Popen(["aseqdump", "-p", port], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
            except OSError:
                time.sleep(5)
                continue
            threading.Thread(target=self._watchdog, args=(p,), daemon=True, name="flx-watchdog").start()
            try:
                assert p.stdout is not None
                for line in p.stdout:              # ends when the watchdog kills a dead subscription
                    ev = parse(line)
                    if ev:
                        try:
                            self.cb(ev)
                        except Exception as e:     # never let a handler bug kill the listener
                            print("flx-input handler:", e, flush=True)
            finally:
                p.kill()
                p.wait()
            time.sleep(1)

    @staticmethod
    def _watchdog(p: subprocess.Popen) -> None:
        misses = 0
        time.sleep(2)                              # let aseqdump subscribe
        while p.poll() is None:
            ok = subscribed(p.pid)
            misses = misses + 1 if ok is False else 0
            if misses >= 2:                        # dead port: kill -> run() re-finds the FLX-10 and re-subscribes
                print("flx-input: subscription lost, reconnecting", flush=True)
                p.kill()
                return
            time.sleep(2)
