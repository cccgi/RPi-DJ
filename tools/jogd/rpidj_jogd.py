#!/usr/bin/env python3
"""rpi-dj-jogd — scrolling waveforms on the DDJ-FLX10 jog screens.

A small separate process (never inside Mixxx, never in the audio path):
  * talks ONLY to the FLX-10's HID screen interface (USB interface 5) through /dev/hidrawN — no driver detach,
    no claim, audio (interfaces 0-2) and MIDI (4) are untouched;
  * reads deck state from rpi-dj-core (/run/rpi-dj/ui.sock, read-only use);
  * reads the waveform from Mixxx's own analysis (mixxxdb.sqlite read-only + analysis/<id>).
The FLX-10 firmware does the drawing/scrolling; we upload compact PWV5 data once per track and then send the
playhead (xx 27) at 200 Hz plus an 8 Hz xx 36 keep-alive at the playhead.

Requires the Mixxx script in jogScreenMode 'waveform' (Serato SysEx handshake: 03 01 + 50 31 keep-alive).

Protocol facts (byte layouts, sequence) from Veezuhz's public FLX10 reverse-engineering notes
(github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping, 2026-05); this is our own implementation.
"""
from __future__ import annotations

import json
import os
import queue
import socket
import sqlite3
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

VID, PID, SCREEN_IFACE = 0x2B73, 0x0041, 5
CORE_SOCK = "/run/rpi-dj/ui.sock"
PROFILE = Path(os.environ.get("RPIDJ_MIXXX_PROFILE", "/var/lib/rpi-dj/profiles/2gb/mixxx"))
ART = Path(os.environ.get("RPIDJ_JOG_ART", "/usr/local/share/rpi-dj/jog_art.jpg"))

DECK_BYTE = {1: 0x10, 2: 0x20, 3: 0x30, 4: 0x40}
STATE31 = {0x10: 0x02, 0x20: 0x01, 0x30: 0x04, 0x40: 0x03}
PWV5_FPS = 150                    # Pioneer PWV5 columns per second of audio
STATE_HZ = 200                    # xx 27 playhead rate (playing decks)
IDLE_HZ = 10                      # xx 27 rate for a paused deck. 2026-12-09: the FLX-10 entered its 20-min Off mode
                                  # under 600 reports/s of idle traffic and then would not wake on QUANTIZE (suspect).
TRICKLE_S = 0.125                 # xx 36 keep-alive at the playhead (Serato ~8 Hz)
ENTRIES_PER_XX36 = 19
JOG_MODES = ("wave", "art")       # core state jog.mode per deck (SHIFT + PAGE </>): logo / cover art centre

# xx 39 = "HOT CUE" display setup, 3 constant reports (captured from Serato)
XX39 = [bytes.fromhex(h) for h in (
    "10390100030000484f54204355450000000000000000000000000000000000000000000000003f000000000000000000000000000000000000000000000000000000000000023f000000000000000000000000000000000000000000000000000000000000023f00000000000000000000000000000000000000000000000000",
    "1039020003000000000000023f000000000000000000000000000000000000000000000000000000000000023f000000000000000000000000000000000000000000000000000000000000023f000000000000000000000000000000000000000000000000000000000000023f00000000000000000000000000000000000000",
    "1039030003000000000000000000000000023f00000000000000000000000000000000000000000000000000000000000002000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000")]


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ----------------------------------------------------------------------------- HID (interface 5 only)
class Hid:
    """Writes 128-byte output reports to the FLX-10 screen interface. hidraw write = report-ID byte 0 + 128 bytes;
    usbhid sends it synchronously on the interrupt OUT endpoint, which also paces us."""

    def __init__(self) -> None:
        self.fd: Optional[int] = None
        self.path = ""
        self.lock = threading.Lock()
        self.writes = 0
        self.errors = 0
        self.max_ms = 0.0

    @staticmethod
    def find() -> Optional[str]:
        base = Path("/sys/class/hidraw")
        for d in sorted(base.glob("hidraw*")) if base.is_dir() else []:
            try:
                ue = (d / "device" / "uevent").read_text()
                iface_dir = (d / "device").resolve().parent        # .../1-2:1.5
            except OSError:
                continue
            if f"{VID:08X}:{PID:08X}" in ue.upper() and iface_dir.name.endswith(f":1.{SCREEN_IFACE}"):
                return f"/dev/{d.name}"
        return None

    def open(self) -> bool:
        p = self.find()
        if not p:
            return False
        try:
            self.fd = os.open(p, os.O_WRONLY)
        except OSError as e:
            log("open", p, "failed:", e)
            return False
        self.path = p
        log("screen interface open:", p)
        return True

    def close(self) -> None:
        with self.lock:
            if self.fd is not None:
                try:
                    os.close(self.fd)
                except OSError:
                    pass
            self.fd = None

    def send(self, pkt: bytes) -> bool:
        with self.lock:
            if self.fd is None:
                return False
            t0 = time.monotonic()
            try:
                os.write(self.fd, b"\x00" + pkt)
            except OSError:
                self.errors += 1
                try:
                    os.close(self.fd)
                except OSError:
                    pass
                self.fd = None
                return False
            self.max_ms = max(self.max_ms, (time.monotonic() - t0) * 1000.0)
            self.writes += 1
            return True


