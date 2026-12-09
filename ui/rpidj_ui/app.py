"""rpi-dj-ui: the 7-inch touch window (800x480, DSI-2) and the HDMI browser window, one PyQt6 process.

Pure view (plan 3.4): every value shown comes from rpi-dj-core's state push over /run/rpi-dj/ui.sock and every tap
is a request to core. If core goes away the screens say so; audio is unaffected (Mixxx keeps playing).
Design = ui/touch-mockup/project/Main.dc.html (colours, sizes, five tabs). Qt Widgets + QPainter rather than
Qt Quick: the Pi renders through llvmpipe (software GL), where Widgets cost far less CPU.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets
from PyQt6.QtCore import Qt

SOCK = os.environ.get("RPI_DJ_UI_SOCK", "/run/rpi-dj/ui.sock")

BG, PANEL, CARD_BORDER = "#0A0C0F", "#12161B", "#222831"
BTN, BTN_BORDER, TEXT, MUTED, DIM = "#161B22", "#2A313B", "#E8EDF2", "#8C99A6", "#3B4552"
BLUE, ORANGE, RED, YELLOW, GREEN = "#4DA3FF", "#FF9F43", "#FF5A5F", "#F5B942", "#3DDC84"
SECTION_COL = {"intro": "#28E214", "buildup": "#FFB400", "pre_chorus": "#FFB400", "drop": "#E61428",
               "verse": "#00B4FF", "breakdown": "#3878FF", "break": "#3878FF", "bridge": "#3878FF",
               "outro": "#A03CFF", "groove": "#10B981", "instrumental": "#10B981", "trim": "#2A313B"}
SECTION_NAME = {"pre_chorus": "BUILD", "buildup": "BUILD", "breakdown": "BREAK", "instrumental": "INSTR"}
SANS, MONO = "DejaVu Sans", "DejaVu Sans Mono"


HDMI_OUT = os.environ.get("RPI_DJ_HDMI_OUTPUT", "HDMI-A-1")
ROT_FILE = os.path.expanduser("~/.local/state/rpi-dj/hdmi-rotation")
ROTATIONS = (("LANDSCAPE", "normal"), ("PORTRAIT 90°", "90"), ("PORTRAIT 270°", "270"))


def saved_rotation() -> str:
    try:
        with open(ROT_FILE) as f:
            t = f.read().strip()
        return t if t in dict((v, k) for k, v in ROTATIONS) else "normal"
    except OSError:
        return "normal"


def apply_rotation(t: str, save: bool = True) -> bool:
    """Rotate the 14-inch HDMI output (sway transform). The browser window follows the new size by itself."""
    try:
        r = subprocess.run(["swaymsg", "output", HDMI_OUT, "transform", t], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if save:
        try:
            os.makedirs(os.path.dirname(ROT_FILE), exist_ok=True)
            with open(ROT_FILE, "w") as f:
                f.write(t + "\n")
        except OSError:
            pass
    return r.returncode == 0


def acc(n: int) -> str:
    return BLUE if n % 2 == 1 else ORANGE


def energy_col(e: int) -> str:
    return RED if e >= 8 else ORANGE if e >= 6 else YELLOW if e >= 4 else BLUE


def fmt_t(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


# ===================================================================== core client
class Core(QtCore.QObject):
    state = QtCore.pyqtSignal(dict)
    connected = QtCore.pyqtSignal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.sock = QtNetwork.QLocalSocket(self)
        self.sock.readyRead.connect(self._read)
        self.sock.connected.connect(lambda: self.connected.emit(True))
        self.sock.disconnected.connect(self._lost)
        self.sock.errorOccurred.connect(lambda *_: self._lost())
        self.buf = b""
        self.seq = 0
        self.cbs: Dict[int, Callable[[Dict[str, Any]], None]] = {}
        self.last: Dict[str, Any] = {}
        self.track_cache: Dict[str, Dict[str, Any]] = {}
        self.wave_cache: Dict[str, List[List[int]]] = {}
        self.retry = QtCore.QTimer(self, interval=1500, timeout=self._connect)
        self._connect()

    def _connect(self) -> None:
        if self.sock.state() == QtNetwork.QLocalSocket.LocalSocketState.UnconnectedState:
            self.buf = b""
            self.sock.connectToServer(SOCK)
        if not self.retry.isActive():
            self.retry.start()

    def _lost(self) -> None:
        self.connected.emit(False)

    def ok(self) -> bool:
        return self.sock.state() == QtNetwork.QLocalSocket.LocalSocketState.ConnectedState

    def _read(self) -> None:
        self.buf += bytes(self.sock.readAll())
        latest = None
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("ev") == "state":
                latest = m["state"]
            elif m.get("id") in self.cbs:
                cb = self.cbs.pop(m["id"])
                try:
                    cb(m)
                except Exception as e:      # a view bug must not kill the socket reader
                    print("ui callback error:", e, file=sys.stderr)
        if latest is not None:
            self.last = latest
            self.state.emit(latest)

    def req(self, op: str, cb: Optional[Callable[[Dict[str, Any]], None]] = None, **kw: Any) -> None:
        if not self.ok():
            return
        self.seq += 1
        if cb:
            self.cbs[self.seq] = cb
        msg = dict(kw)
        msg["id"], msg["op"] = self.seq, op
        self.sock.write((json.dumps(msg) + "\n").encode())
        self.sock.flush()

    def track(self, tid: Optional[str], cb: Callable[[Dict[str, Any]], None]) -> None:
        if not tid:
            return
        if tid in self.track_cache:
            cb(self.track_cache[tid])
            return

        def got(m: Dict[str, Any]) -> None:
            if m.get("ok") and m.get("result"):
                self.track_cache[tid] = m["result"]
                cb(m["result"])
        self.req("track", got, track=tid)

    def wave(self, tid: Optional[str], cb: Callable[[List[List[int]]], None], n: int = 120) -> None:
        if not tid:
            return
        k = f"{tid}:{n}"
        if k in self.wave_cache:
            cb(self.wave_cache[k])
            return

        def got(m: Dict[str, Any]) -> None:
            if m.get("ok"):
                self.wave_cache[k] = m["result"] or []
                cb(self.wave_cache[k])
        self.req("waveform", got, track=tid, n=n)


# ===================================================================== widgets
def style_btn(b: QtWidgets.QPushButton, on: bool = False, color: str = BLUE, size: int = 12,
              mono: bool = False, fg: Optional[str] = None, border: Optional[str] = None) -> None:
    bg = color if on else BTN
    txt = BG if on else (fg or TEXT)
    b.setStyleSheet(
        f"QPushButton{{background:{bg};color:{txt};border:1px solid {border or (color if on else BTN_BORDER)};"
        f"border-radius:8px;font-family:'{MONO if mono else SANS}';font-size:{size}px;font-weight:700;"
        f"padding:0 6px;}} QPushButton:pressed{{background:{DIM};}}"
        f" QPushButton:disabled{{color:{DIM};}}")


def btn(text: str, cb: Optional[Callable[[], None]] = None, h: int = 48, size: int = 12, mono: bool = False,
        stretch_w: bool = True) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    b.setMinimumHeight(h)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if stretch_w:
        b.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
    style_btn(b, size=size, mono=mono)
    if cb:
        b.clicked.connect(cb)
    return b


def label(text: str = "", size: int = 12, color: str = TEXT, bold: bool = False, mono: bool = False,
          spacing: float = 0) -> QtWidgets.QLabel:
    lb = QtWidgets.QLabel(text)
    lb.setStyleSheet(f"color:{color};font-family:'{MONO if mono else SANS}';font-size:{size}px;"
                     f"font-weight:{700 if bold else 400};letter-spacing:{spacing}px;background:transparent;")
    return lb


def caption(text: str) -> QtWidgets.QLabel:
    return label(text, 11, MUTED, True, spacing=1.2)


class Overview(QtWidgets.QWidget):
    """Deck overview: waveform columns (played = deck colour), playhead, memory cue ticks, Song Map band.
    Tap = needle search (core refuses it while the deck plays)."""
    seek = QtCore.pyqtSignal(float)

    def __init__(self, n: int, h: int = 50) -> None:
        super().__init__()
        self.n = n
        self.setMinimumHeight(h + 10)
        self.wave: List[List[int]] = []
        self.sections: List[Dict[str, Any]] = []
        self.dur, self.pos, self.mem = 0.0, 0.0, []
        self.hl: Optional[tuple] = None       # (start, end, colour) highlighted mix section

    def mousePressEvent(self, e: QtGui.QMouseEvent) -> None:
        if self.dur > 0:
            self.seek.emit(max(0.0, min(1.0, e.position().x() / max(1, self.width()))))

    def paintEvent(self, _e) -> None:
        p = QtGui.QPainter(self)
        w, h = self.width(), self.height()
        wh = h - 10
        p.fillRect(0, 0, w, wh, QtGui.QColor(BG))
        if self.dur <= 0:
            p.end()
            return
        cols = self.wave or [[60, 0]] * 48
        nc = len(cols)
        cw = w / nc
        ph = self.pos / self.dur
        a = QtGui.QColor(acc(self.n))
        dim = QtGui.QColor(DIM)
        for i, (amp, _band) in enumerate(cols):
            frac = (i + 0.5) / nc
            bh = max(2, (amp / 255.0) * (wh - 6))
            p.fillRect(QtCore.QRectF(i * cw + 0.5, wh - 3 - bh, max(1.0, cw - 1), bh), a if frac < ph else dim)
        p.setPen(QtGui.QPen(QtGui.QColor(RED), 2))
        for m in self.mem:
            x = m / self.dur * w
            p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, 6))
        p.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 2))
        x = ph * w
        p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, wh))
        for s in self.sections:
            x0, x1 = s["start_sec"] / self.dur * w, s["end_sec"] / self.dur * w
            p.fillRect(QtCore.QRectF(x0, wh + 2, max(1.0, x1 - x0 - 1), 8),
                       QtGui.QColor(SECTION_COL.get(s["kind"], DIM)))
        if self.hl:
            x0, x1 = self.hl[0] / self.dur * w, self.hl[1] / self.dur * w
            p.setPen(QtGui.QPen(QtGui.QColor(self.hl[2]), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QtCore.QRectF(x0, wh + 1, max(2.0, x1 - x0), 9))
        p.end()


class DeckCard(QtWidgets.QFrame):
    def __init__(self, ui: "TouchWindow", side: str) -> None:
        super().__init__()
        self.ui, self.side = ui, side
        self.n = 1 if side == "L" else 2
        self.remain = True
        self.tid: Optional[str] = None
        self.track: Dict[str, Any] = {}
        self.setStyleSheet(f"QFrame{{background:{PANEL};border:1px solid {CARD_BORDER};border-radius:10px;}}"
                           f"QLabel{{border:0;}}")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        top = QtWidgets.QHBoxLayout()
        self.badge = btn("DECK 1 ⇄", self.swap, h=34, stretch_w=False)
        self.onair = label("ON AIR", 11, RED, True)
        self.onair.setStyleSheet(f"color:{RED};border:1px solid {RED};border-radius:4px;padding:1px 5px;"
                                 f"font-size:11px;font-weight:700;")
        self.energy = label("", 12, BG, True, True)
        self.bpm = label("—", 20, TEXT, True, True)
        self.key = label("", 16, TEXT, True, True)
        top.addWidget(self.badge)
        top.addWidget(self.onair)
        top.addStretch(1)
        top.addWidget(self.energy)
        top.addWidget(self.bpm)
        top.addWidget(caption("BPM"))
        top.addWidget(self.key)
        v.addLayout(top)
        self.title = label("", 15, TEXT, True)
        self.artist = label("Load from BROWSE or the FLX-10 Browse knob", 12, MUTED)
        for lb in (self.title, self.artist):
            lb.setMinimumWidth(10)
            lb.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        v.addWidget(self.title)
        v.addWidget(self.artist)
        self.ov = Overview(self.n)
        self.ov.seek.connect(lambda f: self.ui.core.req("deck", self.ui.result, n=self.n, cmd="seek", arg=f))
        v.addWidget(self.ov)
        self.phrase = label("", 11, MUTED, True, True)
        v.addWidget(self.phrase)
        r1 = QtWidgets.QHBoxLayout()
        self.time = btn("00:00", self.toggle_time, h=52, size=22, mono=True)
        self.range = btn("±8%", lambda: self.cmd("range"), h=52, size=15, mono=True)
        self.mt = btn("MT", lambda: self.cmd("keylock"), h=52, size=14)
        r1.addWidget(self.time, 14)
        r1.addWidget(self.range, 10)
        r1.addWidget(self.mt, 10)
        v.addLayout(r1)
        r2 = QtWidgets.QHBoxLayout()
        r2.setSpacing(6)
        self.mem = btn("MEMORY", lambda: self.cmd("memory"), h=52)
        self.dele = btn("DELETE", lambda: self.cmd("memory_delete"), h=52)
        self.jm = btn("−", lambda: self.cmd("jump", -1), h=52, size=18)
        self.jl = btn("JUMP\n4", None, h=52, size=13, mono=True)
        self.jp = btn("+", lambda: self.cmd("jump", 1), h=52, size=18)
        self.lock = btn("LOAD\nLOCK", lambda: self.cmd("lock"), h=52, size=11)
        for wdg, s in ((self.mem, 12), (self.dele, 10), (self.jm, 5), (self.jl, 8), (self.jp, 5), (self.lock, 13)):
            r2.addWidget(wdg, s)
        v.addLayout(r2)

    def cmd(self, c: str, arg: Any = None) -> None:
        self.ui.core.req("deck", self.ui.result, n=self.n, cmd=c, arg=arg)

    def swap(self) -> None:
        self.n = {1: 3, 3: 1, 2: 4, 4: 2}[self.n]
        self.ov.n = self.n
        self.tid = None
        self.ui.refresh()

    def toggle_time(self) -> None:
        self.remain = not self.remain
        self.ui.refresh()

    def update_from(self, d: Dict[str, Any], mix: Optional[Dict[str, Any]]) -> None:
        a = acc(self.n)
        style_btn(self.badge, True, a)
        self.badge.setText(f"DECK {self.n} ⇄")
        self.onair.setVisible(bool(d["on_air"]))
        loaded = d["loaded"]
        e = int(d.get("energy") or 0)
        self.energy.setVisible(loaded and e > 0)
        self.energy.setText(f" E {e} ")
        self.energy.setStyleSheet(f"background:{energy_col(e)};color:{BG};border-radius:4px;font-family:'{MONO}';"
                                  f"font-size:12px;font-weight:700;padding:2px 4px;")
        self.bpm.setText(f"{d['bpm']:.1f}" if loaded and d["bpm"] else "—")
        self.key.setText(d.get("key") or "")
        self.key.setStyleSheet(f"color:{a};font-family:'{MONO}';font-size:16px;font-weight:700;")
        if d.get("loading"):
            self.title.setText("Loading…")
        else:
            self.title.setText(d["title"] if loaded else "Empty deck")
        self.artist.setText(d["artist"] if loaded else "Load from BROWSE or the FLX-10 Browse knob")
        if d["track_id"] != self.tid:
            self.tid = d["track_id"]
            self.track = {}
            self.ov.wave, self.ov.sections = [], []
            if self.tid:
                tid = self.tid
                self.ui.core.track(tid, lambda t: self._got_track(tid, t))
                self.ui.core.wave(tid, lambda w: self._got_wave(tid, w))
        ov = self.ov
        ov.dur, ov.pos, ov.mem = d["duration"], d["pos"], d["memory"]
        ov.hl = None
        if mix and mix.get("state") in ("armed", "mixing") and self.n in (mix["a"], mix["b"]):
            t0 = mix["a_t0"] if self.n == mix["a"] else mix["b_t0"]
            ov.hl = (t0, t0 + 30, BLUE if self.n == mix["a"] else ORANGE)
        ov.update()
        self.phrase.setText(self._phrase(d, mix))
        t = d["duration"] - d["pos"] if self.remain else d["pos"]
        self.time.setText(("-" if self.remain else "") + fmt_t(t) + ("   REMAIN" if self.remain else "   ELAPSED"))
        style_btn(self.time, size=18, mono=True)
        self.range.setText(f"±{round(d['range'] * 100)}%")
        style_btn(self.mt, d["keylock"], GREEN, size=14)
        j = d["jump"]
        self.jl.setText(f"JUMP\n{int(j) if j >= 1 else j}")
        mode = d.get("load_mode") or ("locked" if d["lock"] else "normal")
        style_btn(self.lock, mode != "normal", ORANGE if mode == "free" else YELLOW, size=11)
        self.lock.setText({"locked": "LOCKED", "free": "UN-\nLOCKED"}.get(mode, "LOAD\nLOCK"))
        for b in (self.mem, self.dele, self.jm, self.jp, self.time):
            b.setEnabled(loaded)

    def _got_track(self, tid: str, t: Dict[str, Any]) -> None:
        if tid == self.tid:
            self.track = t
            self.ov.sections = [s for s in t.get("sections", []) if s["kind"] != "trim"]
            self.ov.update()

    def _got_wave(self, tid: str, w: List[List[int]]) -> None:
        if tid == self.tid:
            self.ov.wave = w
            self.ov.update()

    def _phrase(self, d: Dict[str, Any], mix: Optional[Dict[str, Any]]) -> str:
        t = self.track
        if not t or not d["loaded"] or not t.get("bpm"):
            return ""
        if mix and mix.get("state") in ("armed", "mixing") and self.n in (mix["a"], mix["b"]):
            role = "OUT" if self.n == mix["a"] else "IN"
            name = mix.get("style_name") or mix["style"]
            if mix["state"] == "mixing":
                return f"MIXING {role} · {name} {round(100 * (mix.get('progress') or 0))}%"
            if role == "OUT":
                return f"LINK {name} {mix['bars']} BARS · IN {fmt_t(mix['a_t0'] - d['pos'])}"
            return f"MIX IN ▸ {mix.get('b_section') or ''} {fmt_t(mix['b_t0'])}"
        beat = 60.0 / float(t["bpm"])
        pos = d["pos"]
        into = (pos - float(t.get("downbeat_sec") or 0)) / beat
        bar = int(math.floor(into / 4)) % 8 + 1 if into >= 0 else 1
        nxt = next((s for s in t.get("sections", []) if s["start_sec"] > pos + 0.01 and s["kind"] != "trim"), None)
        s = f"BAR {bar}/8"
        if nxt:
            bars = max(0, math.ceil((nxt["start_sec"] - pos) / (4 * beat)))
            s += f" · {bars} → {SECTION_NAME.get(nxt['kind'], nxt['kind'].upper())}"
        return s


class MiniDeck(QtWidgets.QFrame):
    def __init__(self, n: int, core: Optional["Core"] = None) -> None:
        super().__init__()
        self.n, self.core, self.tid = n, core, None
        self.setStyleSheet(f"QFrame{{background:{PANEL};border:1px solid {CARD_BORDER};border-radius:10px;}}"
                           f"QLabel{{border:0;}}")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        top = QtWidgets.QHBoxLayout()
        self.badge = label(f" DECK {n} ", 12, BG, True)
        self.badge.setStyleSheet(f"background:{acc(n)};color:{BG};border-radius:6px;font-weight:700;"
                                 f"font-size:12px;padding:3px 6px;")
        self.onair = label("ON AIR", 11, RED, True)
        self.bpm = label("—", 16, TEXT, True, True)
        self.key = label("", 14, acc(n), True, True)
        top.addWidget(self.badge)
        top.addWidget(self.onair)
        top.addStretch(1)
        top.addWidget(self.bpm)
        top.addWidget(self.key)
        v.addLayout(top)
        self.title = label("", 13, TEXT, True)
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        v.addWidget(self.title)
        self.ov = Overview(n, 34)
        v.addWidget(self.ov)
        self.time = label("", 16, TEXT, False, True)
        v.addWidget(self.time)

    def update_from(self, d: Dict[str, Any]) -> None:
        self.onair.setVisible(bool(d["on_air"]))
        self.bpm.setText(f"{d['bpm']:.1f}" if d["loaded"] else "—")
        self.key.setText(d.get("key") or "")
        self.title.setText(d["title"] if d["loaded"] else "Empty deck")
        if d.get("track_id") != self.tid:              # 4-deck view: fetch this deck's waveform like DeckCard does
            self.tid, self.ov.wave = d.get("track_id"), []
            if self.tid and self.core is not None:
                tid = self.tid
                self.core.wave(tid, lambda w: self._got_wave(tid, w))
        self.ov.dur, self.ov.pos, self.ov.mem = d["duration"], d["pos"], d["memory"]
        self.ov.update()
        self.time.setText(("-" + fmt_t(d["duration"] - d["pos"]) + "  REMAIN") if d["loaded"] else "")

    def _got_wave(self, tid: str, w: List[List[int]]) -> None:
        if tid == self.tid:
            self.ov.wave = w
            self.ov.update()


class Keyboard(QtWidgets.QWidget):
    def __init__(self, ui: "TouchWindow") -> None:
        super().__init__()
        self.ui = ui
        self.q = ""
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        top = QtWidgets.QHBoxLayout()
        self.field = label("|", 17, TEXT)
        self.field.setStyleSheet(f"border:1px solid {BLUE};border-radius:8px;padding:0 12px;background:{BG};"
                                 f"color:{TEXT};font-size:17px;min-height:46px;")
        top.addWidget(self.field, 1)
        top.addWidget(btn("CLEAR", lambda: self.set_q(""), h=48), 0)
        done = btn("DONE", lambda: self.ui.show_tab("browse"), h=48)
        style_btn(done, True, BLUE)
        top.addWidget(done, 0)
        v.addLayout(top)
        self.hint = label("", 12, MUTED)
        v.addWidget(self.hint)
        for row in ("1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM⌫"):
            h = QtWidgets.QHBoxLayout()
            h.setSpacing(6)
            for ch in row:
                b = btn(ch, (lambda c=ch: self.press(c)), h=56, size=18)
                b.setMaximumWidth(72)
                h.addWidget(b)
            v.addLayout(h)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(btn("SPACE", lambda: self.press(" "), h=48))
        v.addLayout(h)

    def press(self, c: str) -> None:
        self.set_q(self.q[:-1] if c == "⌫" else self.q + c.lower())

    def set_q(self, q: str) -> None:
        self.q = q
        self.field.setText(q + "|")
        self.ui.core.req("browse_set", q=q)

    def update_from(self, b: Dict[str, Any]) -> None:
        self.hint.setText(f"{b['count']} tracks match · results on the HDMI browser and the BROWSE tab")


class TrackList(QtWidgets.QWidget):
    """Browser result list: tap a row = move the shared cursor there; drag = scroll the cursor."""

    def __init__(self, ui: Any, row_h: int = 40) -> None:
        super().__init__()
        self.ui, self.row_h = ui, row_h
        self.wide = False                     # HDMI "WIDE LIST" view (VIEW button): extra columns
        self.hdmi = row_h >= 50               # HDMI list: keep readable fonts in the COMPACT view
        self.items: List[Dict[str, Any]] = []
        self.start, self.cursor, self.count, self.rev = 0, 0, 0, -1
        self._pending = False
        self.drag_y: Optional[float] = None
        self.drag_acc = 0.0

    def rows(self) -> int:
        return max(1, self.height() // self.row_h)

    def first(self) -> int:
        return max(0, min(self.cursor - self.rows() // 2, max(0, self.count - self.rows())))

    def update_from(self, b: Dict[str, Any]) -> None:
        self.cursor, self.count = b["cursor"], b["count"]
        want = self.first()
        if b["rev"] != self.rev or want < self.start or want + self.rows() > self.start + len(self.items):
            self.fetch(want)
        self.update()

    def fetch(self, start: int) -> None:
        if self._pending:
            return
        self._pending = True

        def got(m: Dict[str, Any]) -> None:
            self._pending = False
            if m.get("ok"):
                r = m["result"]
                self.rev, self.start, self.items = r["rev"], r["start"], r["items"]
                self.update()
        self.ui.core.req("browse_page", got, start=max(0, start - 20), count=self.rows() + 60)

    def resizeEvent(self, e) -> None:         # rotation changes how many rows fit: fetch enough of them
        super().resizeEvent(e)
        if self.count:
            self.fetch(self.first())

    def mousePressEvent(self, e) -> None:
        self.drag_y, self.drag_acc = e.position().y(), 0.0

    def mouseMoveEvent(self, e) -> None:
        if self.drag_y is None:
            return
        dy = e.position().y() - self.drag_y
        self.drag_y = e.position().y()
        self.drag_acc += dy
        steps = int(self.drag_acc / self.row_h)
        if steps:
            self.drag_acc -= steps * self.row_h
            self.ui.core.req("browse_move", delta=-steps)

    def mouseReleaseEvent(self, e) -> None:
        if self.drag_y is not None and abs(self.drag_acc) < 6:
            row = self.first() + int(e.position().y() // self.row_h)
            if row < self.count:
                self.ui.core.req("browse_move", delta=row - self.cursor)
        self.drag_y = None

    def paintEvent(self, _e) -> None:
        p = QtGui.QPainter(self)
        w = self.width()
        rh = self.row_h
        big = rh >= 50
        mid = self.hdmi and not big           # HDMI COMPACT view
        p.fillRect(self.rect(), QtGui.QColor(BG))
        f_title = QtGui.QFont(SANS, 15 if big else 11 if mid else 10)
        f_title.setBold(True)
        f_sub = QtGui.QFont(SANS, 12 if big else 8)
        f_mono = QtGui.QFont(MONO, 15 if big else 12 if mid else 10)
        f_mono.setBold(True)
        right = 220 if big else 190 if mid else 150
        extra = 260 if self.wide else 0       # WIDE LIST: length + vocals columns before BPM/KEY/ENERGY
        right += extra
        first = self.first()
        right0 = right
        for r in range(self.rows()):
            right = right0
            i = first + r
            j = i - self.start
            if i >= self.count or j < 0 or j >= len(self.items):
                continue
            t = self.items[j]
            y = r * rh
            if i == self.cursor:
                p.fillRect(0, y, w, rh - 2, QtGui.QColor("#16263A"))
                p.fillRect(0, y, 4, rh - 2, QtGui.QColor(BLUE))
            p.setPen(QtGui.QColor(TEXT))
            p.setFont(f_title)
            p.drawText(QtCore.QRectF(12, y + 2, w - right - 12, rh * 0.55), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(t["title"], Qt.TextElideMode.ElideRight, w - right - 20))
            p.setFont(f_sub)
            p.setPen(QtGui.QColor(MUTED))
            p.drawText(QtCore.QRectF(12, y + rh * 0.52, w - right - 12, rh * 0.42), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(t["artist"] or "", Qt.TextElideMode.ElideRight, w - right - 20))
            p.setFont(f_mono)
            if extra:
                p.setPen(QtGui.QColor(MUTED))
                p.drawText(QtCore.QRectF(w - right + 6, y, 120, rh), Qt.AlignmentFlag.AlignVCenter,
                           fmt_t(float(t.get("duration") or 0)))
                if t.get("has_vocals"):
                    p.setPen(QtGui.QColor(YELLOW))
                    p.drawText(QtCore.QRectF(w - right + 130, y, 110, rh), Qt.AlignmentFlag.AlignVCenter, "VOX")
            r2 = right - extra
            p.setPen(QtGui.QColor(TEXT))
            p.drawText(QtCore.QRectF(w - r2 + 6, y, r2 * 0.38, rh), Qt.AlignmentFlag.AlignVCenter,
                       f"{t['bpm']:.0f}")
            p.setPen(QtGui.QColor(BLUE))
            p.drawText(QtCore.QRectF(w - r2 * 0.6, y, r2 * 0.3, rh), Qt.AlignmentFlag.AlignVCenter, t["key"])
            right = r2
            if t.get("tags"):
                p.setPen(QtGui.QColor(YELLOW))
                p.drawText(QtCore.QRectF(w - right * 0.32, y, 14, rh), Qt.AlignmentFlag.AlignVCenter, "●")
            e = int(t.get("energy") or 0)
            if e:
                bw = right * 0.2
                p.fillRect(QtCore.QRectF(w - bw - 6, y + rh * 0.25, bw, rh * 0.5), QtGui.QColor(energy_col(e)))
                p.setPen(QtGui.QColor(BG))
                p.drawText(QtCore.QRectF(w - bw - 6, y + rh * 0.25, bw, rh * 0.5), Qt.AlignmentFlag.AlignCenter, str(e))
        if self.count == 0:
            p.setPen(QtGui.QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No tracks match")
        p.end()


# ===================================================================== touch window
class TouchWindow(QtWidgets.QWidget):
    TABS = (("decks", "DECKS"), ("browse", "BROWSE"), ("cue", "CUE"), ("mixer", "MIXER"), ("system", "SYSTEM"))

    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        self.tab = "decks"
        self.setWindowTitle("RPi-DJ Touch")
        self.setFixedSize(800, 480)
        self.setStyleSheet(f"background:{BG};color:{TEXT};")
        self.st: Dict[str, Any] = {}
        self.four = False
        self.toast_at = 0.0
        self.hold = QtCore.QTimer(self, singleShot=True, interval=2000, timeout=self._shutdown)
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._topbar())
        self.stack = QtWidgets.QStackedWidget()
        root.addWidget(self.stack, 1)
        self.pages: Dict[str, QtWidgets.QWidget] = {}
        self._decks_page()
        self._four_page()
        self._browse_page()
        self.kb = Keyboard(self)
        self._add("kb", self.kb)
        self._cue_page()
        self._mixer_page()
        self._system_page()
        root.addWidget(self._nav())
        self.toast = label("", 13, TEXT, True)
        self.toast.setParent(self)
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 2026-12-08 (user): box hugs the message, translucent, never blocks touches underneath
        self.toast.setStyleSheet(f"background:rgba(20,24,30,140);color:{TEXT};"
                                 f"border:1px solid rgba(255,255,255,40);border-radius:8px;"
                                 f"font-size:13px;font-weight:700;padding:5px 12px;")
        self.toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast.hide()
        self.cover = label("Connecting to rpi-dj-core…\nMusic and the FLX-10 are not affected.", 16, MUTED, True)
        self.cover.setParent(self)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.setStyleSheet(f"background:rgba(10,12,15,235);color:{MUTED};font-size:16px;font-weight:700;")
        self.cover.setGeometry(0, 44, 800, 380)
        self.toast_timer = QtCore.QTimer(self, singleShot=True, timeout=self.toast.hide)
        core.state.connect(self.on_state)
        core.connected.connect(self.on_conn)
        self.show_tab("decks")
        # Screenshot/README helper: `echo mixer > /run/user/<uid>/rpidj-ui-tab` switches tab (decks|four|browse|cue|
        # mixer|system). Polled twice a second; one stat() per tick.
        self.tab_req = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "rpidj-ui-tab")
        self.tab_poll = QtCore.QTimer(self, interval=500, timeout=self._tab_request)
        self.tab_poll.start()

    def _tab_request(self) -> None:
        try:
            with open(self.tab_req, encoding="utf-8") as f:
                want = f.read().strip()
            os.remove(self.tab_req)
        except OSError:
            return
        if want == "four":
            self.four = True
            want = "decks"
        elif want == "decks":
            self.four = False
        if want in self.pages or want == "decks":
            self.show_tab(want)

    # ------------------------------------------------------------- layout
    def _add(self, name: str, w: QtWidgets.QWidget) -> None:
        wrap = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(wrap)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.addWidget(w)
        self.pages[name] = wrap
        self.stack.addWidget(wrap)

    def _topbar(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QFrame()
        bar.setFixedHeight(44)
        bar.setStyleSheet(f"QFrame{{background:{PANEL};border-bottom:1px solid {CARD_BORDER};}}")
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(10)
        self.flx = btn("● FLX-10", lambda: self.show_tab("system"), h=36, stretch_w=False)
        h.addWidget(self.flx)
        h.addWidget(caption("SRC"))
        self.src = label("INTERNAL", 13, TEXT, True)
        h.addWidget(self.src)
        self.mixbtn = btn("", self.mix_tap, h=36, size=12)
        h.addWidget(self.mixbtn, 1)
        self.amb = btn("AUTOMIX", self.automix_tap, h=36, size=11, stretch_w=False)
        h.addWidget(self.amb)
        self.rec = label("", 13, RED, True)
        h.addWidget(self.rec)
        self.fourb = btn("4 DECKS", self.toggle_four, h=36, stretch_w=False)
        h.addWidget(self.fourb)
        pw = btn("PWR", lambda: self.show_tab("system"), h=36, size=11, stretch_w=False)
        pw.setFixedWidth(44)
        h.addWidget(pw)
        return bar

    def _nav(self) -> QtWidgets.QWidget:
        nav = QtWidgets.QFrame()
        nav.setFixedHeight(56)
        nav.setStyleSheet(f"QFrame{{background:{PANEL};border-top:1px solid {CARD_BORDER};}}")
        h = QtWidgets.QHBoxLayout(nav)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.tabbtn: Dict[str, QtWidgets.QPushButton] = {}
        for key, text in self.TABS:
            b = QtWidgets.QPushButton(text)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
            b.clicked.connect(lambda _=False, k=key: self.show_tab(k))
            self.tabbtn[key] = b
            h.addWidget(b)
        return nav

    def show_tab(self, key: str) -> None:
        self.tab = key
        page = "four" if key == "decks" and self.four else key
        self.stack.setCurrentWidget(self.pages[page])
        for k, b in self.tabbtn.items():
            on = k == key or (key == "kb" and k == "browse")
            b.setStyleSheet(f"QPushButton{{border:0;background:transparent;font-family:'{SANS}';font-size:13px;"
                            f"font-weight:700;letter-spacing:1px;color:{BLUE if on else MUTED};"
                            f"border-top:{'3px solid ' + BLUE if on else '3px solid transparent'};}}")
        self.refresh()

    def toggle_four(self) -> None:
        self.four = not self.four
        self.show_tab("decks")

    def _decks_page(self) -> None:
        w = QtWidgets.QWidget()
        g = QtWidgets.QHBoxLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        self.cards = [DeckCard(self, "L"), DeckCard(self, "R")]
        for c in self.cards:
            g.addWidget(c, 1)
        self._add("decks", w)

    def _four_page(self) -> None:
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        self.minis = [MiniDeck(n, self.core) for n in (1, 2, 3, 4)]
        for i, m in enumerate(self.minis):
            g.addWidget(m, i // 2, i % 2)
        self._add("four", w)

    def _browse_page(self) -> None:
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        left = QtWidgets.QVBoxLayout()
        src = QtWidgets.QHBoxLayout()
        self.srcb: Dict[str, QtWidgets.QPushButton] = {}
        for k, t in (("all", "ALL"), ("history", "HISTORY"), ("tagged", "TAG LIST")):
            b = btn(t, (lambda k=k: self.core.req("browse_set", source=k)), h=40)
            self.srcb[k] = b
            src.addWidget(b)
        left.addLayout(src)
        self.tracks = TrackList(self)
        left.addWidget(self.tracks, 1)
        h.addLayout(left, 62)
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(6)
        self.findb = btn("⌕  Search…", lambda: self.show_tab("kb"), h=48, size=14)
        right.addWidget(self.findb)
        f = QtWidgets.QHBoxLayout()
        self.f_bpm = btn("BPM ±6%", lambda: self.core.req("browse_set", f_bpm=not self.st["browser"]["f_bpm"]), h=44)
        self.f_key = btn("KEY MATCH", lambda: self.core.req("browse_set", f_key=not self.st["browser"]["f_key"]), h=44)
        f.addWidget(self.f_bpm)
        f.addWidget(self.f_key)
        right.addLayout(f)
        s = QtWidgets.QHBoxLayout()
        self.sortb = btn("SORT: TITLE", lambda: self.core.req("browse_set", sort="next"), h=44)
        self.tagb = btn("TAG +", self.tag_current, h=44)
        s.addWidget(self.sortb)
        s.addWidget(self.tagb)
        right.addLayout(s)
        self.cur = label("", 12, MUTED)
        self.cur.setWordWrap(True)
        right.addWidget(self.cur)
        right.addStretch(1)
        self.prevb = btn("PREVIEW ♪ HEADPHONES", self.preview, h=44)
        right.addWidget(self.prevb)
        ld = QtWidgets.QHBoxLayout()
        self.loadL = btn("◀ LOAD L", lambda: self.load_side("L"), h=56, size=14)
        self.loadR = btn("LOAD R ▶", lambda: self.load_side("R"), h=56, size=14)
        ld.addWidget(self.loadL)
        ld.addWidget(self.loadR)
        right.addLayout(ld)
        h.addLayout(right, 38)
        self._add("browse", w)

    def _cue_page(self) -> None:
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.cue_cols: List[Dict[str, Any]] = []
        for side in ("L", "R"):
            f = QtWidgets.QFrame()
            f.setStyleSheet(f"QFrame{{background:{PANEL};border:1px solid {CARD_BORDER};border-radius:10px;}}"
                            f"QLabel{{border:0;}}")
            v = QtWidgets.QVBoxLayout(f)
            v.setContentsMargins(10, 8, 10, 8)
            v.setSpacing(6)
            head = label("", 14, TEXT, True)
            v.addWidget(head)
            pads = QtWidgets.QHBoxLayout()
            pads.setSpacing(3)
            padl = []
            for i in range(8):
                p = label(chr(65 + i), 11, MUTED, True)
                p.setAlignment(Qt.AlignmentFlag.AlignCenter)
                p.setFixedHeight(24)
                pads.addWidget(p)
                padl.append(p)
            v.addLayout(pads)
            mem = QtWidgets.QVBoxLayout()
            mem.setSpacing(4)
            v.addLayout(mem)
            v.addStretch(1)
            v.addWidget(caption("BEATGRID"))
            g1 = QtWidgets.QHBoxLayout()
            col: Dict[str, Any] = {"side": side, "head": head, "pads": padl, "mem": mem, "membtns": []}
            for t, c in (("◀ GRID", "grid_earlier"), ("GRID ▶", "grid_later"), ("SET 1.1", "grid_set_downbeat")):
                g1.addWidget(btn(t, (lambda c=c, col=col: self.deck_cmd(col, c)), h=44))
            v.addLayout(g1)
            g2 = QtWidgets.QHBoxLayout()
            g2.addWidget(btn("TAP BPM", (lambda col=col: self.deck_cmd(col, "tap")), h=44))
            g2.addWidget(btn("MEMORY +", (lambda col=col: self.deck_cmd(col, "memory")), h=44))
            v.addLayout(g2)
            self.cue_cols.append(col)
            h.addWidget(f, 1)
        self._add("cue", w)

    def _mixer_page(self) -> None:
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(10)
        self.xfb: Dict[str, QtWidgets.QPushButton] = {}
        self.talkb: Dict[str, QtWidgets.QPushButton] = {}

        def group(r: int, c: int, title: str, row: QtWidgets.QLayout) -> None:
            box = QtWidgets.QVBoxLayout()
            box.addWidget(caption(title))
            box.addLayout(row)
            g.addLayout(box, r, c)
        row = QtWidgets.QHBoxLayout()
        for k, t in (("smooth", "SMOOTH"), ("mid", "MID"), ("cut", "CUT")):
            b = btn(t, (lambda k=k: self.core.req("mixer", self.result, cmd="xf_curve", arg=k)))
            self.xfb[k] = b
            row.addWidget(b)
        group(0, 0, "CROSSFADER CURVE", row)
        row = QtWidgets.QHBoxLayout()
        self.talk = btn("TALK-OVER", lambda: self.core.req("mixer", self.result, cmd="talkover"))
        row.addWidget(self.talk)
        group(0, 1, "MIC", row)
        row = QtWidgets.QHBoxLayout()
        for k, t in (("low", "LOW"), ("mid", "MID"), ("high", "HIGH")):
            b = btn(t, (lambda k=k: self.core.req("mixer", self.result, cmd="talk_level", arg=k)))
            self.talkb[k] = b
            row.addWidget(b)
        group(1, 0, "TALK-OVER DUCKING", row)
        row = QtWidgets.QHBoxLayout()
        self.recb = btn("● START RECORDING", lambda: self.core.req("mixer", self.result, cmd="rec"))
        row.addWidget(self.recb)
        group(1, 1, "RECORDING", row)
        row = QtWidgets.QHBoxLayout()
        self.prevstop = btn("STOP PREVIEW", lambda: self.core.req("mixer", self.result, cmd="preview", arg=None))
        row.addWidget(self.prevstop)
        group(2, 0, "TRACK PREVIEW", row)
        row = QtWidgets.QHBoxLayout()
        self.fxline = label("", 13, TEXT)
        self.fxline.setMinimumHeight(44)
        self.fxline.setWordWrap(True)
        row.addWidget(self.fxline, 3)
        # The FLX-10's own BEAT FX ON/OFF never reaches the host in our mode (2026-12-08 test), so ON/OFF is here too
        self.fxon = btn("FX ON", lambda: self.core.req("beatfx", self.result, ev=["fx_on"]), h=44)
        row.addWidget(self.fxon, 1)
        group(2, 1, "BEAT FX · FLX-10 knobs", row)
        # A/B tests on the real jog screens (jogd): Digital Marker byte set A-D, beat grid source
        row = QtWidgets.QHBoxLayout()
        self.varb: Dict[str, QtWidgets.QPushButton] = {}
        for k in ("C", "A", "B", "D", "E"):
            b = btn("OFF" if k == "C" else k, (lambda k=k: self.core.req("jog", self.result, variant=k)), h=40)
            self.varb[k] = b
            row.addWidget(b)
        group(3, 0, "JOG HANDS · OFF = frozen · A-E = tests", row)
        row = QtWidgets.QHBoxLayout()
        self.gridb: Dict[str, QtWidgets.QPushButton] = {}
        for k in ("beats", "dense", "none"):
            b = btn(k.upper(), (lambda k=k: self.core.req("jog", self.result, grid=k)), h=40)
            self.gridb[k] = b
            row.addWidget(b)
        group(3, 1, "JOG BEAT GRID", row)
        g.setRowStretch(4, 1)
        self._add("mixer", w)

    def _system_page(self) -> None:
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(8)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(caption("LOAD LOCK · ALL DECKS"))
        self.lockall = btn("LOCK ALL", lambda: self.core.req("mixer", self.result, cmd="lock_all"))
        box.addWidget(self.lockall)
        g.addLayout(box, 0, 0)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(caption("HDMI SCREEN"))
        row = QtWidgets.QHBoxLayout()
        self.hdmi_browser = btn("BROWSER", lambda: self.hdmi_show("browser"))
        self.hdmi_mixxx = btn("MIXXX", lambda: self.hdmi_show("mixxx"))
        row.addWidget(self.hdmi_browser)
        row.addWidget(self.hdmi_mixxx)
        box.addLayout(row)
        g.addLayout(box, 0, 1)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(caption("CONTROLLER"))
        self.flxline = label("", 12, TEXT)
        self.flxline.setMinimumHeight(34)
        box.addWidget(self.flxline)
        g.addLayout(box, 1, 0)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(caption("LIBRARY"))
        self.libline = label("", 12, TEXT)
        self.libline.setMinimumHeight(34)
        box.addWidget(self.libline)
        g.addLayout(box, 1, 1)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(caption("14″ HDMI ROTATION · turn the monitor, then tap"))
        row = QtWidgets.QHBoxLayout()
        self.rot_btns: Dict[str, QtWidgets.QPushButton] = {}
        for text, t in ROTATIONS:
            b = btn(text, lambda t=t: self.rotate(t))
            self.rot_btns[t] = b
            row.addWidget(b)
        box.addLayout(row)
        g.addLayout(box, 2, 0, 1, 2)
        self._mark_rotation(saved_rotation())
        box = QtWidgets.QVBoxLayout()
        self.audiocap = caption("AUDIO BUFFER")
        box.addWidget(self.audiocap)
        row = QtWidgets.QHBoxLayout()
        self.buf_btns: Dict[int, QtWidgets.QPushButton] = {}
        for idx, ms in ((2, "2.9 ms"), (3, "5.8 ms"), (4, "11.6 ms"), (5, "23.2 ms")):
            b = btn(ms, lambda idx=idx: self.set_buffer(idx), mono=True)
            self.buf_btns[idx] = b
            row.addWidget(b)
        box.addLayout(row)
        box.addStretch(1)
        g.addLayout(box, 3, 0, 1, 2)
        g.setRowStretch(3, 1)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(btn("STANDBY", lambda: self.core.req("power", self.result, action="standby"), size=14), 10)
        self.shut = btn("HOLD 2 S TO SHUT DOWN", None, size=14)
        style_btn(self.shut, size=14, fg="#FF8A8D", border=RED)
        self.shut.pressed.connect(self.hold.start)
        self.shut.released.connect(self.hold.stop)
        row.addWidget(self.shut, 14)
        g.addLayout(row, 4, 0, 1, 2)
        self._add("system", w)

    # ------------------------------------------------------------- actions
    def result(self, m: Dict[str, Any]) -> None:
        if not m.get("ok"):
            self.show_toast(m.get("error", "failed"))

    def show_toast(self, msg: str) -> None:
        self.toast.setText(msg)
        self.toast.adjustSize()                          # box = text size, not the full screen width
        w = min(self.toast.width(), self.width() - 40)
        self.toast.setGeometry((self.width() - w) // 2, 412 - self.toast.height(), w, self.toast.height())
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(2200)

    def side_deck(self, side: str) -> int:
        return self.cards[0 if side == "L" else 1].n

    def load_side(self, side: str) -> None:
        n = self.side_deck(side)
        self.show_toast(f"Loading to Deck {n}…")
        self.core.req("browse_load", self.result, deck=n)

    def preview(self) -> None:
        cur = (self.st.get("browser") or {}).get("current")
        if cur:
            self.core.req("mixer", self.result, cmd="preview", arg=cur["id"])

    def tag_current(self) -> None:
        cur = (self.st.get("browser") or {}).get("current")
        if cur:
            self.core.req("tag", self.result, track=cur["id"])

    def deck_cmd(self, col: Dict[str, Any], c: str, arg: Any = None) -> None:
        self.core.req("deck", self.result, n=self.side_deck(col["side"]), cmd=c, arg=arg)

    def mix_pair(self):
        decks = self.st.get("decks") or {}
        a = next((c.n for c in self.cards if decks.get(str(c.n), {}).get("play")), None)
        if a is None:
            return None
        b = next((c.n for c in self.cards if c.n != a), None)
        db = decks.get(str(b), {})
        if not db.get("loaded") or db.get("play"):
            return None
        return a, b

    def mix_tap(self) -> None:
        m = self.st.get("mix")
        if m and m.get("state") in ("armed", "mixing"):
            self.core.req("mix_cancel", self.result)
            return
        pair = self.mix_pair()
        if pair:
            self.core.req("mix", self.result, a=pair[0], b=pair[1], mode="now", style="auto")

    def automix_tap(self) -> None:
        on = (self.st.get("automix") or {}).get("on")
        self.core.req("automix", self.result, action="stop" if on else "start")

    def hdmi_show(self, what: str) -> None:
        ws = "1" if what == "browser" else "3"
        try:
            subprocess.Popen(["swaymsg", "workspace", ws], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.Popen(["swaymsg", "focus", "output", "DSI-2"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            self.show_toast("swaymsg not available")

    def set_buffer(self, idx: int) -> None:
        self.core.req("audio_buffer", self.result, index=idx)

    def rotate(self, t: str) -> None:
        if apply_rotation(t):
            self._mark_rotation(t)
            self.show_toast("14″ screen: " + dict((v, k) for k, v in ROTATIONS)[t].title())
        else:
            self.show_toast("Rotation failed (swaymsg)")

    def _mark_rotation(self, cur: str) -> None:
        for t, b in self.rot_btns.items():
            style_btn(b, on=(t == cur))

    def _shutdown(self) -> None:
        self.core.req("power", self.result, action="shutdown", confirmed=True)

    # ------------------------------------------------------------- state
    def on_conn(self, ok: bool) -> None:
        self.cover.setVisible(not ok)
        if ok:
            self.cover.lower()
        else:
            self.cover.setText("rpi-dj-core is not answering · reconnecting…\nMusic and the FLX-10 are not affected.")
            self.cover.raise_()

    def on_state(self, st: Dict[str, Any]) -> None:
        self.st = st
        if self.cover.isVisible():
            self.on_conn(True)
        t = (st.get("toast") or {})
        if t.get("at", 0) > self.toast_at and t.get("msg"):
            if self.toast_at:
                self.show_toast(t["msg"])
            self.toast_at = t["at"]
        self.refresh()

    def refresh(self) -> None:
        st = self.st
        if not st:
            return
        decks, mix = st["decks"], st.get("mix")
        flx_ok = st.get("flx")
        no_audio = flx_ok and not st.get("flx_audio", True)     # on USB but not vendor-unlocked: silent
        self.flx.setText(("● FLX-10 NO AUDIO" if no_audio else "● FLX-10" if flx_ok else "● FLX-10 ASLEEP")
                         + ("" if st.get("mixxx") else " · ENGINE?"))
        style_btn(self.flx, fg=RED if no_audio else GREEN if flx_ok and st.get("mixxx") else YELLOW)
        self.rec.setText("● REC" if st["mixer"]["rec"] else "")
        style_btn(self.fourb, self.four, BLUE)
        am = st.get("automix") or {}
        self.amb.setText(f"AUTO ON · {am.get('mixes', 0)}" if am.get("on") else "AUTOMIX")
        self.amb.setToolTip(am.get("msg") or "")
        style_btn(self.amb, bool(am.get("on")), GREEN, size=11)
        if mix and mix.get("state") == "mixing":
            name = mix.get("style_name") or mix["style"]
            self.mixbtn.setText(f"MIXING {name} {round(100 * (mix.get('progress') or 0))}% · TAP = STOP")
            self.mixbtn.setEnabled(True)
            style_btn(self.mixbtn, True, GREEN)
        elif mix and mix.get("state") == "armed":
            a = decks[str(mix["a"])]
            name = mix.get("style_name") or mix["style"]
            self.mixbtn.setText(f"LINK {name} · IN {fmt_t(mix['a_t0'] - a['pos'])} · TAP = CANCEL")
            self.mixbtn.setEnabled(True)
            style_btn(self.mixbtn, True, YELLOW)
        else:
            pair = self.mix_pair()
            self.mixbtn.setText(f"MIX NOW  {pair[0]} ▸ {pair[1]}" if pair else "")
            self.mixbtn.setEnabled(bool(pair))
            style_btn(self.mixbtn, False, fg=BLUE, border=BTN_BORDER if pair else PANEL)
        if self.tab == "decks":
            if self.four:
                for m in self.minis:
                    m.update_from(decks[str(m.n)])
            else:
                for c in self.cards:
                    c.update_from(decks[str(c.n)], mix)
        b = st.get("browser") or {}
        if self.tab == "browse" and b:
            for k, bt in self.srcb.items():
                style_btn(bt, b["source"] == k, BLUE)
            style_btn(self.f_bpm, b["f_bpm"], BLUE)
            style_btn(self.f_key, b["f_key"], BLUE)
            self.sortb.setText(f"SORT: {b['sort'].upper()}")
            self.findb.setText(f"⌕  {b['q']}" if b["q"] else "⌕  Search…")
            cur = b.get("current")
            if cur:
                self.cur.setText(f"{cur['title']}\n{cur['artist']}\n{cur['bpm']:.1f} BPM · {cur['key']} · E {cur['energy']}"
                                 + (" · TAGGED" if cur.get("tags") else ""))
            else:
                self.cur.setText("")
            for side, bt in (("L", self.loadL), ("R", self.loadR)):
                n = self.side_deck(side)
                d = decks[str(n)]
                bt.setText(f"◀ LOAD D{n}" if side == "L" else f"LOAD D{n} ▶")
                mode = d.get("load_mode") or ("locked" if d["lock"] else "normal")
                # normal: a playing deck loads only while off air (core asks for a 2nd press); UNLOCKED: always
                bt.setEnabled(mode == "free" or (mode == "normal" and not (d["play"] and d.get("on_air"))))
                style_btn(bt, False, size=14)
            style_btn(self.prevb, st["mixer"]["preview"], GREEN)
            self.tracks.update_from(b)
        if self.tab == "kb" and b:
            self.kb.update_from(b)
        if self.tab == "cue":
            for col in self.cue_cols:
                n = self.side_deck(col["side"])
                d = decks[str(n)]
                col["head"].setText(f"DECK {n} · PADS {sum(d['pads'])}/8 · MEMORY {len(d['memory'])}")
                for i, p in enumerate(col["pads"]):
                    on = d["pads"][i]
                    p.setStyleSheet(f"background:{acc(n) if on else BTN};color:{BG if on else MUTED};"
                                    f"border-radius:4px;font-weight:700;font-size:11px;")
                self._mem_list(col, n, d)
        if self.tab == "mixer":
            mx = st["mixer"]
            for k, bt in self.xfb.items():
                style_btn(bt, mx["xf_curve"] == k, BLUE)
            for k, bt in self.talkb.items():
                style_btn(bt, mx["talk_level"] == k, BLUE)
            style_btn(self.talk, mx["talkover"], YELLOW)
            self.recb.setText("■ STOP RECORDING" if mx["rec"] else "● START RECORDING")
            style_btn(self.recb, mx["rec"], RED)
            style_btn(self.prevstop, mx["preview"], GREEN)
            fx = st.get("beatfx") or {}
            if fx:
                beat = fx['beat'] if str(fx['beat']).endswith('%') else f"{fx['beat']} BEAT"
                self.fxline.setText(f"{fx['fx']} · {beat} · {fx['ch']} · LEVEL {fx['level'] * 100:.0f}% · "
                                    + ("ON" if fx["on"] else "OFF") + ("" if fx.get("ok", True) else " · NOT LOADED"))
                self.fxline.setStyleSheet(f"color:{GREEN if fx['on'] else TEXT};")
                self.fxon.setText("FX OFF" if fx["on"] else "FX ON")
                style_btn(self.fxon, fx["on"], GREEN)
            jog = st.get("jog") or {}
            for k, b in self.varb.items():
                style_btn(b, jog.get("variant") == k, BLUE)
            for k, b in self.gridb.items():
                style_btn(b, jog.get("grid") == k, BLUE)
        if self.tab == "system":
            style_btn(self.lockall, all(d["lock"] for d in decks.values()), YELLOW)
            self.flxline.setText(("● DDJ-FLX10 connected · NO AUDIO (unlock pending/failed)" if no_audio
                                  else "● DDJ-FLX10 connected · audio unlocked" if flx_ok
                                  else "● DDJ-FLX10 asleep / unplugged · touch it to wake")
                                 + ("\nEngine (Mixxx) running" if st.get("mixxx") else "\nEngine (Mixxx) not answering"))
            au = st.get("audio") or {}
            for idx, b in self.buf_btns.items():
                style_btn(b, on=(idx == au.get("buffer")), mono=True)
            self.audiocap.setText(f"AUDIO BUFFER · LOAD {au.get('usage', 0) * 100:.0f}% · "
                                  f"{au.get('overloads', 0)} DROPOUTS · stop decks to change")
            lib = st.get("library") or {}
            self.libline.setText(f"{lib.get('all', 0)} tracks · {lib.get('tagged', 0)} tagged · "
                                 f"{lib.get('history', 0)} played")

    def _mem_list(self, col: Dict[str, Any], n: int, d: Dict[str, Any]) -> None:
        mem = d["memory"][:5]
        if [b[0] for b in col["membtns"]] == mem and col.get("n") == n:
            return
        col["n"] = n
        for _t, row in col["membtns"]:
            while row.count():
                it = row.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            col["mem"].removeItem(row)
        col["membtns"] = []
        for t in mem:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(btn(f"● {fmt_t(t)}.{int((t % 1) * 10)}",
                              (lambda t=t, col=col: self.deck_cmd(col, "memory_go", t)), h=40, size=14, mono=True), 1)
            x = btn("×", (lambda t=t, col=col: self.deck_cmd(col, "memory_delete", t)), h=40, size=18, stretch_w=False)
            x.setFixedWidth(44)
            row.addWidget(x)
            col["mem"].addLayout(row)
            col["membtns"].append((t, row))


# ===================================================================== HDMI browser window
class HdmiBrowser(QtWidgets.QWidget):
    """Big-screen browser: the shared result list + the selected track in detail. Scrolled by the FLX-10 Browse
    knob (phase 5), the touch BROWSE tab, or touch on this list."""

    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        self.setWindowTitle("RPi-DJ Browser")
        self.st: Dict[str, Any] = {}
        self.detail: Dict[str, Any] = {}
        self.wave: List[List[int]] = []
        self.cur_id: Optional[str] = None
        # no stylesheet here: it would cascade to self.side and paint over the detail panel; paintEvent fills BG
        self.list = TrackList(self, row_h=56)
        # landscape: list | detail side by side. portrait (monitor turned, height > width): detail on top, list below
        self.lay = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.Direction.LeftToRight, self)
        self.lay.setContentsMargins(24, 90, 24, 24)
        self.lay.setSpacing(24)
        self.lay.addWidget(self.list, 60)
        self.side = QtWidgets.QWidget()
        self.lay.addWidget(self.side, 40)
        self.portrait = False
        self.view = "detail"                 # VIEW button (core browser.view): detail | list | compact
        core.state.connect(self.on_state)

    PORTRAIT_DETAIL_H = 560

    def resizeEvent(self, e) -> None:
        portrait = self.height() > self.width()
        if portrait != self.portrait:
            self.portrait = portrait
            if portrait:
                self.lay.setDirection(QtWidgets.QBoxLayout.Direction.BottomToTop)   # side (added 2nd) on top
                self.lay.setContentsMargins(24, 90, 24, 90)                         # footer below the list
                self.side.setFixedHeight(self.PORTRAIT_DETAIL_H)
            else:
                self.lay.setDirection(QtWidgets.QBoxLayout.Direction.LeftToRight)
                self._margins()
                self.side.setMinimumHeight(0)
                self.side.setMaximumHeight(16777215)
        super().resizeEvent(e)

    def _margins(self) -> None:
        """Landscape: the footer sits under the side panel, or under the list when WIDE LIST hides the panel."""
        if not self.portrait:
            self.lay.setContentsMargins(24, 90, 24, 24 if self.view != "list" else 90)

    def on_state(self, st: Dict[str, Any]) -> None:
        self.st = st
        b = st.get("browser") or {}
        if not b:
            return
        v = b.get("view") or "detail"
        if v != self.view:
            self.view = v
            self.side.setVisible(v != "list")
            self.list.wide = v == "list"
            self.list.row_h = 40 if v == "compact" else 56
            self.list.rev = -1                   # row count changed: re-fetch enough rows
            self._margins()
        self.list.update_from(b)
        cur = b.get("current")
        cid = cur["id"] if cur else None
        if cid != self.cur_id:
            self.cur_id = cid
            self.detail, self.wave = {}, []
            if cid:
                self.core.track(cid, lambda t, c=cid: self._got(c, t))
                self.core.wave(cid, lambda w, c=cid: self._gotw(c, w), n=240)
        self.update()

    def _got(self, cid: str, t: Dict[str, Any]) -> None:
        if cid == self.cur_id:
            self.detail = t
            self.update()

    def _gotw(self, cid: str, w: List[List[int]]) -> None:
        if cid == self.cur_id:
            self.wave = w
            self.update()

    def paintEvent(self, _e) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(BG))
        b = self.st.get("browser") or {}
        f = QtGui.QFont(SANS, 15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor(MUTED))
        src = {"all": "ALL TRACKS", "history": "HISTORY", "tagged": "TAG LIST"}.get(b.get("source"), "")
        filt = " · ".join(x for x, on in (("BPM ±6%", b.get("f_bpm")), ("KEY MATCH", b.get("f_key"))) if on)
        head = f"BROWSER · {src} · {b.get('count', 0)} TRACKS · SORT {str(b.get('sort', '')).upper()}"
        if self.view != "detail":
            head += " · " + {"list": "WIDE LIST", "compact": "COMPACT"}.get(self.view, "")
        if b.get("q"):
            head += f" · SEARCH “{b['q']}”"
        if filt:
            head += f" · {filt}"
        if not self.core.ok():
            head = "rpi-dj-core is not answering · reconnecting… (music is not affected)"
        p.drawText(QtCore.QRectF(24, 24, self.width() - 48, 40), Qt.AlignmentFlag.AlignVCenter, head)
        sx = self.side.geometry().x()
        sw = self.side.geometry().width()
        y = self.side.geometry().y()
        t = self.detail if self.side.isVisible() else {}
        if t:
            ft = QtGui.QFont(SANS, 22)
            ft.setBold(True)
            p.setFont(ft)
            p.setPen(QtGui.QColor(TEXT))
            p.drawText(QtCore.QRectF(sx, y, sw, 70), Qt.TextFlag.TextWordWrap, t["title"])
            y += 76
            p.setFont(QtGui.QFont(SANS, 15))
            p.setPen(QtGui.QColor(MUTED))
            p.drawText(QtCore.QRectF(sx, y, sw, 30), Qt.AlignmentFlag.AlignVCenter, t.get("artist") or "")
            y += 50
            fm = QtGui.QFont(MONO, 34)
            fm.setBold(True)
            p.setFont(fm)
            p.setPen(QtGui.QColor(TEXT))
            p.drawText(QtCore.QRectF(sx, y, 220, 60), Qt.AlignmentFlag.AlignVCenter, f"{t['bpm']:.1f}")
            p.setPen(QtGui.QColor(BLUE))
            p.drawText(QtCore.QRectF(sx + 230, y, 140, 60), Qt.AlignmentFlag.AlignVCenter, t.get("key") or "")
            e = int(t.get("energy") or 0)
            if e:
                p.fillRect(QtCore.QRectF(sx + 380, y + 8, 90, 46), QtGui.QColor(energy_col(e)))
                p.setPen(QtGui.QColor(BG))
                p.setFont(QtGui.QFont(MONO, 20, QtGui.QFont.Weight.Bold))
                p.drawText(QtCore.QRectF(sx + 380, y + 8, 90, 46), Qt.AlignmentFlag.AlignCenter, f"E {e}")
            y += 80
            dur = float(t.get("duration") or 0) or 1.0
            wh = 120
            p.fillRect(QtCore.QRectF(sx, y, sw, wh), QtGui.QColor(PANEL))
            if self.wave:
                cw = sw / len(self.wave)
                bandc = [QtGui.QColor(c) for c in ("#FF5A5F", "#F5B942", "#4DA3FF", "#3DDC84")]
                for i, (amp, band) in enumerate(self.wave):
                    bh = amp / 255.0 * (wh - 8)
                    p.fillRect(QtCore.QRectF(sx + i * cw, y + (wh - bh) / 2, max(1.0, cw - 0.5), bh), bandc[band % 4])
            y += wh + 6
            for s in t.get("sections", []):
                if s["kind"] == "trim":
                    continue
                x0, x1 = sx + s["start_sec"] / dur * sw, sx + s["end_sec"] / dur * sw
                p.fillRect(QtCore.QRectF(x0, y, max(1.0, x1 - x0 - 2), 16),
                           QtGui.QColor(SECTION_COL.get(s["kind"], DIM)))
            y += 30
            p.setFont(QtGui.QFont(SANS, 13))
            p.setPen(QtGui.QColor(MUTED))
            names = " · ".join(f"{s['label']} {fmt_t(s['start_sec'])}" for s in t.get("sections", [])
                               if s["kind"] in ("intro", "drop", "breakdown", "outro"))[:400]
            p.drawText(QtCore.QRectF(sx, y, sw, 90), Qt.TextFlag.TextWordWrap, names)
            y += 100
            ref_b, ref_k = b.get("ref_bpm"), b.get("ref_key")
            if ref_b:
                diff = (t["bpm"] - ref_b) / ref_b * 100
                p.setFont(QtGui.QFont(SANS, 15, QtGui.QFont.Weight.Bold))
                p.setPen(QtGui.QColor(GREEN if abs(diff) <= 6 else YELLOW))
                p.drawText(QtCore.QRectF(sx, y, sw, 30), Qt.AlignmentFlag.AlignVCenter,
                           f"vs playing: {diff:+.1f}% tempo · key {t.get('key')} → {ref_k}")
        lay = self.st.get("flx_layer") or {"L": 1, "R": 2}
        p.setFont(QtGui.QFont(SANS, 13))
        p.setPen(QtGui.QColor(MUTED))
        fx, fw = (24, self.width() - 48) if self.portrait or not self.side.isVisible() else (sx, sw)
        p.drawText(QtCore.QRectF(fx, self.height() - 64, fw, 24), Qt.AlignmentFlag.AlignVCenter,
                   f"FLX-10 knob: turn = scroll · press LEFT → DECK {lay['L']} · press RIGHT → DECK {lay['R']}")
        p.drawText(QtCore.QRectF(fx, self.height() - 38, fw, 24), Qt.AlignmentFlag.AlignVCenter,
                   "BACK = all tracks · VIEW = layout · SHIFT+PAGE = jog mode · SHIFT+jog = jog zoom")
        p.end()


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("rpi-dj-ui")
    app.setDesktopFileName("rpi-dj-ui")
    core = Core()
    touch = TouchWindow(core)
    touch.show()
    hdmi = None
    if "--no-hdmi" not in sys.argv:
        rot = saved_rotation()
        if rot != "normal" and os.environ.get("SWAYSOCK"):
            apply_rotation(rot, save=False)        # sway.conf starts the output landscape; restore the user's choice
        hdmi = HdmiBrowser(core)
        hdmi.resize(*((1080, 1920) if rot != "normal" else (1920, 1080)))
        hdmi.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
