"""Patch-free "load THIS track into deck N" for stock Mixxx 2.5 (decision D1 = patch-free, 2026-12-08).

Mixxx has no control that loads a file by path. It does have controls that steer its own library view:
  [Library] clear_search, sort_column (13 = Duration), sort_order;  [Playlist] SelectTrackKnob (+-n rows,
  wraps at both ends);  [ChannelN]/[PreviewDeck1] LoadSelectedTrack.
Closed loop, so it never loads a wrong track into a real deck:
  1. sort Mixxx's Tracks view by Duration; we rebuild the same order from Mixxx's DB (library.view_order);
  2. find which row is selected NOW: load it into the silent [PreviewDeck1] and read duration + file_bpm;
  3. move the selection by the difference (shortest way round the wrap); repeat 2 to confirm;
  4. only then LoadSelectedTrack into the target deck, and verify that deck's duration.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from .library import Library, view_order
from .link import Link

PREVIEW = "[PreviewDeck1]"
SORT_DURATION = 13
DUR_TOL = 0.06


class LoadError(Exception):
    pass


class Loader:
    def __init__(self, link: Link, lib: Library):
        self.link, self.lib = link, lib
        self._lock = threading.Lock()          # one load at a time: they all steer the same Mixxx view

    # ------------------------------------------------------------------ helpers
    def _press(self, group: str, key: str) -> None:
        self.link.set([(group, key, 1)])
        self.link.set([(group, key, 0)])

    def _wait(self, group: str, key: str, pred, timeout: float) -> Optional[float]:
        end = time.monotonic() + timeout
        v = None
        while time.monotonic() < end:
            v = self.link.get1(group, key)
            if v is not None and pred(v):
                return v
            time.sleep(0.04)
        return None

    def _eject_preview(self) -> bool:
        if (self.link.get1(PREVIEW, "play") or 0) > 0:
            self.link.set([(PREVIEW, "play", 0)])
        if (self.link.get1(PREVIEW, "track_loaded") or 0) > 0 or (self.link.get1(PREVIEW, "duration") or 0) > 0:
            self._press(PREVIEW, "eject")
            return (self._wait(PREVIEW, "track_loaded", lambda v: v == 0, 2.0) is not None and
                    self._wait(PREVIEW, "duration", lambda v: v == 0, 1.0) is not None)
        return True

    def _selected(self) -> Optional[Tuple[float, float]]:
        """(duration, bpm) of the row selected in Mixxx's library view, read through the preview deck.
        Only a value read after a CONFIRMED eject -> load cycle counts: a stale duration from the previous
        preview load would make us 'see' the wrong row (seen live 2026-12-08)."""
        if not self._eject_preview():
            return None
        self._press(PREVIEW, "LoadSelectedTrack")
        if self._wait(PREVIEW, "track_loaded", lambda v: v > 0, 2.5) is None:
            return None
        d = self._wait(PREVIEW, "duration", lambda v: v > 0, 1.0)
        if d is None:
            return None
        bpm = self.link.get1(PREVIEW, "file_bpm") or 0.0
        return d, bpm

    def _move(self, delta: int) -> None:
        if delta:
            self.link.set([("[Playlist]", "SelectTrackKnob", delta), ("[Playlist]", "SelectTrackKnob", 0)])
            time.sleep(0.5 + abs(delta) * 0.003)     # Mixxx applies moves on its GUI thread; 50 ms was too short (live test)

    @staticmethod
    def _match(order: List[Dict[str, Any]], dur: float, bpm: float) -> List[int]:
        idx = [i for i, r in enumerate(order) if abs(r["duration"] - dur) < DUR_TOL]
        if len(idx) > 1 and bpm:
            near = [i for i in idx if abs(order[i]["bpm"] - bpm) < 0.02]
            idx = near or idx
        return idx

    def _prepare_view(self) -> bool:
        """Sorted by Duration; returns True if descending."""
        self._press("[Library]", "clear_search")
        if self.link.get1("[Library]", "sort_column") != SORT_DURATION:
            self.link.set([("[Library]", "sort_column", SORT_DURATION)])
            time.sleep(0.3)
        return (self.link.get1("[Library]", "sort_order") or 0) >= 0.5

    # ------------------------------------------------------------------ API
    def load(self, deck: int, path: str, to_preview: bool = False) -> Dict[str, Any]:
        """to_preview: stop once the target is identified -- it is then already in [PreviewDeck1]."""
        with self._lock:
            t0 = time.monotonic()
            group = f"[Channel{deck}]"
            rows = self.lib.mixxx_rows(max_age=5)
            if not any(r["path"] == path for r in rows):
                rows = self.lib.mixxx_rows(max_age=0)
            target = next((r for r in rows if r["path"] == path), None)
            if target is None:
                raise LoadError("Mixxx has not scanned this file yet")
            desc = self._prepare_view()
            order = view_order(rows, desc)
            n = len(order)
            tidx = next(i for i, r in enumerate(order) if r["path"] == path)
            moves = 0
            self.trace: List[str] = []
            for attempt in range(8):
                sel = self._selected()
                self.trace.append(f"a{attempt} sel={sel}")
                if sel is None:
                    self._move(1)                       # no selection yet: this selects the first row
                    continue
                cand = self._match(order, *sel)
                self.trace.append(f"  cand={cand[:4]} tidx={tidx} n={n}")
                if not cand:
                    # the view is not the full Tracks list (sidebar on a playlist/crate?): go to Tracks
                    self.link.set([("[Playlist]", "SelectPlaylist", -50), ("[Playlist]", "SelectPlaylist", 0)])
                    time.sleep(0.4)
                    desc = self._prepare_view()
                    order = view_order(rows, desc)
                    tidx = next(i for i, r in enumerate(order) if r["path"] == path)
                    continue
                if tidx in cand or any(order[i]["path"] == path for i in cand):
                    if to_preview:
                        return {"ok": True, "deck": "preview", "moves": moves,
                                "ms": int((time.monotonic() - t0) * 1000)}
                    self._press(group, "LoadSelectedTrack")
                    ok = self._wait(group, "duration", lambda v: abs(v - target["duration"]) < DUR_TOL, 4.0)
                    self._press(PREVIEW, "eject")
                    if ok is None:
                        raise LoadError("deck did not report the expected track")
                    return {"ok": True, "deck": deck, "moves": moves, "ms": int((time.monotonic() - t0) * 1000)}
                cidx = min(cand, key=lambda i: abs(i - tidx))
                delta = tidx - cidx
                if abs(delta) > n // 2:
                    delta -= n if delta > 0 else -n
                self.trace.append(f"  move {delta}")
                self._move(delta)
                moves += 1
            self._press(PREVIEW, "eject")
            raise LoadError("could not reach the track in Mixxx's library view")
