#!/usr/bin/env python3
"""RPi-DJ bounded media ingestion service.

Promotes completed audio files from staging (.incoming) into the library (Internal)
and queues directory refresh requests for Mixxx.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time
from typing import Any

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None


DEFAULT_ROOT = Path("/srv/rpi-dj-music")
DEFAULT_QUEUE = Path("/run/rpi-dj/media-refresh.jsonl")
DEFAULT_MAX_CANDIDATES = 500
STABLE_DURATION_NS = 5_000_000_000  # 5 monotonic seconds (5 * 10^9 ns)
SUPPORTED_EXTENSIONS = frozenset({".wav", ".flac", ".mp3", ".ogg", ".m4a", ".aiff"})


@dataclass(frozen=True)
class IngestResult(Mapping):
    """Result of an ingestion evaluation for a candidate file."""
    status: str  # "accepted", "ignored", "deferred", "failed"
    source_path: str
    destination_path: str | None
    reason_code: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source_path": self.source_path,
            "destination_path": self.destination_path,
            "reason_code": self.reason_code,
        }

    def __getitem__(self, key: str) -> Any:
        if key in ("status", "source_path", "destination_path", "reason_code"):
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        yield from ("status", "source_path", "destination_path", "reason_code")

    def __len__(self) -> int:
        return 4


def _fsync_file(path: Path) -> None:
    try:
        with path.open("ab") as f:
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass


def _fsync_dir(path: Path) -> None:
    try:
        flags = os.O_RDONLY
        if hasattr(os, "O_DIRECTORY"):
            flags |= os.O_DIRECTORY
        fd = os.open(path, flags)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def _append_queue(queue_path: Path, dest_dir: Path, now_ns: int) -> None:
    """Append a compact JSON refresh request with exclusive file lock and fsync."""
    queue_path.parent.mkdir(parents=True, exist_ok=True, mode=0o775)
    try:
        os.chmod(queue_path.parent, 0o775)
    except OSError:
        pass

    record = {
        "schema_version": 1,
        "kind": "refresh_directory",
        "path": dest_dir.as_posix(),
        "completed_monotonic_ns": now_ns,
    }
    line = (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8")

    fd = os.open(queue_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o664)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        elif msvcrt is not None:
            try:
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            except OSError:
                pass
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
            elif msvcrt is not None:
                try:
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
    finally:
        os.close(fd)


def _cross_fs_move(src: Path, dst: Path) -> None:
    """Move across filesystems by copying to temp in destination dir, fsyncing, and renaming."""
    temp_dst: Path | None = None
    try:
        fd, temp_path_str = tempfile.mkstemp(prefix=f".{dst.name}.tmp-", dir=dst.parent)
        temp_dst = Path(temp_path_str)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o664)
            else:
                os.chmod(temp_dst, 0o664)
        except OSError:
            pass
        with os.fdopen(fd, "wb", closefd=True) as dst_f:
            with src.open("rb") as src_f:
                while True:
                    chunk = src_f.read(64 * 1024)
                    if not chunk:
                        break
                    dst_f.write(chunk)
            dst_f.flush()
            os.fsync(dst_f.fileno())
        os.replace(temp_dst, dst)
        temp_dst = None
        src.unlink()
    finally:
        if temp_dst is not None and temp_dst.exists():
            try:
                temp_dst.unlink()
            except OSError:
                pass


def _find_collision_free_path(dest_dir: Path, rel_path: Path) -> Path:
    target = dest_dir / rel_path.name
    if not target.exists():
        return target
    stem = rel_path.stem
    suffix = rel_path.suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _load_state(state_file: Path) -> dict[str, dict[str, int]]:
    if not state_file.exists():
        return {}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_state(state_file: Path, state: dict[str, dict[str, int]]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True, mode=0o775)
    encoded = (json.dumps(state, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=f".{state_file.name}.", dir=state_file.parent)
    try:
        os.write(fd, encoded)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, state_file)


def _is_path_escape(candidate: Path, root: Path) -> bool:
    try:
        cand_res = candidate.resolve()
        root_res = root.resolve()
        cand_res.relative_to(root_res)
        if ".." in candidate.parts:
            return True
        return False
    except (ValueError, RuntimeError):
        return True


def scan_once(
    root: Path,
    queue: Path,
    now_ns: int,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    state_file: Path | None = None,
) -> list[IngestResult]:
    """Perform a single bounded scan of .incoming and promote stable media."""
    root = Path(root)
    queue = Path(queue)
    incoming = root / ".incoming"
    if not incoming.exists():
        return []

    if state_file is None:
        state_file = root / ".ingest_state.json"
    else:
        state_file = Path(state_file)

    state = _load_state(state_file)

    entries: list[Path] = []

    def _collect(curr: Path) -> None:
        try:
            with os.scandir(curr) as it:
                items = sorted(list(it), key=lambda e: e.name)
        except OSError:
            return
        for item in items:
            p = Path(item.path)
            if state_file and p.resolve() == state_file.resolve():
                continue
            entries.append(p)
            if item.is_dir(follow_symlinks=False):
                _collect(p)

    _collect(incoming)

    results: list[IngestResult] = []

    for entry in entries:
        if len(results) >= max_candidates:
            break

        source_posix = entry.as_posix()

        try:
            st = entry.lstat()
        except OSError:
            results.append(
                IngestResult(
                    status="failed",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="STAT_FAILED",
                )
            )
            continue

        if stat.S_ISLNK(st.st_mode):
            results.append(
                IngestResult(
                    status="ignored",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="SYMLINK_FORBIDDEN",
                )
            )
            continue

        if _is_path_escape(entry, root):
            results.append(
                IngestResult(
                    status="failed",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="PATH_ESCAPE",
                )
            )
            continue

        if stat.S_ISDIR(st.st_mode):
            results.append(
                IngestResult(
                    status="ignored",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="IS_DIRECTORY",
                )
            )
            continue

        if entry.name.startswith("."):
            results.append(
                IngestResult(
                    status="ignored",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="HIDDEN_FILE",
                )
            )
            continue

        if entry.name.endswith(".part") or entry.suffix.lower() == ".part":
            results.append(
                IngestResult(
                    status="ignored",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="PARTIAL_FILE",
                )
            )
            continue

        if entry.suffix.lower() not in SUPPORTED_EXTENSIONS:
            results.append(
                IngestResult(
                    status="ignored",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="UNSUPPORTED_EXTENSION",
                )
            )
            continue

        size = st.st_size
        if size == 0:
            results.append(
                IngestResult(
                    status="deferred",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="ZERO_SIZE",
                )
            )
            continue

        try:
            free_space = shutil.disk_usage(root).free
        except OSError:
            free_space = 0
        if size > free_space:
            results.append(
                IngestResult(
                    status="failed",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="INSUFFICIENT_SPACE",
                )
            )
            continue

        rel_key = entry.relative_to(incoming).as_posix()
        obs = state.get(rel_key)

        if obs is None:
            state[rel_key] = {"size": size, "first_seen_ns": now_ns, "last_seen_ns": now_ns}
            results.append(
                IngestResult(
                    status="deferred",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="STABILITY_WAIT",
                )
            )
            continue

        if obs.get("size") != size:
            state[rel_key] = {"size": size, "first_seen_ns": now_ns, "last_seen_ns": now_ns}
            results.append(
                IngestResult(
                    status="deferred",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="SIZE_CHANGED",
                )
            )
            continue

        elapsed = now_ns - obs["first_seen_ns"]
        if elapsed < STABLE_DURATION_NS:
            obs["last_seen_ns"] = now_ns
            results.append(
                IngestResult(
                    status="deferred",
                    source_path=source_posix,
                    destination_path=None,
                    reason_code="STABILITY_WAIT",
                )
            )
            continue

        rel_path = entry.relative_to(incoming)
        dest_dir = root / "Internal" / rel_path.parent
        dest_dir.mkdir(parents=True, exist_ok=True, mode=0o775)
        try:
            os.chmod(dest_dir, 0o775)
        except OSError:
            pass

        target = _find_collision_free_path(dest_dir, rel_path)

        try:
            os.replace(entry, target)
        except OSError as exc:
            if exc.errno == errno.EXDEV:
                _cross_fs_move(entry, target)
            else:
                raise

        try:
            os.chmod(target, 0o664)
        except OSError:
            pass

        _fsync_file(target)
        _fsync_dir(dest_dir)

        _append_queue(queue, dest_dir, now_ns)

        if rel_key in state:
            del state[rel_key]

        results.append(
            IngestResult(
                status="accepted",
                source_path=source_posix,
                destination_path=target.as_posix(),
                reason_code=None,
            )
        )

    for k in list(state.keys()):
        if not (incoming / k).exists():
            del state[k]

    _save_state(state_file, state)

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RPi-DJ bounded media ingestion service")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Music root directory")
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE, help="Refresh queue path")
    parser.add_argument("--scan-once", action="store_true", help="Perform a single bounded scan and exit")
    parser.add_argument("--state-file", type=Path, default=None, help="Optional path to state file")
    parser.add_argument("--max-candidates", type=int, default=DEFAULT_MAX_CANDIDATES, help="Max candidates per scan")

    args = parser.parse_args(argv)

    if not args.scan_once:
        parser.error("--scan-once is required in this revision")

    try:
        now_ns = time.monotonic_ns()
        scan_once(
            root=args.root,
            queue=args.queue,
            now_ns=now_ns,
            max_candidates=args.max_candidates,
            state_file=args.state_file,
        )
        return 0
    except Exception as exc:
        sys.stderr.write(f"media_ingest error: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())