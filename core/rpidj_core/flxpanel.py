"""FLX-10 BEAT FX panel text (effect name, beat value, BPM): the SysEx rekordbox sends.

Decoded 2026-12-09 from rekordbox's own driver (djplay::MidiMapDDJFLX10::onBeatFxChanged / onEffectsInfoChanged /
makeBeatInfo / makeEffectsInfo / getBpmInfoMessage; see docs/research/rekordbox-flx10-re.md section 3):

  header  F0 00 40 05 00 00 04 01 00                      (Pioneer 00 40 05)
  beat    header 00 0B + 6 packed bytes (text <= 5 chars: "1/16", "3/4", "+1/2", "50%") + F7     (18 bytes)
  bpm     header 00 0C + 6 nibbles of round(bpm*100), MSB first (all 0F = no BPM) + !calcMode + 00 + F7 (20 bytes)
  effect  header 00 0A 00 28 00 26 + 38 packed bytes (unit index 0, then the name <= 32 chars) + F7    (54 bytes)

Text packing: LSB-first bit stream of 8-bit characters cut into 7-bit bytes (v = sum c[k] << 8k; out[i] = v >> 7i).

The FLX-10's MIDI port is shared with Mixxx through the ALSA sequencer: `aseqsend` writes to it next to Mixxx.
Nothing here is in the audio path; if sending fails the panel just shows stale text.
"""
from __future__ import annotations

import subprocess
import threading
import time
from typing import List, Optional

from .flxinput import find_port

HEADER = [0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x01, 0x00]


def pack_text(data: bytes, n_out: int) -> List[int]:
    """rekordbox's 8-bit -> 7-bit packing (LSB-first bit stream), padded/truncated to n_out bytes."""
    v = 0
    for k, c in enumerate(data):
        v |= (c & 0x7F) << (8 * k)
    return [(v >> (7 * i)) & 0x7F for i in range(n_out)]


def beat_msg(text: str) -> List[int]:
    return HEADER + [0x00, 0x0B] + pack_text(text.encode("ascii", "replace")[:5], 6) + [0xF7]


def bpm_msg(bpm: float, auto: bool = True) -> List[int]:
    if bpm > 0:
        v = int(round(bpm * 100)) & 0xFFFFFF
        nib = [(v >> s) & 0x0F for s in (20, 16, 12, 8, 4, 0)]
    else:
        nib = [0x0F] * 6
    # rekordbox sends !bpmCalcMode here; which polarity means AUTO is still to be confirmed on hardware
    return HEADER + [0x00, 0x0C] + nib + [0x00 if auto else 0x01, 0x00, 0xF7]


def effect_msg(name: str, unit: int = 0) -> List[int]:
    return HEADER + [0x00, 0x0A, 0x00, 0x28, 0x00, 0x26] + \
        pack_text(bytes([unit & 0x7F]) + name.encode("ascii", "replace")[:32], 38) + [0xF7]


def hexs(msg: List[int]) -> str:
    return " ".join(f"{b:02X}" for b in msg)


class FxPanel:
    """Keeps the panel's wanted text and (re)sends it: on change, and to a new FLX-10 port (wake / replug)."""

    def __init__(self) -> None:
        self.effect, self.beat, self.bpm = "", "", 0.0
        self._sent_port: Optional[str] = None
        self._dirty = {"effect": True, "beat": True, "bpm": True}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self.errors = 0
        threading.Thread(target=self._loop, name="flxpanel", daemon=True).start()

    def update(self, effect: Optional[str] = None, beat: Optional[str] = None, bpm: Optional[float] = None) -> None:
        with self._lock:
            if effect is not None and effect != self.effect:
                self.effect, self._dirty["effect"] = effect, True
            if beat is not None and beat != self.beat:
                self.beat, self._dirty["beat"] = beat, True
            if bpm is not None and abs(bpm - self.bpm) >= 0.05:
                self.bpm, self._dirty["bpm"] = bpm, True
        self._wake.set()

    @staticmethod
    def _send(port: str, msg: List[int]) -> bool:
        try:
            r = subprocess.run(["aseqsend", "-p", port, hexs(msg)], capture_output=True, timeout=3)
            return r.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _build(self, k: str) -> Optional[List[int]]:
        if k == "effect":
            return effect_msg(self.effect) if self.effect else None
        if k == "beat":
            return beat_msg(self.beat) if self.beat else None
        return bpm_msg(self.bpm)

    def _loop(self) -> None:
        port: Optional[str] = None
        last_look = 0.0
        while True:
            self._wake.wait(timeout=2.0)
            self._wake.clear()
            now = time.monotonic()
            if port is None or now - last_look > 5.0:
                port, last_look = find_port(), now
            if port is None:
                self._sent_port = None
                continue
            with self._lock:
                if port != self._sent_port:          # new FLX-10 client (woke up / replugged): send everything
                    self._dirty = {k: True for k in self._dirty}
                todo = [(k, self._build(k)) for k, d in self._dirty.items() if d]
                self._dirty = {k: False for k in self._dirty}
            ok = True
            for k, msg in todo:
                if msg is None:
                    continue
                if not self._send(port, msg):
                    ok = False
                    self.errors += 1
                    with self._lock:
                        self._dirty[k] = True
            if ok:
                self._sent_port = port
            else:
                port = None                          # look the port up again next round