def zeros() -> bytearray:
    return bytearray(128)


def mss(sec: float) -> Tuple[int, int, int]:
    total = max(0, int(sec * 1000))
    return total // 60000, (total % 60000) // 1000, total % 1000


# ----------------------------------------------------------------------------- waveform (Mixxx analysis -> PWV5)
def _varint(b: bytes, i: int) -> Tuple[int, int]:
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if not c & 0x80:
            return r, i
        s += 7


def _skip(b: bytes, i: int, wire: int) -> int:
    if wire == 0:
        return _varint(b, i)[1]
    if wire == 1:
        return i + 8
    if wire == 2:
        n, i = _varint(b, i)
        return i + n
    if wire == 5:
        return i + 4
    raise ValueError("bad wire type")


def parse_mixxx_waveform(raw: bytes) -> Tuple[float, List[int]]:
    """Mixxx analysis file: 4-byte BE length + zlib(protobuf): field 1 double visual sample rate, field 3 = signal
    message whose field 1 (varint, repeated) holds 4 values per visual frame: all, low, mid, high."""
    data = zlib.decompress(raw[4:])
    sr, sig, i = 441.0, b"", 0
    while i < len(data):
        tag, i = _varint(data, i)
        f, w = tag >> 3, tag & 7
        if f == 1 and w == 1:
            sr = struct.unpack("<d", data[i:i + 8])[0]
            i += 8
        elif f == 3 and w == 2:
            n, i = _varint(data, i)
            sig, i = data[i:i + n], i + n
        else:
            i = _skip(data, i, w)
    vals, i = [], 0
    while i < len(sig):
        tag, i = _varint(sig, i)
        if tag == 0x08:
            v, i = _varint(sig, i)
            vals.append(v)
        elif tag == 0x0A:                                # packed repeated
            n, i = _varint(sig, i)
            end = i + n
            while i < end:
                v, i = _varint(sig, i)
                vals.append(v)
        else:
            i = _skip(sig, i, tag & 7)
    return sr, vals


