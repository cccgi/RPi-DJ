#!/usr/bin/env python3
"""DDJ-FLX10 audio unlock -- must run every time the FLX-10 appears on USB (boot, replug, wake from standby).

Root cause (2026-12-08 16:10): without the vendor handshake that Pioneer's Windows/Mac driver sends, the FLX-10 shows
"NO AUDIO DRIVER" on both jog screens and its audio clock never starts. snd-usb-audio still creates the card and Mixxx
"plays" into it (PCM RUNNING, VU meters move) while nothing comes out. The device forgets the unlock on every power
cycle / standby, so this runs from udev (91-rpi-dj-flx10.rules -> rpi-dj-flx10-unlock.service) on each USB add.

Sequence (reverse-engineered by Veezuhz, flx10_unlock_v2.py; see docs/phase1/research-notes):
  1. unbind snd-usb-audio from the FLX-10's interfaces (so it re-probes later),
  2. seven vendor OUT control transfers: bmRequestType 0x40, bRequest 3, (wValue, wIndex) below,
  3. bind snd-usb-audio again -> fresh probe of the now-unlocked clock/streams.
Then /run/rpi-dj/flx10-ready gets this device's "<busnum>-<devnum>" token. mixxx_resident.py only (re)starts Mixxx
for a device whose token is ready, so Mixxx never opens a locked FLX-10.

No pyusb on the Pi: the control transfers go through the kernel's usbdevfs ioctl directly. Run as root.
"""
from __future__ import annotations

import fcntl
import glob
import os
import struct
import sys
import time

VID, PID = "2b73", "0041"
VENDOR_CMDS = [(0x0100, 0xC028), (0x0000, 0xC029), (0x0200, 0xC013), (0x0000, 0xC02B),
               (0x0100, 0xC026), (0x0000, 0xC01D), (0x0100, 0xC027)]
READY = "/run/rpi-dj/flx10-ready"
CARD = "/proc/asound/DDJFLX10"
DRV = "/sys/bus/usb/drivers/snd-usb-audio"
# struct usbdevfs_ctrltransfer {u8 bRequestType, bRequest; u16 wValue, wIndex, wLength; u32 timeout; void *data}
# = 24 bytes on 64-bit; USBDEVFS_CONTROL = _IOWR('U', 0, struct) = 0xC0185500
USBDEVFS_CONTROL = 0xC0185500


def log(msg: str) -> None:
    print(f"flx10-unlock: {msg}", flush=True)


def read(path: str) -> str:
    with open(path) as f:
        return f.read().strip()


def find_device() -> str | None:
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            if read(f"{d}/idVendor") == VID and read(f"{d}/idProduct") == PID:
                return d
        except OSError:
            continue
    return None


def token(dev: str) -> str:
    return f"{read(dev + '/busnum')}-{read(dev + '/devnum')}"


def audio_interfaces(dev: str) -> list[str]:
    out = []
    for intf in sorted(glob.glob(f"{dev}/*:*")):
        link = os.path.join(intf, "driver")
        if os.path.islink(link) and os.path.basename(os.readlink(link)) == "snd-usb-audio":
            out.append(os.path.basename(intf))
    return out


def sysfs_write(path: str, value: str) -> None:
    with open(path, "w") as f:
        f.write(value)


def control_out(fd: int, w_value: int, w_index: int) -> None:
    req = bytearray(struct.pack("=BBHHHIxxxxQ", 0x40, 3, w_value, w_index, 0, 1000, 0))
    fcntl.ioctl(fd, USBDEVFS_CONTROL, req)


def main() -> int:
    if os.geteuid() != 0:
        log("needs root")
        return 2
    dev = None
    for _ in range(20):                        # udev can start us a moment before sysfs is complete
        dev = find_device()
        if dev:
            break
        time.sleep(0.25)
    if not dev:
        log("FLX-10 not on USB")
        return 1
    tok = token(dev)
    try:
        os.remove(READY)                       # not ready until this device is unlocked
    except FileNotFoundError:
        pass
    intfs = []
    for _ in range(20):                        # wait for snd-usb-audio to claim it (it probes right after add)
        intfs = audio_interfaces(dev)
        if intfs:
            break
        time.sleep(0.25)
    log(f"device {os.path.basename(dev)} token {tok}, snd-usb-audio on {intfs}")
    for i in intfs:
        try:
            sysfs_write(f"{DRV}/unbind", i)
        except OSError as e:
            log(f"unbind {i}: {e}")
    time.sleep(0.3)
    node = f"/dev/bus/usb/{int(read(dev + '/busnum')):03d}/{int(read(dev + '/devnum')):03d}"
    fd = os.open(node, os.O_RDWR)
    failed = 0
    try:
        for n, (wv, wi) in enumerate(VENDOR_CMDS, 1):
            try:
                control_out(fd, wv, wi)
            except OSError as e:
                failed += 1
                log(f"vendor cmd {n}/7 wValue=0x{wv:04X} wIndex=0x{wi:04X} failed: {e}")
            time.sleep(0.005)
    finally:
        os.close(fd)
    time.sleep(0.5)
    for i in intfs:                            # binding the first one re-claims its siblings (ENODEV/EBUSY on them)
        if os.path.islink(f"{dev}/{i}/driver"):
            continue
        try:
            sysfs_write(f"{DRV}/bind", i)
        except OSError as e:
            log(f"bind {i}: {e}")
    for _ in range(40):                        # card + MIDI come back with the re-probe
        if os.path.exists(CARD):
            break
        time.sleep(0.25)
    if failed or not os.path.exists(CARD):
        log(f"FAILED: {failed} vendor commands failed, card present={os.path.exists(CARD)}")
        return 1
    if find_device() != dev or token(dev) != tok:
        log("device changed during unlock")
        return 1
    os.makedirs(os.path.dirname(READY), exist_ok=True)
    with open(READY + ".tmp", "w") as f:
        f.write(tok + "\n")
    os.chmod(READY + ".tmp", 0o644)
    os.replace(READY + ".tmp", READY)
    log(f"unlocked, ready token {tok}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
