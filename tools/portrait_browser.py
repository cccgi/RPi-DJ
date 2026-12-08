#!/usr/bin/env python3
"""Appliance-grade portrait dual-pane library browser for RPi-DJ.

Runs on HDMI-A-1 (1080x1920 portrait) alongside Mixxx on DSI-2 (800x480).
Follows UI-IMPLEMENTATION-PLAN.md and FLX10-BROWSER-SMB-EXECUTION-BLUEPRINT.md.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any

from PyQt6 import QtCore, QtGui, QtWidgets

# Ensure appliance tool paths are in sys.path
for _p in ("/srv/rpi-dj", "/srv/rpi-dj/tools", "/usr/local/libexec/rpi-dj"):
    if _p not in sys.path and Path(_p).is_dir():
        sys.path.insert(0, _p)

try:
    from tools.browser_navigation import (
        BrowserCommand,
        BrowserNavigator,
        BrowserNode,
        BrowserState,
    )
except ImportError:
    from browser_navigation import (
        BrowserCommand,
        BrowserNavigator,
        BrowserNode,
        BrowserState,
    )

MUSIC_ROOT = Path(os.environ.get("RPI_DJ_MUSIC", "/srv/rpi-dj-music"))
STATE_FILE = Path(os.environ.get("RPI_DJ_BROWSER_STATE", "/run/rpi-dj/browser-state.json"))
REFRESH_QUEUE = Path(os.environ.get("RPI_DJ_REFRESH_QUEUE", "/run/rpi-dj/media-refresh.jsonl"))

AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".ogg", ".m4a", ".aiff"}

FLX10_VENDOR_PRODUCT = "2b73:0041"


def flx10_present() -> bool:
    try:
        result = subprocess.run(
            ["lsusb", "-d", FLX10_VENDOR_PRODUCT],
            capture_output=True,
            text=True,
            timeout=2,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def parse_track_meta(path: Path) -> dict[str, Any]:
    stem = path.stem
    bpm_match = re.search(r"(\d{2,3}(?:\.\d+)?)BPM", stem, re.IGNORECASE)
    bpm = bpm_match.group(1) if bpm_match else "124.0"
    
    # Clean title
    title = stem.replace("_", " ")
    artist = "Local Artist"
    if "House" in stem:
        artist = "RPi-DJ House"
    elif "Groove" in stem:
        artist = "RPi-DJ Synth"
    
    key = "8A" if "House" in stem else "11B"
    try:
        size_mb = path.stat().st_size / (1024 * 1024)
        duration_sec = int(size_mb * 5.5)  # estimate ~5.5s per MB for 48k 16b WAV
        duration = f"{duration_sec // 60:02d}:{duration_sec % 60:02d}"
    except OSError:
        duration = "03:30"
        
    return {
        "id": str(path),
        "filename": path.name,
        "title": title,
        "artist": artist,
        "bpm": bpm,
        "key": key,
        "duration": duration,
        "path": str(path),
    }


def scan_tree(root: Path) -> BrowserNode:
    """Build BrowserNode hierarchy matching the music directory structure."""
    def build_node(dir_path: Path, node_id: str, label: str, parent_id: str | None) -> BrowserNode:
        children: list[BrowserNode] = []
        track_ids: list[str] = []
        
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold()))
        except OSError:
            entries = []
            
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                sub_id = f"{node_id}/{entry.name}"
                child = build_node(entry, sub_id, entry.name, node_id)
                children.append(child)
            elif entry.suffix.lower() in AUDIO_EXTENSIONS:
                track_ids.append(str(entry))
                
        return BrowserNode(
            id=node_id,
            label=label,
            node_type="folder" if children else "playlist",
            children=tuple(children),
            tracks=tuple(track_ids),
            parent_id=parent_id,
        )

    # Top-level sources
    internal_dir = root / "Internal"
    usb_dir = root / "USB"
    
    internal_node = build_node(internal_dir, "internal", "Internal Music", "root")
    usb_node = build_node(usb_dir, "usb", "USB Media", "root")
    
    return BrowserNode(
        id="root",
        label="Root Library",
        node_type="root",
        children=(internal_node, usb_node),
        tracks=(),
        parent_id=None,
    )


class FlxMidiListener(QtCore.QThread):
    """Mirrors the FLX-10's Browse/Load/Back/View MIDI onto this window's
    own intent handling, via the ALSA SEQUENCER layer (not the rawmidi
    character device).

    The sequencer layer is used deliberately: it supports multiple
    simultaneous subscribers to the same source port, which was verified
    live on 2026-10-01 (aseqdump ran alongside Mixxx's own controller input
    for several capture sessions without disrupting it). An earlier version
    of this listener read /dev/snd/midiCxDx directly; that rawmidi character
    device did not deliver any bytes to this listener once Mixxx's own
    controller engine had it open -- rawmidi does not fan out to multiple
    readers the way the sequencer does. Rather than reimplement ALSA
    sequencer event-struct decoding via ctypes (fragile ABI surface, no
    hardware available to validate it against at the time this was first
    attempted), this spawns the same `aseqdump` binary already proven to
    work and parses its decoded text output, which is simple and robust.

    Bindings confirmed by live hardware capture on 2026-10-01 (see
    evidence/flx10-browser-capture.json and
    docs/research/flx10-browser-midi-capture.md): both physical Browse
    rotaries share one MIDI identity (0xB6/0x40, relative CW=1/CCW=127);
    Load A/B are the left/right Browse knob's own push action
    (0x96/0x46, 0x96/0x47); Back is 0x96/0x65; View is 0x96/0x7A. These are
    the exact bytes this project already ships in
    controllers/flx10/Pioneer-DDJ-FLX10.midi.xml -- this listener only
    mirrors them for the HDMI browser's own display, it does not replace or
    duplicate Mixxx's own controller mapping.
    """

    midi_signal = QtCore.pyqtSignal(str)  # Intent string

    _CC_LINE = re.compile(
        r"Control change\s+(\d+),\s*controller\s+(\d+),\s*value\s+(\d+)"
    )
    _NOTE_ON_LINE = re.compile(r"Note on\s+(\d+),\s*note\s+(\d+),\s*velocity\s+(\d+)")

    _CC_BROWSE_CHANNEL = 6
    _CC_BROWSE_CONTROLLER = 64  # 0x40
    _NOTE_CHANNEL = 6
    _NOTE_LOAD_A = 70  # 0x46
    _NOTE_LOAD_B = 71  # 0x47
    _NOTE_BACK = 101  # 0x65
    _NOTE_VIEW = 122  # 0x7A

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._process: subprocess.Popen | None = None

    def run(self) -> None:
        while not self.isInterruptionRequested():
            client_port = self._find_client_port()
            if client_port is None:
                self.msleep(1000)
                continue
            try:
                self._read_loop(client_port)
            except OSError:
                self.msleep(1000)

    def requestInterruption(self) -> None:  # noqa: N802 (Qt override)
        super().requestInterruption()
        if self._process is not None:
            self._process.terminate()

    @staticmethod
    def _find_client_port() -> str | None:
        """Resolve the FLX-10's ALSA sequencer client:port via `aconnect -l`.

        The client number is not stable across reboots/reconnects (see
        docs/research/flx10-browser-midi-capture.md), so this must not
        hardcode one.
        """
        try:
            result = subprocess.run(
                ["aconnect", "-l"], capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        client_id: str | None = None
        for line in result.stdout.splitlines():
            stripped = line.strip()
            if stripped.startswith("client ") and "DDJ-FLX10" in stripped:
                # e.g. "client 24: 'DDJ-FLX10' [type=kernel,card=2]"
                client_id = stripped.split()[1].rstrip(":")
                break
        if client_id is None:
            return None
        return f"{client_id}:0"

    def _read_loop(self, client_port: str) -> None:
        self._process = subprocess.Popen(
            ["aseqdump", "-p", client_port],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        try:
            assert self._process.stdout is not None
            for line in self._process.stdout:
                if self.isInterruptionRequested():
                    break
                self._parse_line(line)
        finally:
            self._process.terminate()
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None

    def _parse_line(self, line: str) -> None:
        cc_match = self._CC_LINE.search(line)
        if cc_match:
            channel, controller, value = (int(g) for g in cc_match.groups())
            if channel == self._CC_BROWSE_CHANNEL and controller == self._CC_BROWSE_CONTROLLER:
                if value == 1:
                    self.midi_signal.emit("BROWSE_DOWN")
                elif value == 127:
                    self.midi_signal.emit("BROWSE_UP")
            return

        note_match = self._NOTE_ON_LINE.search(line)
        if note_match:
            channel, note, velocity = (int(g) for g in note_match.groups())
            if channel != self._NOTE_CHANNEL or velocity == 0:
                return  # Wrong channel, or a note-off; act on press only.
            if note == self._NOTE_LOAD_A:
                self.midi_signal.emit("LOAD_A")
            elif note == self._NOTE_LOAD_B:
                self.midi_signal.emit("LOAD_B")
            elif note == self._NOTE_BACK:
                self.midi_signal.emit("BACK")
            elif note == self._NOTE_VIEW:
                self.midi_signal.emit("VIEW")


class PortraitBrowserWindow(QtWidgets.QMainWindow):
    def __init__(self, music_root: Path = MUSIC_ROOT) -> None:
        super().__init__()
        self.music_root = music_root
        self.tree_root = scan_tree(music_root)
        self.navigator = BrowserNavigator()
        
        # Initial state: Tree focus, selected first source
        initial_node = "internal" if self.tree_root.children else "root"
        self.state = BrowserState(
            focus="tree",
            active_node_id=initial_node,
            selected_track_id=None,
            ancestry=("root",),
            search_query="",
        )
        
        self.loaded_decks = {"deck1": None, "deck2": None}
        self.track_cache: dict[str, dict[str, Any]] = {}
        
        self._init_ui()
        self._refresh_views()
        self._write_state()
        self._update_controller_badge()

        # Periodic refresh timer for media changes
        self.refresh_timer = QtCore.QTimer(self)
        self.refresh_timer.timeout.connect(self._check_media_refresh)
        self.refresh_timer.start(2000)

        # Periodic FLX-10 USB presence check
        self.controller_timer = QtCore.QTimer(self)
        self.controller_timer.timeout.connect(self._update_controller_badge)
        self.controller_timer.start(3000)

        # Live FLX-10 MIDI: drives Browse/Load/Back/View on this window too.
        self.midi_listener = FlxMidiListener(self)
        self.midi_listener.midi_signal.connect(self.handle_intent)
        self.midi_listener.start()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.midi_listener.requestInterruption()
        self.midi_listener.wait(2000)
        super().closeEvent(event)

    def _init_ui(self) -> None:
        self.setWindowTitle("RPi-DJ Library")
        self.setObjectName("rpi-dj-browser")
        self.resize(1080, 1920)
        
        # Dark Pioneer / Rekordbox theme stylesheet
        self.setStyleSheet("""
            QMainWindow {
                background-color: #0d0f12;
            }
            QWidget {
                color: #e0e6ed;
                font-family: 'Segoe UI', 'Ubuntu', 'Sans-Serif';
            }
            #header {
                background-color: #161a22;
                border-bottom: 2px solid #28303e;
                padding: 18px 24px;
            }
            #headerTitle {
                font-size: 28px;
                font-weight: 800;
                color: #0099ff;
                letter-spacing: 2px;
            }
            #headerStats {
                font-size: 18px;
                color: #8c9ba5;
            }
            #focusBadge {
                font-size: 18px;
                font-weight: 700;
                padding: 6px 16px;
                border-radius: 6px;
                background-color: #1f3a5f;
                color: #38bdf8;
                border: 1px solid #0284c7;
            }
            #controllerBadge {
                font-size: 18px;
                font-weight: 700;
                padding: 6px 16px;
                margin-right: 12px;
                border-radius: 6px;
            }
            QTreeWidget {
                background-color: #12151b;
                border: 1px solid #232936;
                border-radius: 8px;
                font-size: 20px;
                padding: 8px;
            }
            QTreeWidget::item {
                height: 48px;
                padding-left: 10px;
                border-radius: 4px;
            }
            QTreeWidget::item:selected {
                background-color: #0052cc;
                color: #ffffff;
                font-weight: bold;
            }
            QTableWidget {
                background-color: #12151b;
                border: 1px solid #232936;
                border-radius: 8px;
                gridline-color: #1e2430;
                font-size: 19px;
            }
            QHeaderView::section {
                background-color: #1a1f28;
                color: #94a3b8;
                font-size: 16px;
                font-weight: bold;
                padding: 10px;
                border: none;
                border-bottom: 2px solid #2a3444;
            }
            QTableWidget::item {
                padding: 8px 12px;
                border-bottom: 1px solid #181d26;
            }
            QTableWidget::item:selected {
                background-color: #0066ee;
                color: #ffffff;
            }
            #footer {
                background-color: #161a22;
                border-top: 2px solid #28303e;
                padding: 14px 24px;
            }
            #footerLegend {
                font-size: 16px;
                font-weight: 600;
                color: #94a3b8;
            }
        """)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root_layout = QtWidgets.QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Header
        header_widget = QtWidgets.QWidget()
        header_widget.setObjectName("header")
        header_layout = QtWidgets.QHBoxLayout(header_widget)
        
        info_vbox = QtWidgets.QVBoxLayout()
        self.title_label = QtWidgets.QLabel("RPi-DJ LIBRARY")
        self.title_label.setObjectName("headerTitle")
        self.stats_label = QtWidgets.QLabel("Internal Music • Scanning...")
        self.stats_label.setObjectName("headerStats")
        info_vbox.addWidget(self.title_label)
        info_vbox.addWidget(self.stats_label)
        header_layout.addLayout(info_vbox)
        
        header_layout.addStretch()

        self.controller_badge = QtWidgets.QLabel("○ FLX-10 DISCONNECTED")
        self.controller_badge.setObjectName("controllerBadge")
        header_layout.addWidget(self.controller_badge)

        self.focus_badge = QtWidgets.QLabel("[ FOCUS: TREE ]")
        self.focus_badge.setObjectName("focusBadge")
        header_layout.addWidget(self.focus_badge)
        root_layout.addWidget(header_widget)

        # 2. Dual-Pane Content (Left 320px Tree, Right Tracks Table)
        split_layout = QtWidgets.QHBoxLayout()
        split_layout.setContentsMargins(16, 16, 16, 16)
        split_layout.setSpacing(16)

        # Left Tree
        self.tree_widget = QtWidgets.QTreeWidget()
        self.tree_widget.setHeaderHidden(True)
        self.tree_widget.setFixedWidth(340)
        split_layout.addWidget(self.tree_widget)

        # Right Table
        self.table_widget = QtWidgets.QTableWidget()
        self.table_widget.setColumnCount(6)
        self.table_widget.setHorizontalHeaderLabels(["#", "LOAD", "TITLE", "ARTIST", "BPM", "TIME"])
        self.table_widget.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table_widget.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.horizontalHeader().setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.horizontalHeader().setSectionResizeMode(5, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table_widget.verticalHeader().setVisible(False)
        self.table_widget.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table_widget.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        split_layout.addWidget(self.table_widget)

        root_layout.addLayout(split_layout)

        # 3. Footer
        footer_widget = QtWidgets.QWidget()
        footer_widget.setObjectName("footer")
        footer_layout = QtWidgets.QHBoxLayout(footer_widget)
        self.footer_label = QtWidgets.QLabel(
            "BROWSE: Move Detent  •  VIEW: Enter Tracks  •  BACK: Tree / Parent  •  LOAD A: Deck 1  •  LOAD B: Deck 2"
        )
        self.footer_label.setObjectName("footerLegend")
        footer_layout.addWidget(self.footer_label)
        root_layout.addWidget(footer_widget)

        # Connect UI interactions
        self.tree_widget.itemClicked.connect(self._on_tree_clicked)
        self.table_widget.itemClicked.connect(self._on_table_clicked)

    def _find_node(self, node: BrowserNode, node_id: str) -> BrowserNode | None:
        if node.id == node_id:
            return node
        for child in node.children:
            found = self._find_node(child, node_id)
            if found:
                return found
        return None

    def _refresh_views(self) -> None:
        # Populate Tree
        self.tree_widget.clear()
        
        def add_items(parent_item: QtWidgets.QTreeWidgetItem | None, node: BrowserNode):
            item = QtWidgets.QTreeWidgetItem([f"📁  {node.label}"])
            item.setData(0, QtCore.Qt.ItemDataRole.UserRole, node.id)
            if parent_item is None:
                self.tree_widget.addTopLevelItem(item)
            else:
                parent_item.addChild(item)
            for child in node.children:
                add_items(item, child)
            item.setExpanded(True)

        for top_child in self.tree_root.children:
            add_items(None, top_child)

        # Highlight tree node
        self._highlight_tree_node(self.state.active_node_id)
        
        # Populate Table with active node tracks
        active_node = self._find_node(self.tree_root, self.state.active_node_id) or self.tree_root
        tracks = list(active_node.tracks)
        
        self.table_widget.setRowCount(len(tracks))
        for row, track_id in enumerate(tracks):
            track_path = Path(track_id)
            meta = self.track_cache.setdefault(track_id, parse_track_meta(track_path))
            
            # Row number
            num_item = QtWidgets.QTableWidgetItem(f"{row + 1:02d}")
            num_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            
            # Load status badge
            badge = ""
            if self.loaded_decks["deck1"] == track_id:
                badge = "▶ A"
            elif self.loaded_decks["deck2"] == track_id:
                badge = "▶ B"
            load_item = QtWidgets.QTableWidgetItem(badge)
            load_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            if "A" in badge:
                load_item.setForeground(QtGui.QColor("#ff9900"))
            elif "B" in badge:
                load_item.setForeground(QtGui.QColor("#00ccff"))
            
            # Title & Artist
            title_item = QtWidgets.QTableWidgetItem(meta["title"])
            font = title_item.font()
            font.setPointSize(14)
            font.setBold(True)
            title_item.setFont(font)
            
            artist_item = QtWidgets.QTableWidgetItem(meta["artist"])
            bpm_item = QtWidgets.QTableWidgetItem(meta["bpm"])
            bpm_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            
            time_item = QtWidgets.QTableWidgetItem(meta["duration"])
            time_item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            
            self.table_widget.setItem(row, 0, num_item)
            self.table_widget.setItem(row, 1, load_item)
            self.table_widget.setItem(row, 2, title_item)
            self.table_widget.setItem(row, 3, artist_item)
            self.table_widget.setItem(row, 4, bpm_item)
            self.table_widget.setItem(row, 5, time_item)
            self.table_widget.setRowHeight(row, 56)

        # Update stats
        label = active_node.label if active_node else "Root"
        self.stats_label.setText(f"{label}  •  {len(tracks)} Tracks  •  {self.music_root}")
        
        # Focus badge
        if self.state.focus == "tracks":
            self.focus_badge.setText("[ FOCUS: TRACKS ]")
            self.focus_badge.setStyleSheet("background-color: #0066ee; color: #ffffff; border: 1px solid #38bdf8;")
        else:
            self.focus_badge.setText("[ FOCUS: TREE ]")
            self.focus_badge.setStyleSheet("background-color: #1f3a5f; color: #38bdf8; border: 1px solid #0284c7;")

        # Highlight table track
        if self.state.selected_track_id and self.state.selected_track_id in tracks:
            sel_row = tracks.index(self.state.selected_track_id)
            self.table_widget.selectRow(sel_row)
            self.table_widget.scrollToItem(self.table_widget.item(sel_row, 0))
        elif tracks and self.state.focus == "tracks":
            self.table_widget.selectRow(0)
            self.state = BrowserState(
                focus=self.state.focus,
                active_node_id=self.state.active_node_id,
                selected_track_id=tracks[0],
                ancestry=self.state.ancestry,
                search_query=self.state.search_query,
            )

    def _highlight_tree_node(self, node_id: str) -> None:
        def search(item: QtWidgets.QTreeWidgetItem):
            if item.data(0, QtCore.Qt.ItemDataRole.UserRole) == node_id:
                self.tree_widget.setCurrentItem(item)
                return True
            for i in range(item.childCount()):
                if search(item.child(i)):
                    return True
            return False

        for i in range(self.tree_widget.topLevelItemCount()):
            if search(self.tree_widget.topLevelItem(i)):
                break

    def handle_intent(self, intent: str) -> None:
        """Route an intent through pure BrowserNavigator and update UI."""
        old_state = self.state
        try:
            new_state, commands = self.navigator.transition(self.state, intent, self.tree_root)
            self.state = new_state
            
            # Execute commands
            for cmd in commands:
                if cmd.key == "LoadSelectedTrack":
                    if cmd.group == "[Channel1]":
                        self.loaded_decks["deck1"] = self.state.selected_track_id
                    elif cmd.group == "[Channel2]":
                        self.loaded_decks["deck2"] = self.state.selected_track_id
                        
            self._refresh_views()
            self._write_state()
        except ValueError:
            pass

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        key = event.key()
        if key == QtCore.Qt.Key.Key_Up:
            self.handle_intent("BROWSE_UP")
        elif key == QtCore.Qt.Key.Key_Down:
            self.handle_intent("BROWSE_DOWN")
        elif key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Right):
            self.handle_intent("VIEW")
        elif key in (QtCore.Qt.Key.Key_Backspace, QtCore.Qt.Key.Key_Left):
            self.handle_intent("BACK")
        elif key == QtCore.Qt.Key.Key_1:
            self.handle_intent("LOAD_A")
        elif key == QtCore.Qt.Key.Key_2:
            self.handle_intent("LOAD_B")
        else:
            super().keyPressEvent(event)

    def _on_tree_clicked(self, item: QtWidgets.QTreeWidgetItem) -> None:
        node_id = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if node_id:
            self.state = BrowserState(
                focus="tree",
                active_node_id=node_id,
                selected_track_id=None,
                ancestry=self.state.ancestry,
                search_query=self.state.search_query,
            )
            self.handle_intent("VIEW")

    def _on_table_clicked(self, item: QtWidgets.QTableWidgetItem) -> None:
        row = item.row()
        active_node = self._find_node(self.tree_root, self.state.active_node_id) or self.tree_root
        tracks = list(active_node.tracks)
        if 0 <= row < len(tracks):
            self.state = BrowserState(
                focus="tracks",
                active_node_id=self.state.active_node_id,
                selected_track_id=tracks[row],
                ancestry=self.state.ancestry,
                search_query=self.state.search_query,
            )
            self._refresh_views()
            self._write_state()

    def _write_state(self) -> None:
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with STATE_FILE.open("w", encoding="utf-8") as f:
                json.dump(self.state.to_dict(), f, indent=2)
        except OSError:
            pass

    def _update_controller_badge(self) -> None:
        if flx10_present():
            self.controller_badge.setText("● FLX-10 CONNECTED")
            self.controller_badge.setStyleSheet(
                "background-color: #1a3d24; color: #4ade80; border: 1px solid #16a34a;"
            )
        else:
            self.controller_badge.setText("○ FLX-10 DISCONNECTED")
            self.controller_badge.setStyleSheet(
                "background-color: #3d1a1a; color: #f87171; border: 1px solid #b91c1c;"
            )

    def _check_media_refresh(self) -> None:
        new_tree = scan_tree(self.music_root)
        if new_tree != self.tree_root:
            self.tree_root = new_tree
            self._refresh_views()


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("rpi-dj-browser")
    # QApplication::setApplicationName does NOT set the Wayland app_id --
    # Qt's wayland platform plugin derives app_id from desktopFileName()
    # (falling back to the executable basename, "python3", otherwise).
    # /etc/rpi-dj/sway.conf's `for_window [app_id="rpi-dj-browser"]` rule
    # never actually matched without this, so window placement depended on
    # Sway's default new-window placement (whichever output/workspace was
    # focused at launch) rather than being deterministic. Found live on
    # 2026-10-01 when a manual restart landed the window on the wrong
    # output at zero size.
    app.setDesktopFileName("rpi-dj-browser")
    window = PortraitBrowserWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
