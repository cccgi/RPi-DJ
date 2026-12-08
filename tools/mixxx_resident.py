#!/usr/bin/env python3
"""Keep the local Mixxx interface available independently of USB controller
state, and silently reopen its sound engine when the FLX-10 reconnects.

Pairs with the RPI_DJ_SILENT_SOUND patch in mixxxmainwindow.cpp: that patch
skips Mixxx's own modal sound-error dialogs and watches /run/rpi-dj for a
"sound-reload" trigger file. This script is what creates that trigger file,
by polling for the FLX-10's USB vendor:product id.
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path

MIXXX_BINARY = "/usr/local/bin/mixxx-rpi-dj"   # symlink -> /opt/mixxx-2.6/bin/mixxx; roll back: point it at /usr/bin/mixxx.rpi-dj-patched
FLX10_VENDOR_PRODUCT = "2b73:0041"
TRIGGER_DIR = Path("/run/rpi-dj")
TRIGGER_FILE = TRIGGER_DIR / "sound-reload"
POLL_SECONDS = 2.0


FLX10_CARD = Path("/proc/asound/DDJFLX10")      # ALSA card id symlink: exists only while the driver is bound
FLX10_READY = Path("/run/rpi-dj/flx10-ready")   # written by flx10_unlock.py (udev -> rpi-dj-flx10-unlock.service)
VID, PID = "2b73", "0041"


def flx10_usb_token() -> str | None:
    """'<busnum>-<devnum>' of the FLX-10 on USB (devnum changes on every re-enumeration, e.g. wake from standby)."""
    for d in Path("/sys/bus/usb/devices").iterdir():
        try:
            if (d / "idVendor").read_text().strip() == VID and (d / "idProduct").read_text().strip() == PID:
                return f"{(d / 'busnum').read_text().strip()}-{(d / 'devnum').read_text().strip()}"
        except OSError:
            continue
    return None


def flx10_ready() -> str | None:
    """Token of an FLX-10 that is on USB, UNLOCKED for audio and has its ALSA card; else None.
    2026-12-08 16:10 root cause: without the vendor unlock the FLX-10 shows NO AUDIO DRIVER and stays silent while
    ALSA/Mixxx look fine, so Mixxx must only be (re)started for an unlocked device."""
    tok = flx10_usb_token()
    if tok is None or not FLX10_CARD.exists():
        return None
    try:
        return tok if FLX10_READY.read_text().strip() == tok else None
    except OSError:
        return None


def watch_hotplug(stop_event: threading.Event, arrived: threading.Event) -> None:
    """Flag every new ready FLX-10 (absent/locked -> ready, or ready under a new USB token)."""
    last = flx10_ready()
    while not stop_event.wait(POLL_SECONDS):
        now = flx10_ready()
        if now and now != last:
            arrived.set()
            try:
                TRIGGER_DIR.mkdir(parents=True, exist_ok=True)
                TRIGGER_FILE.touch()
            except OSError:
                pass
        last = now


CANONICAL_SOUNDCONFIG = Path("/etc/rpi-dj/mixxx-soundconfig.xml")
AUDIO_BUFFER_FILE = Path("/var/lib/rpi-dj/audio-buffer")


def restore_sound_config(settings: str) -> None:
    """Write the known-good FLX-10 routing before every Mixxx start.
    Mixxx rewrites soundconfig.xml on exit and DROPS any device it could not match (FLX-10 asleep at start),
    so one start without the FLX-10 silently removed the routing for good (seen 2026-12-08)."""
    try:
        if CANONICAL_SOUNDCONFIG.is_file():
            data = CANONICAL_SOUNDCONFIG.read_bytes()
            # SYSTEM tab audio buffer (rpi-dj-core writes the Mixxx latency index; 2026-12-08)
            try:
                idx = int(AUDIO_BUFFER_FILE.read_text().strip())
                if 1 <= idx <= 6:
                    data = re.sub(rb'latency="\d+"', b'latency="%d"' % idx, data, count=1)
            except (OSError, ValueError):
                pass
            target = Path(settings) / "soundconfig.xml"
            tmp = target.with_suffix(".xml.rpidj-tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
    except OSError:
        pass


def main() -> int:
    settings = os.environ.get("RPI_DJ_MIXXX_SETTINGS", "/var/lib/rpi-dj/profiles/2gb/mixxx")
    env = dict(os.environ)
    env["RPI_DJ_SILENT_SOUND"] = "1"

    stop_event = threading.Event()
    arrived = threading.Event()
    watcher_thread = threading.Thread(target=watch_hotplug, args=(stop_event, arrived), daemon=True)
    watcher_thread.start()

    while True:
        restore_sound_config(settings)
        # FLX-10 on USB but not unlocked yet (boot, or just woke): give the unlock service a moment so Mixxx opens
        # an unlocked device instead of starting deaf and being restarted again.
        deadline = time.monotonic() + 20
        while flx10_usb_token() and not flx10_ready() and time.monotonic() < deadline:
            time.sleep(0.5)
        arrived.clear()
        child = subprocess.Popen(
            [MIXXX_BINARY, "--full-screen", "--settings-path", settings],
            stdin=subprocess.DEVNULL,
            close_fds=True,
            env=env,
        )
        while child.poll() is None:
            # Mixxx scans MIDI controllers only at startup and never re-opens a controller that went away. So
            # whenever the FLX-10 (re)appears -- Mixxx started without it, OR it auto-standbyed/unplugged and came
            # back -- restart Mixxx once (nothing can be audible: its sound device is the FLX-10) so both the
            # controller mapping and the sound device open. `arrived` fires only on an absent->present edge.
            # 2026-12-08 15:40: the old "only if started without it" rule left Mixxx deaf after a standby.
            # 16:10: arrival now means "a NEWLY UNLOCKED FLX-10" (ready token), not merely "on USB".
            if arrived.wait(1.0):
                time.sleep(1)
                child.terminate()
                try:
                    child.wait(timeout=120)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                break
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
