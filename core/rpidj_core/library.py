"""Library for rpi-dj-core: our index (library.json from tools/deploy_library.py) + read-only facts from Mixxx's DB.

Mixxx's DB is opened read-only (mode=ro) and only for: which tracks Mixxx's "Tracks" view shows, their exact
durations, and the samplerate. That is what the patch-free loader steers through (see loader.py).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

INDEX = Path("/var/lib/rpi-dj/library/library.json")
MIXXX_DB = Path("/var/lib/rpi-dj/profiles/2gb/mixxx/mixxxdb.sqlite")
STATE = Path("/var/lib/rpi-dj/library/core-state.json")      # tags + history (ours, not Mixxx's)

BAND_ORDER = ("bass", "drums", "other", "vocals")


def camelot_parse(k: Optional[str]):
    if not k:
        return None
    s = k.strip().upper()
    if len(s) < 2 or s[-1] not in "AB" or not s[:-1].isdigit():
        return None
    n = int(s[:-1])
    return (n, s[-1]) if 1 <= n <= 12 else None


def key_compatible(a: Optional[str], b: Optional[str]) -> bool:
    """Same key, +-1 on the wheel (same letter), or relative major/minor (same number)."""
    pa, pb = camelot_parse(a), camelot_parse(b)
    if not pa or not pb:
        return False
    if pa == pb or pa[0] == pb[0]:
        return True
    if pa[1] != pb[1]:
        return False
    d = (pa[0] - pb[0]) % 12
    return d in (1, 11)



def fold(text: str) -> str:
    """Lower-case, accents stripped (Vietnamese "Nhường" -> "nhuong", "đ" -> "d"): the touch keyboard has no
    diacritics, so search compares folded text on both sides."""
    t = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in t if not unicodedata.combining(c))

class Library:
    def __init__(self, index: Path = INDEX, mixxx_db: Path = MIXXX_DB, state: Path = STATE):
        self.index_path, self.mixxx_db, self.state_path = index, mixxx_db, state
        self.tracks: List[Dict[str, Any]] = []
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.by_path: Dict[str, Dict[str, Any]] = {}
        self._mixxx_rows: List[Dict[str, Any]] = []      # rows of Mixxx's Tracks view
        self._mixxx_loaded = 0.0
        self._lock = threading.Lock()
        self.tags: Dict[str, List[str]] = {}
        self.history: List[Dict[str, Any]] = []
        self.load()

    # ------------------------------------------------------------------ loading
    def load(self) -> None:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        tracks = data.get("tracks", [])
        for t in tracks:
            t["_search"] = fold(f"{t.get('artist', '')} {t.get('title', '')} {t.get('file_name', '')}")
        self.tracks = tracks
        self.by_id = {str(t["id"]): t for t in tracks}
        self.by_path = {t["path"]: t for t in tracks}
        try:
            st = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.tags = st.get("tags", {})
            self.history = st.get("history", [])
        except (OSError, ValueError):
            pass

    def save_state(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps({"tags": self.tags, "history": self.history[-500:]}), encoding="utf-8")
            tmp.replace(self.state_path)
        except OSError:
            pass

    def mixxx_rows(self, max_age: float = 30.0) -> List[Dict[str, Any]]:
        """Tracks Mixxx's library 'Tracks' view lists (not deleted, file present), with exact durations."""
        with self._lock:
            if self._mixxx_rows and time.monotonic() - self._mixxx_loaded < max_age:
                return self._mixxx_rows
            uri = f"file:{self.mixxx_db}?mode=ro"
            try:
                c = sqlite3.connect(uri, uri=True, timeout=2.0)
                rows = c.execute(
                    "select l.id, t.location, l.duration, l.bpm, l.samplerate from library l "
                    "join track_locations t on l.location = t.id "
                    "where l.mixxx_deleted = 0 and t.fs_deleted = 0").fetchall()
                c.close()
            except sqlite3.Error:
                return self._mixxx_rows
            self._mixxx_rows = [{"mixxx_id": r[0], "path": r[1], "duration": float(r[2] or 0),
                                 "bpm": float(r[3] or 0), "samplerate": int(r[4] or 0)} for r in rows]
            self._mixxx_loaded = time.monotonic()
            return self._mixxx_rows

    # ------------------------------------------------------------------ queries
    def brief(self, t: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": t["id"], "title": t.get("title", ""), "artist": t.get("artist", ""),
                "bpm": round(float(t.get("bpm") or 0), 2), "key": t.get("key") or "",
                "key_last": t.get("key_last") or "", "energy": t.get("energy") or 0,
                "duration": float(t.get("duration_sec") or 0), "tags": self.tags.get(str(t["id"]), []),
                "has_vocals": any(s.get("has_vocals") for s in t.get("sections", []))}

    def search(self, q: str = "", source: str = "all", bpm: Optional[float] = None, bpm_pct: float = 0.0,
               key: Optional[str] = None, tagged: bool = False, sort: str = "title",
               limit: int = 400) -> List[Dict[str, Any]]:
        words = [w for w in fold(q).split() if w]
        if source == "history":
            seen, pool = set(), []
            for h in reversed(self.history):
                t = self.by_id.get(str(h["id"]))
                if t and t["id"] not in seen:
                    seen.add(t["id"])
                    pool.append(t)
        else:
            pool = self.tracks
        out = []
        for t in pool:
            if words and not all(w in t["_search"] for w in words):
                continue
            if tagged and not self.tags.get(str(t["id"])):
                continue
            if bpm and bpm_pct > 0:
                tb = float(t.get("bpm") or 0)
                # half/double time counts as a match
                if not any(abs(tb * m - bpm) <= bpm * bpm_pct / 100 for m in (1, 2, 0.5)):
                    continue
            if key and not key_compatible(key, t.get("key")):
                continue
            out.append(t)
        if source != "history":
            keyf = {"title": lambda t: (t.get("title") or "").lower(),
                    "artist": lambda t: ((t.get("artist") or "").lower(), (t.get("title") or "").lower()),
                    "bpm": lambda t: float(t.get("bpm") or 0),
                    "key": lambda t: (camelot_parse(t.get("key")) or (99, "Z")),
                    "energy": lambda t: -(t.get("energy") or 0)}.get(sort)
            if keyf:
                out.sort(key=keyf)
        return [self.brief(t) for t in out[:limit]]

    def track(self, tid: str) -> Optional[Dict[str, Any]]:
        t = self.by_id.get(str(tid))
        if not t:
            return None
        d = self.brief(t)
        d.update({"path": t["path"], "downbeat_sec": t.get("downbeat_sec", 0),
                  "phrase_offset_beats": t.get("phrase_offset_beats", 0),
                  "sections": t.get("sections", []), "cues": t.get("cues", []), "lufs": t.get("lufs")})
        return d

    def waveform(self, tid: str, n: int = 200) -> List[List[int]]:
        """n columns of [amplitude 0..255, dominant band index in BAND_ORDER] from PulseCrate's stem waveform."""
        t = self.by_id.get(str(tid))
        wf = (t or {}).get("waveform") or {}
        bands = wf.get("bands") or {}
        arrs = [bands.get(b) or [] for b in BAND_ORDER]
        m = max((len(a) for a in arrs), default=0)
        if m == 0:
            return []
        out = []
        for i in range(n):
            lo, hi = i * m // n, max(i * m // n + 1, (i + 1) * m // n)
            peaks = [max(a[lo:hi]) if len(a) >= hi else 0 for a in arrs]
            amp = max(peaks)
            out.append([amp, peaks.index(amp) if amp else 0])
        return out

    def identify(self, duration: float, bpm: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """Which index track is this, from what Mixxx reports for a deck (duration, file_bpm)."""
        if duration <= 0:
            return None
        cands = [r for r in self.mixxx_rows() if abs(r["duration"] - duration) < 0.06]
        if len(cands) > 1 and bpm:
            near = [r for r in cands if abs(r["bpm"] - bpm) < 0.02]
            cands = near or cands
        for r in cands:
            t = self.by_path.get(r["path"])
            if t:
                return t
        return None

    # ------------------------------------------------------------------ tags / history
    def toggle_tag(self, tid: str, tag: str = "tag") -> List[str]:
        k = str(tid)
        cur = self.tags.get(k, [])
        cur = [x for x in cur if x != tag] if tag in cur else cur + [tag]
        if cur:
            self.tags[k] = cur
        else:
            self.tags.pop(k, None)
        self.save_state()
        return cur

    def add_history(self, tid: str) -> None:
        if self.history and str(self.history[-1]["id"]) == str(tid):
            return
        self.history.append({"id": str(tid), "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        self.save_state()

    def counts(self) -> Dict[str, int]:
        return {"all": len(self.tracks), "tagged": len(self.tags), "history": len(self.history)}


def view_order(rows: Sequence[Dict[str, Any]], descending: bool) -> List[Dict[str, Any]]:
    """Mixxx's Tracks view sorted by Duration. Ties are ordered by Mixxx id here; the loader verifies every
    pick anyway and steps over ties, so an exact tie rule is not required."""
    return sorted(rows, key=lambda r: (r["duration"], r["mixxx_id"]), reverse=descending)
