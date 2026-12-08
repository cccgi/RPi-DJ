#!/usr/bin/env python3
"""Strict, staged installer for the RPi-DJ appliance.

This module deliberately has no package-manager, service-manager, shell, or
account-management integration.  It is safe to exercise against a temporary
filesystem root; a real-root deployment is an explicit orchestrator concern.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable


EXIT_PASS = 0
EXIT_INVALID = 2
EXIT_BLOCKED = 3
EXIT_FAIL = 4
EXIT_INTERNAL = 5


class InstallError(ValueError):
    """An unsafe or incomplete installation request."""


@dataclass(frozen=True)
class Entry:
    source: str
    destination: str
    mode: int
    require_passing_lock: bool = False


# This is intentionally an explicit list.  Do not replace it with discovery.
PHASE1: tuple[Entry, ...] = (
    Entry("spec/contracts.json", "/usr/local/share/rpi-dj/contracts.json", 0o644),
    Entry("config/appliance.env", "/etc/rpi-dj/appliance.env", 0o644),
    Entry("inputs/platform-lock.json", "/etc/rpi-dj/platform-lock.json", 0o644, True),
    Entry("tools/contracts.py", "/usr/local/libexec/rpi-dj/contracts.py", 0o755),
    Entry("tools/inventory.py", "/usr/local/libexec/rpi-dj/inventory.py", 0o755),
    Entry("tools/preflight.py", "/usr/local/libexec/rpi-dj/preflight.py", 0o755),
    Entry("tools/library_display.py", "/usr/local/libexec/rpi-dj/library_display.py", 0o755),
    Entry("rootfs/etc/rpi-dj/sway.conf", "/etc/rpi-dj/sway.conf", 0o644),
    Entry("rootfs/home/dj/.bash_profile", "/home/dj/.bash_profile", 0o644),
    Entry("rootfs/etc/systemd/system/getty@tty1.service.d/10-rpi-dj.conf",
          "/etc/systemd/system/getty@tty1.service.d/10-rpi-dj.conf", 0o644),
)

PHASE2_EXTRA: tuple[Entry, ...] = (
    Entry("inputs/device-lock.json", "/etc/rpi-dj/device-lock.json", 0o644, True),
    Entry("inputs/route-lock.json", "/etc/rpi-dj/route-lock.json", 0o644, True),
    Entry("inputs/profile-lock.json", "/etc/rpi-dj/profile-lock.json", 0o644, True),
    Entry("inputs/profile-seed/mixxx.cfg", "/usr/local/share/rpi-dj/profile-seed/mixxx.cfg", 0o644),
    Entry("inputs/profile-seed/soundconfig.xml", "/usr/local/share/rpi-dj/profile-seed/soundconfig.xml", 0o644),
    Entry("tools/resolve_device.py", "/usr/local/libexec/rpi-dj/resolve_device.py", 0o755),
    Entry("tools/pcm_caps.py", "/usr/local/libexec/rpi-dj/pcm_caps.py", 0o755),
    Entry("tools/probe_audio.py", "/usr/local/libexec/rpi-dj/probe_audio.py", 0o755),
    Entry("tools/profile.py", "/usr/local/libexec/rpi-dj/profile.py", 0o755),
    Entry("tools/session.py", "/usr/local/libexec/rpi-dj/session.py", 0o755),
    Entry("tools/capture_midi.py", "/usr/local/libexec/rpi-dj/capture_midi.py", 0o755),
    Entry("tools/metrics.py", "/usr/local/libexec/rpi-dj/metrics.py", 0o755),
    Entry("tools/acceptance.py", "/usr/local/libexec/rpi-dj/acceptance.py", 0o755),
)


PHASE3_EXTRA: tuple[Entry, ...] = (
    Entry("spec/browser-smb-contract.json", "/usr/local/share/rpi-dj/browser-smb-contract.json", 0o644),
    Entry("tools/browser_navigation.py", "/usr/local/libexec/rpi-dj/browser_navigation.py", 0o755),
    Entry("tools/media_ingest.py", "/usr/local/libexec/rpi-dj/media_ingest.py", 0o755),
    Entry("tools/media_mount.py", "/usr/local/libexec/rpi-dj/media_mount.py", 0o755),
    Entry("rootfs/etc/systemd/system/rpi-dj-media-ingest.service", "/etc/systemd/system/rpi-dj-media-ingest.service", 0o644),
    Entry("rootfs/etc/systemd/system/rpi-dj-media-ingest.path", "/etc/systemd/system/rpi-dj-media-ingest.path", 0o644),
    Entry("rootfs/etc/samba/smb.conf", "/etc/samba/smb.conf", 0o644),
    Entry("controllers/flx10/Pioneer-DDJ-FLX10.midi.xml", "/usr/local/share/mixxx/controllers/Pioneer-DDJ-FLX10.midi.xml", 0o644),
    Entry("controllers/flx10/Pioneer-DDJ-FLX10-script.js", "/usr/local/share/mixxx/controllers/Pioneer-DDJ-FLX10-script.js", 0o644),
    Entry("patches/mixxx/0001-rpi-dj-portrait-browser.patch", "/usr/local/share/rpi-dj/patches/0001-rpi-dj-portrait-browser.patch", 0o644),
    Entry("inputs/mixxx-browser-source-lock.json", "/etc/rpi-dj/mixxx-browser-source-lock.json", 0o644, False),
)


def manifest(phase: int) -> tuple[Entry, ...]:
    if phase == 1:
        return PHASE1
    if phase == 2:
        return PHASE1 + PHASE2_EXTRA
    if phase == 3:
        return PHASE1 + PHASE2_EXTRA + PHASE3_EXTRA
    raise InstallError("phase must be 1, 2, or 3")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_no_symlink(path: Path, *, include_leaf: bool = True) -> None:
    """Reject an extant symlink in a path, including all existing parents."""
    current = path if include_leaf else path.parent
    chain: list[Path] = []
    while True:
        chain.append(current)
        if current.parent == current:
            break
        current = current.parent
    for item in reversed(chain):
        if item.exists() or item.is_symlink():
            if item.is_symlink():
                raise InstallError(f"SYMLINK_PATH:{item}")


def _safe_source(source_root: Path, relative: str) -> Path:
    if not source_root.is_absolute() or source_root.is_symlink() or not source_root.is_dir():
        raise InstallError("UNSAFE_SOURCE_ROOT")
    _assert_no_symlink(source_root)
    rel = PurePosixPath(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise InstallError(f"UNSAFE_SOURCE_PATH:{relative}")
    candidate = source_root.joinpath(*rel.parts)
    _assert_no_symlink(candidate)
    if not candidate.is_file():
        raise InstallError(f"MISSING_ARTIFACT:{relative}")
    return candidate


def _safe_destination(root: Path, destination: str) -> Path:
    if not root.is_absolute() or root.is_symlink():
        raise InstallError("UNSAFE_ROOT")
    rel = PurePosixPath(destination)
    if not rel.is_absolute() or ".." in rel.parts:
        raise InstallError(f"UNSAFE_DESTINATION:{destination}")
    candidate = root.joinpath(*rel.parts[1:])
    _assert_no_symlink(candidate)
    return candidate


def _passing_lock(path: Path) -> bool:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return isinstance(parsed, dict) and parsed.get("status") == "pass"


def validate_manifest(source_root: Path, root: Path, phase: int) -> list[tuple[Entry, Path, Path]]:
    """Validate every source and target before an apply can mutate anything."""
    checked: list[tuple[Entry, Path, Path]] = []
    destinations: set[Path] = set()
    for entry in manifest(phase):
        source = _safe_source(source_root, entry.source)
        destination = _safe_destination(root, entry.destination)
        if destination in destinations:
            raise InstallError(f"DUPLICATE_DESTINATION:{entry.destination}")
        destinations.add(destination)
        if entry.require_passing_lock and not _passing_lock(source):
            raise InstallError(f"LOCK_NOT_PASSING:{entry.source}")
        checked.append((entry, source, destination))
    return checked


def _change(entry: Entry, source: Path, destination: Path) -> dict[str, str]:
    return {"source": str(source), "destination": entry.destination,
            "sha256": sha256_file(source), "mode": f"{entry.mode:04o}"}


def _matches(source: Path, destination: Path, mode: int) -> bool:
    return (destination.is_file() and not destination.is_symlink()
            and sha256_file(source) == sha256_file(destination)
            and (os.name == "nt" or stat.S_IMODE(destination.stat().st_mode) == mode))


def atomic_copy(source: Path, destination: Path, mode: int) -> None:
    """Copy to a same-directory temporary file then atomically replace target."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    _assert_no_symlink(destination)
    fd, temporary_name = tempfile.mkstemp(prefix=".rpi-dj-install-", dir=destination.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as output, source.open("rb") as input_file:
            shutil.copyfileobj(input_file, output)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def _backup_path(backup_root: Path, destination: Path) -> Path:
    return backup_root.joinpath(*PurePosixPath(str(destination).replace("\\", "/")).parts[1:])


def apply_manifest(source_root: Path, root: Path, phase: int,
                   validated: Iterable[tuple[Entry, Path, Path]]) -> list[dict[str, str]]:
    """Apply validated entries and restore the exact prior managed bytes on error."""
    changes = [(entry, source, destination) for entry, source, destination in validated
               if not _matches(source, destination, entry.mode)]
    if not changes:
        return []
    backup_root = root / "var" / "lib" / "rpi-dj" / "backups" / f"install-{uuid.uuid4()}"
    backup_root.mkdir(parents=True, exist_ok=False)
    journal: list[tuple[Path, bool, Path | None]] = []
    try:
        for entry, source, destination in changes:
            existed = destination.exists()
            backup: Path | None = None
            if existed:
                if not destination.is_file() or destination.is_symlink():
                    raise InstallError(f"UNSAFE_EXISTING_DESTINATION:{entry.destination}")
                backup = _backup_path(backup_root, destination)
                atomic_copy(destination, backup, stat.S_IMODE(destination.stat().st_mode))
            journal.append((destination, existed, backup))
            atomic_copy(source, destination, entry.mode)
        (backup_root / "manifest.json").write_text(json.dumps({"phase": phase, "files": [
            {"destination": entry.destination, "sha256": sha256_file(source)}
            for entry, source, _ in changes]}, sort_keys=True), encoding="utf-8")
        return [_change(entry, source, destination) for entry, source, destination in changes]
    except Exception:
        rollback_errors: list[str] = []
        for destination, existed, backup in reversed(journal):
            try:
                if existed and backup is not None:
                    atomic_copy(backup, destination, stat.S_IMODE(backup.stat().st_mode))
                elif destination.exists() and destination.is_file() and not destination.is_symlink():
                    destination.unlink()
            except Exception as rollback_error:  # pragma: no cover - catastrophic filesystem state
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            raise RuntimeError("ROLLBACK_INCOMPLETE:" + "|".join(rollback_errors))
        raise


def _live_root_allowed(root: Path, apply: bool) -> None:
    if root != Path(root.anchor) or not apply:
        return
    if getattr(os, "geteuid", lambda: -1)() != 0:
        raise InstallError("REAL_ROOT_REQUIRES_UID0")
    if os.environ.get("RPI_DJ_ORCHESTRATOR_DEPLOY") != "1":
        raise InstallError("REAL_ROOT_REQUIRES_ORCHESTRATOR")


def _validate_existing_account(root: Path) -> None:
    """A staged root may describe dj, but this installer never creates accounts."""
    passwd = root / "etc" / "passwd"
    if not passwd.exists():
        return
    _assert_no_symlink(passwd)
    if not passwd.is_file():
        raise InstallError("UNSAFE_PASSWD")
    try:
        matches = [line.rstrip("\n").split(":") for line in passwd.read_text(encoding="utf-8").splitlines()
                   if line.startswith("dj:")]
    except (OSError, UnicodeError) as error:
        raise InstallError("UNREADABLE_PASSWD") from error
    if len(matches) > 1:
        raise InstallError("ACCOUNT_CONFLICT")
    if matches and (len(matches[0]) < 7 or matches[0][5] != "/home/dj" or matches[0][6] != "/bin/bash"):
        raise InstallError("ACCOUNT_CONFLICT")


def apply_music_directories(root: Path) -> list[str]:
    music_base = root / "srv" / "rpi-dj-music"
    created = []
    specs = [
        ("Internal", 0o775),
        ("USB", 0o775),
        (".incoming", 0o770),
    ]
    for sub, mode in specs:
        p = music_base / sub
        p.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(p, mode)
        created.append(f"/srv/rpi-dj-music/{sub}")
    return created


def run(phase: int, root: Path, source: Path, apply: bool = False) -> tuple[dict[str, object], int]:
    try:
        root = root.absolute()
        source = source.absolute()
        _live_root_allowed(root, apply)
        _validate_existing_account(root)
        validated = validate_manifest(source, root, phase)
        planned = [(entry, src, dst) for entry, src, dst in validated if not _matches(src, dst, entry.mode)]
        changes = apply_manifest(source, root, phase, validated) if apply else [
            _change(entry, src, dst) for entry, src, dst in planned]
        enabled_units: list[str] = []
        if phase == 3 and apply:
            apply_music_directories(root)
            enabled_units = ["rpi-dj-media-ingest.path", "smbd"]
        return ({"phase": phase, "apply": apply, "changes": changes,
                 "changed_paths": [c["destination"] for c in changes],
                 "enabled_units": enabled_units,
                 "status": "pass", "reason_codes": []}, EXIT_PASS)
    except InstallError as error:
        reason = str(error).split(":", 1)[0]
        return ({"phase": phase, "apply": apply, "changes": [],
                 "changed_paths": [], "enabled_units": [],
                 "status": "blocked", "reason_codes": [reason]}, EXIT_BLOCKED)
    except Exception as error:
        return ({"phase": phase, "apply": apply, "changes": [],
                 "changed_paths": [], "enabled_units": [],
                 "status": "fail", "reason_codes": ["INSTALL_FAILED"], "detail": str(error)}, EXIT_INTERNAL)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("1", "2", "3"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    result, exit_code = run(int(args.phase), args.root, args.source, args.apply)
    print(json.dumps(result, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