def to_pwv5(visual_sr: float, vals: List[int], fps: float = PWV5_FPS) -> bytes:
    """Downsample to `fps` columns/s (max per column; 150 = Pioneer standard, more = zoomed in). PWV5 LE16: 5-bit height, 3-bit R(low) G(mid) B(high).
    Mixxx's stored visual rate is 2x the frame rate of the 4-value frames."""
    frames = len(vals) // 4
    if frames == 0:
        return b""
    step = (visual_sr / 2.0) / fps
    n_out = int(frames / step)
    out = bytearray(2 * n_out)
    for o in range(n_out):
        a, z = int(o * step), min(frames, max(int(o * step) + 1, int((o + 1) * step)))
        mx = [0, 0, 0, 0]
        for f in range(a, z):
            b = f * 4
            for k in range(4):
                if vals[b + k] > mx[k]:
                    mx[k] = vals[b + k]
        v = (min(7, mx[1] * 7 // 255) << 13) | (min(7, mx[2] * 7 // 255) << 10) | \
            (min(7, mx[3] * 7 // 255) << 7) | (min(31, mx[0] * 31 // 255) << 2)
        out[2 * o], out[2 * o + 1] = v & 0xFF, v >> 8
    return bytes(out)


def waveform_for_path(path: str) -> Tuple[Optional[Tuple[float, List[int]]], str]:
    """Mixxx's stored waveform for this file: (visual sample rate, 4 values per frame) or (None, why)."""
    db = PROFILE / "mixxxdb.sqlite"
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        row = c.execute("SELECT l.id FROM library l JOIN track_locations t ON l.location = t.id "
                        "WHERE t.location = ?", (path,)).fetchone()
        a = None
        if row:
            a = c.execute("SELECT id FROM track_analysis WHERE track_id = ? AND type = 1 ORDER BY id DESC LIMIT 1",
                          (row[0],)).fetchone()
        c.close()
    except sqlite3.Error as e:
        return None, f"db: {e}"
    if not row:
        return None, "not in Mixxx library"
    if not a:
        return None, "no Mixxx waveform analysis yet"
    try:
        sr, vals = parse_mixxx_waveform((PROFILE / "analysis" / str(a[0])).read_bytes())
    except (OSError, ValueError, zlib.error, IndexError, struct.error) as e:
        return None, f"analysis: {e}"
    return (sr, vals), ""


def _pb_fields(b: bytes):
    """Minimal protobuf walk -> (field, wire, value): value = int (varint) | bytes (len / fixed64 / fixed32)."""
    i = 0
    while i < len(b):
        tag, i = _varint(b, i)
        f, w = tag >> 3, tag & 7
        if w == 0:
            v, i = _varint(b, i)
        elif w == 1:
            v, i = b[i:i + 8], i + 8
        elif w == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif w == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError("bad wire type")
        yield f, w, v


def _frame(beat: bytes) -> Tuple[Optional[int], bool]:
    """Mixxx Beat message: field 1 int32 frame_position, field 2 bool enabled (default true)."""
    pos, on = None, True
    for f, w, v in _pb_fields(beat):
        if f == 1 and w == 0:
            pos = v - (1 << 64) if v >= 1 << 63 else v
        elif f == 2 and w == 0:
            on = bool(v)
    return pos, on


def beats_for_path(path: str, dur: float) -> List[float]:
    """Mixxx's own beat grid for this file (what Mixxx plays and syncs with) as beat times in seconds.
    library.beats = protobuf: 'BeatGrid-2.*' {1: Bpm{1: double}, 2: Beat first_beat} or 'BeatMap-1.*' {1: Beat...}."""
    db = PROFILE / "mixxxdb.sqlite"
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        row = c.execute("SELECT l.beats_version, l.beats, l.samplerate FROM library l JOIN track_locations t "
                        "ON l.location = t.id WHERE t.location = ?", (path,)).fetchone()
        c.close()
    except sqlite3.Error:
        return []
    if not row or not row[1] or not row[2]:
        return []
    ver, blob, sr = str(row[0] or ""), bytes(row[1]), float(row[2])
    try:
        if ver.startswith("BeatGrid"):
            bpm, first = 0.0, 0
            for f, w, v in _pb_fields(blob):
                if f == 1 and w == 2:
                    for f2, w2, v2 in _pb_fields(v):
                        if f2 == 1 and w2 == 1:
                            bpm = struct.unpack("<d", v2)[0]
                elif f == 2 and w == 2:
                    first = _frame(v)[0] or 0
            if not 30 <= bpm <= 300:
                return []
            step, t = 60.0 / bpm, first / sr
            t -= int(t / step) * step                           # extend the grid back to the track start
            return [t + k * step for k in range(int((dur - t) / step) + 1)]
        if ver.startswith("BeatMap"):
            out = []
            for f, w, v in _pb_fields(blob):
                if f == 1 and w == 2:
                    pos, on = _frame(v)
                    if pos is not None and on:
                        out.append(pos / sr)
            return sorted(out)
    except (ValueError, IndexError, struct.error):
        return []
    return []


MAX_ENTRIES = 65000          # xx 35 carries the column count as LE16


def zoom_fps(zoom: float, dur: float) -> float:
    """Columns per second for a zoom factor; zoom-in is capped so the column count fits in 16 bits."""
    fps = PWV5_FPS * max(0.25, zoom)
    return min(fps, MAX_ENTRIES / dur) if dur > 0 else fps


def cover_jpeg(path: str) -> bytes:
    """The track's embedded cover as a small 240x240 JPEG for the jog screen centre (b"" if none)."""
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-frames:v", "1",
                            "-vf", "scale=240:240:force_original_aspect_ratio=increase,crop=240:240",
                            "-q:v", "9", "-f", "image2", "-c:v", "mjpeg", "pipe:1"],
                           capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return b""
    jpg = r.stdout if r.returncode == 0 else b""
    return jpg if 0 < len(jpg) <= 119 + 254 * 122 else b""     # xx 33 segment count is one byte


# ----------------------------------------------------------------------------- deck model + packets
def camelot_byte(key: str) -> int:
    """FLX-10 key byte: A side even bytes from 0x82 = 8A, B side odd from 0x81 = 8B; each +2 = +7 on the wheel."""
    k = (key or "").strip().upper()
    if len(k) < 2 or k[-1] not in "AB" or not k[:-1].isdigit():
        return 0x80
    n = int(k[:-1])
    if not 1 <= n <= 12:
        return 0x80
    for step in range(12):
        if (8 + 7 * step - 1) % 12 + 1 == n:
            return (0x82 if k[-1] == "A" else 0x81) + 2 * step
    return 0x80


class Deck:
    def __init__(self, n: int) -> None:
        self.n, self.db = n, DECK_BYTE[n]
        self.track = ""          # core track id
        self.path = ""
        self.dur = 0.0           # file seconds
        self.file_bpm = 0.0
        self.bpm = 0.0
        self.play = False
        self.idle_sent = 0.0     # last xx 27 sent while paused (IDLE_HZ)
        self.key = ""
        self.pwv5 = b""
        self.raw: Optional[Tuple[float, List[int]]] = None   # Mixxx waveform (rate, values): re-rendered per zoom
        self.zoom = 1.0          # SHIFT + jog zoom (core state jog.zoom) -> columns per second = 150 x zoom
        self.cover = b""         # embedded cover JPEG of the loaded track (VIEW mode "art")
        self.mode = "wave"       # SHIFT + PAGE </> (core state jog.mode[deck]): "wave" = logo centre, "art" = cover
        self.beats: List[float] = []    # Mixxx beat grid (s) for xx 2f 'beats'
        self.downbeat: Optional[float] = None   # analysis bar start (core track.downbeat_sec)
        self.shown = (1.0, "", "")   # (zoom, mode, grid) of the last upload
        self.redo_at = 0.0       # re-upload due (zoom/mode changed; debounced so a jog spin = one upload)
        self.ready = False       # waveform uploaded for the current track
        self.uploading = False
        self.last_entry = -1
        # playhead: core reports file-seconds at ~10 Hz; we run a monotonic WALL clock (ms) that slews towards the
        # reports (PLL) and only steps on a real seek. Backward steps make the firmware's Digital Marker / needle
        # twitch (v1 snapped back whenever it ran 60 ms ahead: the "glitching spinning hands").
        self.clock_ms = 0.0
        self.clock_t = time.monotonic()
        self.speed = 1.0
        self.out_ms = 0.0        # last value handed out (monotonic guard)
        self.snaps = 0           # audit: seeks/snaps since the last stats line
        self.back_steps = 0      # audit: backward steps handed out (must stay 0 while playing)
        self.max_step_ms = 0.0   # audit: largest forward step between two xx 27 packets
        self.mu = threading.Lock()   # report() runs on the core thread, wall_ms() on the 200 Hz thread

    def ratio(self) -> float:
        return self.bpm / self.file_bpm if self.file_bpm > 0 and self.bpm > 0 else 1.0

    SNAP_MS = 350.0      # error beyond this = a real seek / cue jump: step once
    MAX_SLEW = 0.08      # clock runs at most 8 % fast/slow while converging (invisible on the marker)
    SLEW_GAIN = 1.0 / 800.0   # 80 ms error -> 10 % ... clamped to MAX_SLEW; converges in well under a second

    def _advance(self, now: float) -> float:
        """Move the clock to `now` at the current speed (frozen while paused) and return it."""
        if self.play:
            self.clock_ms += (now - self.clock_t) * 1000.0 * self.speed
        self.clock_t = now
        return self.clock_ms

    def _snap(self, ms: float) -> None:
        self.clock_ms, self.out_ms, self.speed = ms, ms, 1.0
        self.snaps += 1

    def report(self, pos_sec: float, play: bool) -> None:
        with self.mu:
            self._report(pos_sec, play)

    def _report(self, pos_sec: float, play: bool) -> None:
        now = time.monotonic()
        new_ms = pos_sec / self.ratio() * 1000.0
        est = self._advance(now)
        err = new_ms - est
        if not play:
            # paused: hold still; follow a cue/needle move while paused exactly
            self.play, self.speed = False, 1.0
            if abs(err) > 1.0:
                self._snap(new_ms)
            return
        if not self.play or abs(err) > self.SNAP_MS:
            self.play = True
            self._snap(new_ms)                      # play pressed / seek: one clean step
            return
        # PLL: nudge speed so the clock converges on the reported position, never stepping
        self.speed = 1.0 + max(-self.MAX_SLEW, min(self.MAX_SLEW, err * self.SLEW_GAIN))

    def wall_ms(self) -> float:
        with self.mu:
            return self._wall_ms()

    def _wall_ms(self) -> float:
        v = self._advance(time.monotonic())
        if v < self.out_ms:
            if self.play:
                self.back_steps += 1                # should never happen; counted for the audit
            v = self.out_ms if self.play else v
        else:
            self.max_step_ms = max(self.max_step_ms, v - self.out_ms)
        self.out_ms = v
        return v

    def xx27(self, variant: str = "A") -> bytes:
        """Per-deck state at 200 Hz. `variant` = SYSTEM-tab A/B test for the glitching Digital Marker ("hands"):
        A = Serato-matched (Veezuhz final decode)   B = b22 platter counter held 0 (as Serato does on decks 3/4)
        C = B + b21 held 0x80 = hands FROZEN (default since 2026-12-08: the user asked to disable the glitching hands)
        D = A in Serato's 'smoothplay' mode set (b3 80, b19 00, e0 01 00)
        E = A with b22 as the carry of b21 (b22:b21 = one 16-bit counter ticks*2). A's b22 steps every 123.2 ticks
            while b21 wraps every 128, so the two drift and the hand jumps back every ~8 steps: likely the glitch."""
        p = zeros()
        p[0], p[1], p[2], p[3], p[4] = self.db, 0x27, 0xB4, 0x88, 0x01
        rr = self.ratio()
        ms_total = max(0.0, self.wall_ms())
        sec_int = int(ms_total // 1000)
        sub = (ms_total - sec_int * 1000) / 1000.0
        sub_ms = min(999, int(sub * 1000))
        p[5], p[6] = (sec_int // 60) & 0xFF, sec_int % 60
        p[7], p[8] = sub_ms & 0xFF, (sub_ms >> 8) & 0x03      # milliseconds 0..999 (1000+ = firmware overflow)
        m, s, ms = mss(self.dur / rr) if self.dur > 0 else (6, 27, 506)
        ms = (ms // 100) * 100
        p[9], p[10], p[11], p[12] = m & 0xFF, s, ms & 0xFF, ms >> 8
        if self.bpm > 0:
            p[13] = int(self.bpm) & 0xFF
            p[14] = (round((self.bpm - int(self.bpm)) * 16) & 0x0F) << 4
        enc = round((rr - 1.0) * 10000)
        enc = max(-0x8000, min(0x7FFF, enc)) & 0xFFFF
        p[15], p[16], p[17] = 0x01, enc & 0xFF, enc >> 8
        p[19], p[20], p[25] = 0x07, 0x0E, 0x80
        ticks = sec_int * 1024 + min(1023, int(sub * 1024))
        p[21] = 0x80 if variant == "C" else (ticks * 2) & 0xFF
        if self.n <= 2 and variant in ("A", "D"):
            p[22] = int(ticks / 123.2) % 15
        elif self.n <= 2 and variant == "E":
            p[22] = ((ticks * 2) >> 8) % 15
        else:
            p[22] = 0
        p[29] = camelot_byte(self.key)
        p[30], p[31] = 0x0D, STATE31[self.db]
        p[32], p[33], p[34] = 0xAD, 0x05, 0x00
        if variant == "D":
            p[3], p[19] = 0x80, 0x00
            p[32], p[33], p[34] = 0xE0, 0x01, 0x00
        return bytes(p)

    def entry(self) -> int:
        n = len(self.pwv5) // 2
        if n == 0 or self.dur <= 0:
            return 0
        file_sec = self.out_ms / 1000.0 * self.ratio()     # last value sent in xx 27 (no clock side effects)
        return max(0, min(n - ENTRIES_PER_XX36, int(file_sec / self.dur * n)))


def xx36(db: int, entry: int, pwv5: bytes) -> bytes:
    p = zeros()
    p[0], p[1], p[6] = db, 0x36, 0x13
    p[10:14] = struct.pack("<I", entry)
    chunk = pwv5[entry * 2: entry * 2 + ENTRIES_PER_XX36 * 2]
    p[14:14 + len(chunk)] = chunk
    return bytes(p)


def xx30(db: int, dur: float) -> bytes:
    p = zeros()
    p[0], p[1], p[2], p[4] = db, 0x30, 0x01, 0x01
    if dur > 0:
        m, s, ms = mss(dur)
        p[6], p[7], p[8], p[9] = m & 0xFF, s, ms & 0xFF, ms >> 8
    return bytes(p)


def xx35(db: int, n_entries: int) -> bytes:
    p = zeros()
    p[0], p[1], p[2], p[3] = db, 0x35, n_entries & 0xFF, (n_entries >> 8) & 0xFF
    return bytes(p)


def xx33(db: int, jpeg: bytes) -> List[bytes]:
    first, rest = 119, 122
    segs = 1 if len(jpeg) <= first else 1 + (len(jpeg) - first + rest - 1) // rest
    out, i = [], 0
    for s in range(1, segs + 1):
        p = zeros()
        p[0], p[1], p[2], p[4] = db, 0x33, s, segs & 0xFF
        if s == 1:
            p[6], p[7] = len(jpeg) & 0xFF, (len(jpeg) >> 8) & 0xFF
            take = jpeg[i:i + first]
            p[9:9 + len(take)] = take
        else:
            take = jpeg[i:i + rest]
            p[6:6 + len(take)] = take
        i += len(take)
        out.append(bytes(p))
    return out


GRID_MODES = ("beats", "dense", "none")    # SYSTEM tab A/B (core state jog.grid)


def xx2f(db: int, dur: float, mode: str = "dense", beats: Optional[List[float]] = None,
         downbeat: Optional[float] = None) -> List[bytes]:
    """xx 2f records [type, LE24 position at 22050 Hz]; type cycles 03 04 00 02 (03 = bar start per the Veezuhz
    decode). mode 'dense' = Serato's 16 ms pattern (our 2026-12-08 default: no bars seen on the jog), 'beats' = one
    record per real beat (Mixxx's grid, bar phase from the analysis downbeat), 'none' = header-only placeholder."""
    if mode == "none" or (mode == "beats" and not beats):
        p = zeros()
        p[0], p[1], p[2], p[4] = db, 0x2F, 0x01, 0x01
        return [bytes(p)]
    recs = [(0x80, 0x02, 0x01, 0x00)]
    if mode == "beats" and beats:
        phase = 0
        if downbeat is not None and len(beats) > 1:
            k = min(range(len(beats)), key=lambda i: abs(beats[i] - downbeat))
            phase = k % 4
        for i, t in enumerate(beats):
            smp = int(round(max(0.0, t) * 22050)) & 0xFFFFFF
            recs.append(((0x03, 0x04, 0x00, 0x02)[(i - phase) % 4], smp & 0xFF, (smp >> 8) & 0xFF, smp >> 16))
    else:
        for i in range(int(dur * 1000.0 / 16.0)):
            smp = int(round(i * 16.0 * 22050 / 1000.0)) & 0xFFFFFF
            recs.append(((0x03, 0x04, 0x00, 0x02)[i & 3], smp & 0xFF, (smp >> 8) & 0xFF, smp >> 16))
    out = []
    for s in range(0, len(recs), 30):
        p = zeros()
        p[0], p[1], p[2], p[4] = db, 0x2F, (s // 30 + 1) & 0xFF, 0x15
        for j, r in enumerate(recs[s:s + 30]):
            p[6 + 4 * j: 10 + 4 * j] = bytes(r)
        out.append(bytes(p))
    return out


# ----------------------------------------------------------------------------- daemon
class JogD:
    def __init__(self) -> None:
        self.hid = Hid()
        self.decks = {n: Deck(n) for n in (1, 2, 3, 4)}
        self.jobs: "queue.Queue[int]" = queue.Queue()
        self.art = ART.read_bytes() if ART.exists() else b""
        self.variant = "C"       # xx 27 marker A/B test (core state jog.variant, SYSTEM tab)
        self.grid = "beats"      # xx 2f grid mode (core state jog.grid, SYSTEM tab)
        self.core_ok = False
        self.stop = threading.Event()
        self._req_id = 0
        self._pending: Dict[str, int] = {}

    # --- core state (read-only use of the UI socket)
    def core_loop(self) -> None:
        while not self.stop.is_set():
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(CORE_SOCK)
                self.core_ok = True
                buf = b""
                while not self.stop.is_set():
                    chunk = s.recv(1 << 20)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        self.on_core(json.loads(line), s.sendall)
            except (OSError, ValueError):
                pass
            self.core_ok = False
            time.sleep(1.0)

    def on_core(self, m: dict, send) -> None:
        if m.get("ev") == "state":
            st = m.get("state") or {}
            jog = st.get("jog") or {}
            modes = jog.get("mode")                       # per deck {"1": "wave", ...} (older core: one string)
            if jog.get("variant") in ("A", "B", "C", "D", "E"):
                self.variant = jog["variant"]
            if jog.get("grid") in GRID_MODES:
                self.grid = jog["grid"]
            for k, d in st.get("decks", {}).items():
                if int(k) in self.decks:
                    dk = self.decks[int(k)]
                    m = modes.get(k) if isinstance(modes, dict) else modes
                    if m in JOG_MODES:
                        dk.mode = m
                    dk.zoom = float((jog.get("zoom") or {}).get(k, dk.zoom) or 1.0)
                    self.on_deck(dk, d, send)
                    if dk.ready and (dk.zoom, dk.mode, self.grid) != dk.shown and not dk.redo_at:
                        dk.redo_at = time.monotonic() + 0.6
        elif m.get("id") in self._pending:
            n = self._pending.pop(m["id"])
            dk = self.decks[n]
            r = m.get("result") or {}
            if m.get("ok") and str(r.get("id")) == dk.track and r.get("path"):
                dk.path = r["path"]
                db_ = r.get("downbeat_sec")
                dk.downbeat = float(db_) if isinstance(db_, (int, float)) else None
                self.jobs.put(n)

    def on_deck(self, dk: Deck, d: dict, send) -> None:
        loaded = bool(d.get("loaded"))
        tid = str(d.get("track_id") or "") if loaded else ""
        dk.dur, dk.file_bpm = float(d.get("duration") or 0), float(d.get("file_bpm") or 0)
        dk.bpm = float(d.get("bpm") or 0)
        dk.key = d.get("key") or ""
        dk.report(float(d.get("pos") or 0), bool(d.get("play")))
        if tid != dk.track:
            dk.track, dk.path, dk.pwv5, dk.ready, dk.last_entry = tid, "", b"", False, -1
            dk.raw, dk.cover, dk.redo_at, dk.beats, dk.downbeat = None, b"", 0.0, [], None
            if tid:
                self._req_id += 1
                rid = f"j{self._req_id}"
                self._pending[rid] = dk.n
                send((json.dumps({"id": rid, "op": "track", "track": tid}) + "\n").encode())

    # --- uploads (track load / device (re)open)
    def upload(self, dk: Deck) -> None:
        if not dk.track or not dk.path or self.hid.fd is None:
            return
        raw, why, track = dk.raw, "", dk.track
        for _ in range(60):                               # Mixxx analyses on load: wait up to ~60 s
            if raw or self.stop.is_set() or dk.track != track:
                break
            raw, why = waveform_for_path(dk.path)
            if not raw:
                time.sleep(1.0)
        if not raw or dk.track != track:
            log(f"deck {dk.n}: no waveform ({why or 'track changed'})")
            return
        zoom, mode, gridm = dk.zoom, dk.mode, self.grid
        if gridm == "beats" and not dk.beats:
            dk.beats = beats_for_path(dk.path, dk.dur)
        if mode == "art" and not dk.cover:
            dk.cover = cover_jpeg(dk.path) or self.art
        pw = to_pwv5(raw[0], raw[1], zoom_fps(zoom, dk.dur))
        dk.raw, dk.pwv5, dk.uploading, t0 = raw, pw, True, time.monotonic()
        n = len(pw) // 2
        centre = dk.cover if mode == "art" and dk.cover else self.art
        pkts = [xx30(dk.db, dk.dur)] + [bytes([dk.db]) + x[1:] for x in XX39]
        pkts += xx33(dk.db, centre) if centre else []
        pkts += [xx35(dk.db, n)] * 3
        pkts += [xx36(dk.db, e, pw) for e in range(0, n, ENTRIES_PER_XX36)]
        try:
            for p in pkts:
                if not self.hid.send(p):
                    return
            self.hid.send(xx36(dk.db, dk.entry(), pw))      # park at the real playhead (bulk fill left it at the end)
            dk.last_entry = -1
        finally:
            dk.uploading = False
        grid = xx2f(dk.db, dk.dur, gridm, dk.beats, dk.downbeat)
        for p in grid:
            if not self.hid.send(p):
                return
        dk.ready, dk.shown = True, (zoom, mode, gridm)
        log(f"deck {dk.n}: waveform {n} cols (zoom {zoom:g}x, {mode}, grid {gridm}: {len(dk.beats)} beats) uploaded in {time.monotonic() - t0:.1f}s "
            f"({len(pkts) + len(grid)} reports)")

    def upload_loop(self) -> None:
        while not self.stop.is_set():
            try:
                n = self.jobs.get(timeout=0.5)
            except queue.Empty:
                now = time.monotonic()
                for dk in self.decks.values():          # debounced zoom / VIEW re-render
                    if dk.redo_at and now >= dk.redo_at:
                        dk.redo_at = 0.0
                        self.upload(dk)
                continue
            self.upload(self.decks[n])

    # --- 200 Hz playhead + 8 Hz keep-alive
    def state_loop(self) -> None:
        period, nxt, last_trickle = 1.0 / STATE_HZ, time.monotonic(), 0.0
        while not self.stop.is_set():
            if self.hid.fd is None:
                time.sleep(0.2)
                nxt = time.monotonic()
                continue
            now = time.monotonic()
            trickle = now - last_trickle >= TRICKLE_S
            if trickle:
                last_trickle = now
            for dk in list(self.decks.values()):
                if not dk.track or dk.dur <= 0:
                    continue
                if not dk.play and now - dk.idle_sent < 1.0 / IDLE_HZ:
                    continue                                     # paused: 10 Hz is plenty, keep the bus quiet
                dk.idle_sent = now
                self.hid.send(dk.xx27(self.variant))
                if trickle and dk.ready and not dk.uploading:
                    e = dk.entry()
                    if e != dk.last_entry:
                        dk.last_entry = e
                        self.hid.send(xx36(dk.db, e, dk.pwv5))
            nxt += period
            d = nxt - time.monotonic()
            if d > 0:
                time.sleep(d)
            else:
                nxt = time.monotonic()

    # --- device presence + stats
    def device_loop(self) -> None:
        last_stats = time.monotonic()
        while not self.stop.is_set():
            if self.hid.fd is None:
                for dk in self.decks.values():
                    dk.ready = False
                if self.hid.open():
                    for db in DECK_BYTE.values():                 # baseline per-deck init
                        self.hid.send(xx30(db, 0.0))
                        for x in XX39:
                            self.hid.send(bytes([db]) + x[1:])
                    for dk in self.decks.values():
                        if dk.track and dk.path:
                            self.jobs.put(dk.n)
            if time.monotonic() - last_stats >= 60:
                h = self.hid
                log(f"stats: dev={'up' if h.fd is not None else 'down'} core={'up' if self.core_ok else 'down'} "
                    f"writes={h.writes} ({h.writes / 60:.0f}/s) errors={h.errors} max_write={h.max_ms:.1f}ms "
                    f"ready={[dk.n for dk in self.decks.values() if dk.ready]} "
                    f"clock={[(dk.n, dk.snaps, dk.back_steps, round(dk.max_step_ms, 1)) for dk in self.decks.values() if dk.track]}")
                for dk in self.decks.values():                      # clock audit: (deck, seeks, BACKWARD steps, max step ms)
                    dk.snaps = dk.back_steps = 0
                    dk.max_step_ms = 0.0
                h.writes = h.errors = 0
                h.max_ms = 0.0
                last_stats = time.monotonic()
            time.sleep(1.0)

    def run(self) -> None:
        log("rpi-dj-jogd starting (FLX-10 screen interface only)")
        for fn in (self.core_loop, self.upload_loop, self.state_loop):
            threading.Thread(target=fn, daemon=True).start()
        try:
            self.device_loop()
        except KeyboardInterrupt:
            pass
        self.stop.set()
        self.hid.close()


if __name__ == "__main__":
    JogD().run()
