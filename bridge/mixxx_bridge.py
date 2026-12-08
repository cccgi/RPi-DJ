"""Python side of the patch-free RPi-DJ Bridge: talks to the RPi-DJ-Bridge Mixxx mapping over an ALSA raw MIDI
device of snd-virmidi (e.g. /dev/snd/midiC3D0). See RPi-DJ-Bridge.js for the text protocol.

    br = Bridge.open()                     # finds the first VirMIDI card
    br.set([("[Channel1]", "volume", 0.5)])
    br.get([("[Channel1]", "playposition")])  -> {("[Channel1]", "playposition"): 0.1234}
"""
from __future__ import annotations

import glob
import os
import select
import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Cmd = Tuple[str, str, float]
MAX_TEXT = 900


def find_virmidi() -> Optional[str]:
    for idf in sorted(glob.glob("/proc/asound/card*/id")):
        with open(idf) as f:
            if f.read().strip().lower().startswith("virmidi"):
                card = idf.split("card")[1].split("/")[0]
                dev = f"/dev/snd/midiC{card}D0"
                if os.path.exists(dev):
                    return dev
    return None


class Bridge:
    def __init__(self, dev: str):
        self.dev = dev
        self.fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
        self.buf = bytearray()
        self.seq = 0

    @classmethod
    def open(cls, dev: Optional[str] = None) -> "Bridge":
        dev = dev or find_virmidi()
        if not dev:
            raise RuntimeError("no snd-virmidi device (sudo modprobe snd-virmidi)")
        return cls(dev)

    def close(self) -> None:
        os.close(self.fd)

    # ---- low level
    def _send_text(self, text: str) -> None:
        data = b"\xf0\x7d" + text.encode("ascii") + b"\xf7"
        view = memoryview(data)
        while view:
            try:
                n = os.write(self.fd, view)
                view = view[n:]
            except BlockingIOError:
                select.select([], [self.fd], [], 0.05)

    def _batches(self, parts: Iterable[str]) -> List[str]:
        out, cur = [], ""
        for p in parts:
            if cur and len(cur) + len(p) + 1 > MAX_TEXT:
                out.append(cur)
                cur = ""
            cur += (";" if cur else "") + p
        if cur:
            out.append(cur)
        return out

    def _read_messages(self, timeout: float) -> List[str]:
        end = time.monotonic() + timeout
        msgs: List[str] = []
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            r, _, _ = select.select([self.fd], [], [], left)
            if not r:
                break
            try:
                self.buf += os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            while True:
                s = self.buf.find(b"\xf0")
                e = self.buf.find(b"\xf7", s + 1) if s >= 0 else -1
                if s < 0 or e < 0:
                    if s > 0:
                        del self.buf[:s]
                    break
                body = bytes(self.buf[s + 1:e])
                del self.buf[:e + 1]
                if body[:1] == b"\x7d":
                    msgs.append(body[1:].decode("ascii", "replace"))
            if msgs:
                break
        return msgs

    # ---- API
    def set(self, cmds: Sequence[Cmd]) -> None:
        for t in self._batches(f"S|{g}|{k}|{float(v):.6g}" for g, k, v in cmds):
            self._send_text(t)

    def exists(self, keys: Sequence[Tuple[str, str]], timeout: float = 1.0) -> Dict[Tuple[str, str], Optional[bool]]:
        """Which controls exist (get() reads unknown controls as 0)."""
        r = self.get(keys, timeout, op="E")
        return {k: (None if v is None else bool(v)) for k, v in r.items()}

    def get(self, keys: Sequence[Tuple[str, str]], timeout: float = 0.5, op: str = "G") -> Dict[Tuple[str, str], Optional[float]]:
        ids = {}
        parts = []
        for g, k in keys:
            self.seq = (self.seq % 99999) + 1
            ids[str(self.seq)] = (g, k)
            parts.append(f"{op}|{self.seq}|{g}|{k}")
        for t in self._batches(parts):
            self._send_text(t)
        out: Dict[Tuple[str, str], Optional[float]] = {gk: None for gk in keys}
        end = time.monotonic() + timeout
        while any(v is None for v in out.values()) and time.monotonic() < end:
            for m in self._read_messages(end - time.monotonic()):
                for r in m.split(";"):
                    f = r.split("|")
                    if len(f) == 3 and f[0] == "R" and f[1] in ids:
                        try:
                            out[ids[f[1]]] = float(f[2])
                        except ValueError:
                            out[ids[f[1]]] = None
        return out

    def find_effect(self, knobs: int = 4, buttons: int = 2, unit: int = 4, slot: int = 1,
                    max_index: int = 40) -> Optional[int]:
        """1-based index (Mixxx [..._EffectN],loaded_effect) of the first effect with this knob/button count.
        Mixxx exposes no effect names to controls, and the list order depends on the user's settings, so the
        Echo is found by signature: 4 knobs (time, feedback, ping-pong, send) + 2 buttons (quantize, triplet) is
        unique among Mixxx 2.5 effects (checked on the Pi). Leaves the found effect loaded in that slot."""
        s = f"[EffectRack1_EffectUnit{unit}_Effect{slot}]"
        for i in range(1, max_index + 1):
            self.set([(s, "loaded_effect", i)])
            time.sleep(0.1)
            r = self.get([(s, "loaded_effect"), (s, "num_parameters"), (s, "num_button_parameters")])
            if r[(s, "loaded_effect")] != i:          # past the end of the list
                return None
            if r[(s, "num_parameters")] == knobs and r[(s, "num_button_parameters")] == buttons:
                return i
        return None

    def ping(self, timeout: float = 1.0) -> bool:
        self.seq = (self.seq % 99999) + 1
        sid = str(self.seq)
        self._send_text(f"P|{sid}")
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for m in self._read_messages(end - time.monotonic()):
                if f"R|{sid}|pong" in m.split(";"):
                    return True
        return False
