"""Shared browser state: ONE source/search/filter/sort + cursor, driven by the touch BROWSE tab, the HDMI browser
and the FLX-10 Browse knobs (forwarded through the bridge, phase 5). The HDMI window just renders it."""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

from .library import Library

SOURCES = ("all", "history", "tagged")
SORTS = ("title", "artist", "bpm", "key", "energy")
# HDMI browser display modes, cycled by the FLX-10 VIEW button (rekordbox/Serato: VIEW changes the browser layout).
# detail = list + selected-track detail panel; list = full-width list with every column; compact = denser rows.
VIEWS = ("detail", "list", "compact")
VIEW_NAMES = {"detail": "LIST + TRACK DETAIL", "list": "WIDE LIST", "compact": "COMPACT LIST"}


class Browser:
    def __init__(self, lib: Library):
        self.lib = lib
        self.source = "all"
        self.q = ""
        self.sort = "title"
        self.f_bpm = False
        self.f_key = False
        self.ref_bpm: Optional[float] = None
        self.ref_key: Optional[str] = None
        self.cursor = 0
        self.view = VIEWS[0]
        self.rev = 0                     # bumps when the RESULT LIST changes (clients re-fetch it)
        self.results: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self.refresh()

    def refresh(self) -> None:
        with self._lock:
            keep = self.results[self.cursor]["id"] if self.results and self.cursor < len(self.results) else None
            self.results = self.lib.search(
                q=self.q, source="history" if self.source == "history" else "all",
                tagged=self.source == "tagged",
                bpm=self.ref_bpm if self.f_bpm else None, bpm_pct=6.0 if self.f_bpm else 0.0,
                key=self.ref_key if self.f_key else None, sort=self.sort, limit=2000)
            ids = [r["id"] for r in self.results]
            self.cursor = ids.index(keep) if keep in ids else 0
            self.rev += 1

    def next_view(self, step: int = 1) -> str:
        """VIEW button: next HDMI browser display mode (layout only: the result list does not change)."""
        self.view = VIEWS[(VIEWS.index(self.view) + step) % len(VIEWS)]
        return self.view

    def set(self, **kw: Any) -> None:
        if kw.get("view") in VIEWS:              # layout only: no refresh of the result list
            self.view = kw["view"]
            if len(kw) == 1:
                return
        if "source" in kw and kw["source"] in SOURCES:
            self.source = kw["source"]
        if "q" in kw:
            self.q = str(kw["q"])[:80]
        if kw.get("sort") == "next":
            self.sort = SORTS[(SORTS.index(self.sort) + 1) % len(SORTS)]
        elif kw.get("sort") in SORTS:
            self.sort = kw["sort"]
        for f in ("f_bpm", "f_key"):
            if f in kw:
                setattr(self, f, bool(kw[f]))
        self.refresh()

    def set_reference(self, bpm: Optional[float], key: Optional[str]) -> None:
        """The deck the filters match against (the playing / on-air deck)."""
        changed = (bpm, key) != (self.ref_bpm, self.ref_key)
        self.ref_bpm, self.ref_key = bpm, key
        if changed and (self.f_bpm or self.f_key):
            self.refresh()

    def move(self, delta: int) -> None:
        with self._lock:
            if self.results:
                self.cursor = max(0, min(len(self.results) - 1, self.cursor + int(delta)))

    def current(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.results[self.cursor] if self.results else None

    def state(self) -> Dict[str, Any]:
        return {"source": self.source, "q": self.q, "sort": self.sort, "f_bpm": self.f_bpm, "f_key": self.f_key,
                "ref_bpm": self.ref_bpm, "ref_key": self.ref_key, "cursor": self.cursor,
                "count": len(self.results), "rev": self.rev, "view": self.view,
                "current": self.current()}

    def page(self, start: int, count: int) -> List[Dict[str, Any]]:
        with self._lock:
            return self.results[max(0, start):max(0, start) + count]
