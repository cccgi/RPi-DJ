"""Threaded client for the patch-free RPi-DJ Bridge (snd-virmidi raw MIDI <-> RPi-DJ-Bridge.js in Mixxx).

One reader thread parses every SysEx from Mixxx:
  R|id|value        reply to a G/E/P request -> wakes the waiting caller
  C|group|key|value watched control changed  -> self.values + on_change callback
  R|0|hello         the mapping (re)started, i.e. Mixxx restarted -> watches are re-sent
Writes are serialised by a lock. Every call is safe from any thread.
"""
from __future__ import annotations

import glob
import os
import select
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

Key = Tuple[str, str]
MAX_TEXT = 900


def find_virmidi() -> Optional[str]:
    for idf in sorted(glob.glob("/proc/asound/card*/id")):
        try:
            with open(idf) as f:
                if f.read().strip().lower().startswith("virmidi"):
                    card = idf.split("card")[1].split("/")[0]
                    dev = f"/dev/snd/midiC{card}D0"
                    if os.path.exists(dev):
                        return dev
        except OSError:
            continue
    return None


def _num(s: str) -> Optional[float]:
    try:
        return float(s)
    except ValueError:
        return None


class Link:
    def __init__(self, dev: Optional[str] = None,
                 on_change: Optional[Callable[[Key, float], None]] = None,
                 on_hello: Optional[Callable[[], None]] = None):
        self.dev = dev or find_virmidi()
        if not self.dev:
            raise RuntimeError("no snd-virmidi device")
        self.fd = os.open(self.dev, os.O_RDWR | os.O_NONBLOCK)
        self.on_change = on_change
        self.on_hello = on_hello
        self.values: Dict[Key, float] = {}
        self._watches: List[Key] = []
        self._wlock = threading.Lock()
        self._cv = threading.Condition()
        self._replies: Dict[str, Optional[str]] = {}
        self._seq = 0
        self._buf = bytearray()
        self._stop = False
        self.last_rx = 0.0
        self._t = threading.Thread(target=self._reader, name="link-reader", daemon=True)
        self._t.start()

    # ---------------------------------------------------------------- low level
    def _send_text(self, text: str) -> None:
        data = b"\xf0\x7d" + text.encode("ascii", "replace") + b"\xf7"
        with self._wlock:
            view = memoryview(data)
            while view:
                try:
                    n = os.write(self.fd, view)
                    view = view[n:]
                except BlockingIOError:
                    select.select([], [self.fd], [], 0.05)

    def _send_parts(self, parts: Iterable[str]) -> None:
        cur = ""
        for p in parts:
            if cur and len(cur) + len(p) + 1 > MAX_TEXT:
                self._send_text(cur)
                cur = ""
            cur += (";" if cur else "") + p
        if cur:
            self._send_text(cur)

    def _reader(self) -> None:
        while not self._stop:
            r, _, _ = select.select([self.fd], [], [], 0.5)
            if not r:
                continue
            try:
                self._buf += os.read(self.fd, 8192)
            except BlockingIOError:
                continue
            except OSError:
                time.sleep(0.5)
                continue
            while True:
                s = self._buf.find(b"\xf0")
                if s < 0:
                    self._buf.clear()
                    break
                e = self._buf.find(b"\xf7", s + 1)
                if e < 0:
                    if s > 0:
                        del self._buf[:s]
                    break
                body = bytes(self._buf[s + 1:e])
                del self._buf[:e + 1]
                if body[:1] == b"\x7d":
                    self._handle(body[1:].decode("ascii", "replace"))

    def _handle(self, text: str) -> None:
        self.last_rx = time.monotonic()
        hello = False
        changed: List[Tuple[Key, float]] = []
        with self._cv:
            for part in text.split(";"):
                f = part.split("|")
                if f[0] == "R" and len(f) == 3:
                    if f[1] == "0" and f[2] == "hello":
                        hello = True
                    elif f[1] in self._replies:
                        self._replies[f[1]] = f[2]
                elif f[0] == "C" and len(f) == 4:
                    v = _num(f[3])
                    if v is not None:
                        k = (f[1], f[2])
                        self.values[k] = v
                        changed.append((k, v))
            self._cv.notify_all()
        if self.on_change:
            for k, v in changed:
                try:
                    self.on_change(k, v)
                except Exception:          # a UI/state bug must never kill the reader
                    pass
        if hello:
            threading.Thread(target=self._rewatch, daemon=True).start()

    def _rewatch(self) -> None:
        time.sleep(0.3)
        self._send_watches(list(self._watches))
        if self.on_hello:
            self.on_hello()

    def _send_watches(self, keys: List[Key], chunk: int = 16) -> None:
        """Watches go out in small chunks, each followed by a ping round trip: one big burst of W replies
        (~35 bytes each) overran the 4 KB ALSA raw-MIDI input buffer and values were silently lost
        (seen live 2026-12-08 with ~225 watches)."""
        for i in range(0, len(keys), chunk):
            self._send_parts(f"W|{g}|{k}" for g, k in keys[i:i + chunk])
            self.ping(timeout=1.0)

    def _request(self, parts_by_id: Dict[str, str], timeout: float) -> Dict[str, Optional[str]]:
        with self._cv:
            for i in parts_by_id:
                self._replies[i] = None
        self._send_parts(parts_by_id.values())
        end = time.monotonic() + timeout
        with self._cv:
            while any(self._replies.get(i) is None for i in parts_by_id):
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._cv.wait(left)
            return {i: self._replies.pop(i, None) for i in parts_by_id}

    def _ids(self, n: int) -> List[str]:
        with self._cv:
            out = []
            for _ in range(n):
                self._seq = (self._seq % 999999) + 1
                out.append(str(self._seq))
            return out

    # ---------------------------------------------------------------- API
    def set(self, cmds: Sequence[Tuple[str, str, float]]) -> None:
        self._send_parts(f"S|{g}|{k}|{float(v):.6g}" for g, k, v in cmds)

    def get(self, keys: Sequence[Key], timeout: float = 0.5, op: str = "G") -> Dict[Key, Optional[float]]:
        ids = self._ids(len(keys))
        res = self._request({i: f"{op}|{i}|{g}|{k}" for i, (g, k) in zip(ids, keys)}, timeout)
        return {key: (None if res[i] is None else _num(res[i])) for i, key in zip(ids, keys)}

    def get1(self, group: str, key: str, timeout: float = 0.5) -> Optional[float]:
        return self.get([(group, key)], timeout)[(group, key)]

    def exists(self, keys: Sequence[Key], timeout: float = 1.0) -> Dict[Key, Optional[bool]]:
        r = self.get(keys, timeout, op="E")
        return {k: (None if v is None else bool(v)) for k, v in r.items()}

    def watch(self, keys: Sequence[Key]) -> None:
        new = [k for k in keys if k not in self._watches]
        self._watches.extend(new)
        self._send_watches(new)

    def rewatch_all(self) -> None:
        """Re-send every watch (after Mixxx restarted or replies were lost); returns once all are acknowledged."""
        self._send_watches(list(self._watches))

    def ping(self, timeout: float = 1.0) -> bool:
        i = self._ids(1)[0]
        return self._request({i: f"P|{i}"}, timeout)[i] == "pong"

    def close(self) -> None:
        self._stop = True
        try:
            os.close(self.fd)
        except OSError:
            pass
