#!/usr/bin/env python3
"""Write OUR beat grid and PulseCrate's key into Mixxx's library DB, so Mixxx's sync/quantize/bar markers use the
same grid the MPL director plans with, and Mixxx does not spend Pi CPU re-analysing on every load.

Run ON THE PI, as root, with Mixxx STOPPED (Mixxx caches loaded tracks and writes them back):
    sudo ./mixxx_test_session.sh stop
    sudo python3 mixxx_import_analysis.py [--dry-run]
    sudo ./mixxx_test_session.sh restore

Why Mixxx keeps these values: its analyzers skip a track whose grid/key version differs from their own as long as
"re-analyse" is off (the default; see AnalyzerBeats/AnalyzerKey::shouldAnalyze in Mixxx 2.5). The DJ can still
edit the grid on the controller (bpm_lock stays 0). Hot cues are NOT written here: Mixxx already imports
PulseCrate's cues from the files' own tags when it parses each track.

Stdlib only (the Pi's system python3). Backs up the DB first.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import struct
import time
from pathlib import Path

DB = Path("/var/lib/rpi-dj/profiles/2gb/mixxx/mixxxdb.sqlite")
INDEX = Path("/var/lib/rpi-dj/library/library.json")
BEATS_VERSION = "BeatGrid-2.0"
BEATS_SUBVERSION = "rpi-dj-t0"          # anything != Mixxx's own preferred sub-version keeps the grid
KEYS_VERSION = "KeyMap-1.0"
KEYS_SUBVERSION = "rpi-dj-pulsecrate"

# Camelot -> mixxx.track.io.key.ChromaticKey (proto/keys.proto) and the text Mixxx shows
_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]            # ids 1..12
_MINOR = ["Cm", "C#m", "Dm", "Ebm", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm"]  # ids 13..24
_CAMELOT_B = ["B", "F#", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E"]          # 1B..12B
_CAMELOT_A = ["G#m", "Ebm", "Bbm", "Fm", "Cm", "Gm", "Dm", "Am", "Em", "Bm", "F#m", "C#m"]  # 1A..12A


def camelot_to_key(camelot: str | None) -> tuple[int, str] | None:
    if not camelot:
        return None
    s = camelot.strip().upper()
    if len(s) < 2 or s[-1] not in "AB" or not s[:-1].isdigit():
        return None
    n = int(s[:-1])
    if not 1 <= n <= 12:
        return None
    if s[-1] == "B":
        name = _CAMELOT_B[n - 1]
        return _MAJOR.index(name) + 1, name
    name = _CAMELOT_A[n - 1]
    return _MINOR.index(name) + 13, name


# --- minimal protobuf (proto2) encoder ---------------------------------------------------------------------
def _varint(v: int) -> bytes:
    if v < 0:
        v += 1 << 64
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _field_varint(num: int, v: int) -> bytes:
    return _varint(num << 3) + _varint(v)


def _field_double(num: int, v: float) -> bytes:
    return _varint((num << 3) | 1) + struct.pack("<d", v)


def _field_msg(num: int, payload: bytes) -> bytes:
    return _varint((num << 3) | 2) + _varint(len(payload)) + payload


def beatgrid_blob(bpm: float, first_beat_frame: int) -> bytes:
    """mixxx.track.io.BeatGrid { Bpm bpm = 1 { double bpm = 1 }; Beat first_beat = 2 { int32 frame_position = 1 } }"""
    return _field_msg(1, _field_double(1, bpm)) + _field_msg(2, _field_varint(1, first_beat_frame))


def keymap_blob(key_id: int, key_text: str) -> bytes:
    """mixxx.track.io.key.KeyMap { global_key = 1; global_key_text = 2; source = 4 (FILE_METADATA=1) } -- same
    field set/order Mixxx itself writes (checked byte-for-byte against its blobs on the Pi, 2026-12-08)."""
    return _field_varint(1, key_id) + _field_msg(2, key_text.encode("utf-8")) + _field_varint(4, 1)


def first_bar_frame(bpm: float, downbeat_sec: float, samplerate: int) -> int:
    """Earliest beat >= 0 that is a whole number of BARS before our downbeat: Mixxx draws bar markers every
    4 beats from the grid's first beat, so this keeps its bar markers on our bar lines."""
    bar = 4 * 60.0 / bpm
    t = downbeat_sec % bar
    return int(round(t * samplerate))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--index", type=Path, default=INDEX)
    a = ap.parse_args()

    tracks = json.loads(a.index.read_text(encoding="utf-8"))["tracks"]
    by_path = {t["path"]: t for t in tracks}

    if not a.dry_run:
        bak = a.db.with_name(a.db.name + time.strftime(".bak-import-%Y%m%d-%H%M%S"))
        shutil.copy2(a.db, bak)
        print("backup", bak)

    c = sqlite3.connect(a.db)
    rows = c.execute(
        "select l.id, t.location, l.samplerate from library l join track_locations t on l.location = t.id "
        "where l.mixxx_deleted = 0 and t.fs_deleted = 0").fetchall()
    n_grid = n_key = n_skip_sr = n_unmatched = 0
    for lib_id, location, samplerate in rows:
        t = by_path.get(location)
        if t is None:
            n_unmatched += 1
            continue
        bpm = float(t.get("bpm") or 0)
        if bpm > 0 and samplerate:
            frame = first_bar_frame(bpm, float(t.get("downbeat_sec") or 0), int(samplerate))
            if not a.dry_run:
                c.execute("update library set beats = ?, beats_version = ?, beats_sub_version = ?, bpm = ? "
                          "where id = ?", (beatgrid_blob(bpm, frame), BEATS_VERSION, BEATS_SUBVERSION, bpm, lib_id))
            n_grid += 1
        elif bpm > 0:
            n_skip_sr += 1
        k = camelot_to_key(t.get("key"))
        if k:
            if not a.dry_run:
                c.execute("update library set keys = ?, keys_version = ?, keys_sub_version = ?, key_id = ?, key = ? "
                          "where id = ?", (keymap_blob(k[0], k[1]), KEYS_VERSION, KEYS_SUBVERSION, k[0], k[1], lib_id))
            n_key += 1
    if not a.dry_run:
        c.commit()
    c.close()
    print(f"library rows {len(rows)}  grids {n_grid}  keys {n_key}  no-samplerate {n_skip_sr}  "
          f"not-in-index {n_unmatched}  {'(dry run)' if a.dry_run else 'written'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
