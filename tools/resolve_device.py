#!/usr/bin/env python3
"""Resolve the live ALSA/MIDI endpoints belonging to a locked USB device.

The resolver is deliberately read-only.  ``root`` names a filesystem root
containing ``sys`` and ``proc`` directories; using a temporary root makes the
enumerator testable without access to host devices.  Runtime ALSA indices are
reported as observations and are never used as persistent identity.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

import contracts


MAX_FILE_BYTES = 1024 * 1024
_HEX4 = re.compile(r"^[0-9a-f]{4}$")
_CARD_ID = re.compile(r"^\s*([0-9]+) \[([^]]+)\]:")
_PCM = re.compile(r"^pcmC([0-9]+)D([0-9]+)p$")
_MIDI = re.compile(r"^midiC([0-9]+)D([0-9]+)$")


class ResolveError(ValueError):
    """Invalid or unsafe resolver input."""


class ResolveReport(dict):
    """Report envelope carrying private raw observations for CLI output."""

    def __init__(self, *args: Any, raw: bytes, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.raw = raw


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _decode(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return "" if value is None else str(value)


def _read(path: Path) -> bytes:
    """Read a bounded regular sysfs/procfs file, rejecting symlink files."""
    if path.is_symlink():
        raise OSError(f"symlink file rejected: {path}")
    info = path.stat()
    if not path.is_file() or info.st_size > MAX_FILE_BYTES:
        raise OSError(f"not a bounded regular file: {path}")
    return path.read_bytes()


def _run(runner: Callable[..., Any], argv: list[str]) -> tuple[int, bytes, bytes]:
    """Call an injected runner without a shell; accept subprocess-like results."""
    try:
        result = runner(argv, timeout=5, max_output_bytes=MAX_FILE_BYTES)
    except TypeError:
        # Small test doubles commonly expose only runner(argv).
        result = runner(argv)
    if isinstance(result, tuple) and len(result) == 3:
        code, stdout, stderr = result
    else:
        code = getattr(result, "returncode", 1)
        stdout = getattr(result, "stdout", b"")
        stderr = getattr(result, "stderr", b"")
    stdout_b, stderr_b = (stdout.encode() if isinstance(stdout, str) else bytes(stdout),
                          stderr.encode() if isinstance(stderr, str) else bytes(stderr))
    if len(stdout_b) + len(stderr_b) > MAX_FILE_BYTES:
        raise ResolveError("runner output exceeds limit")
    return int(code), stdout_b, stderr_b


def _default_runner(argv: list[str], *, timeout: int, max_output_bytes: int) -> subprocess.CompletedProcess:
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout, check=False,
                          shell=False, close_fds=True)


def _beneath(root: Path, target: Path) -> bool:
    try:
        target.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, ValueError):
        return False


def _usb_ancestor(sysroot: Path, endpoint: Path) -> Path | None:
    """Follow sysfs parent links to the nearest USB device directory."""
    try:
        current = endpoint.resolve(strict=True)
    except OSError:
        return None
    if not _beneath(sysroot, current):
        return None
    seen: set[Path] = set()
    while current != sysroot and current not in seen:
        seen.add(current)
        vid = current / "idVendor"
        pid = current / "idProduct"
        if vid.is_file() and pid.is_file():
            return current
        current = current.parent
    return None


def _usb_device_paths(sysroot: Path, cards: list[tuple[int, str, Path]]) -> set[Path]:
    """Find USB device directories via class endpoints and the USB bus index."""
    found = {usb for _, _, endpoint in cards
             if (usb := _usb_ancestor(sysroot, endpoint)) is not None}
    bus_devices = sysroot / "bus" / "usb" / "devices"
    if bus_devices.is_dir():
        for entry in bus_devices.iterdir():
            try:
                resolved = entry.resolve(strict=True)
            except OSError:
                continue
            if _beneath(sysroot, resolved) and (resolved / "idVendor").is_file() \
                    and (resolved / "idProduct").is_file():
                found.add(resolved)
    return found


def _read_text(path: Path) -> str:
    return _read(path).decode("ascii", "strict").strip()


def _enumerate_cards(root: Path) -> list[tuple[int, str, Path]]:
    """Return card index, kernel card id and its resolved sysfs endpoint."""
    sysroot = root / "sys"
    cards: list[tuple[int, str, Path]] = []
    class_sound = sysroot / "class" / "sound"
    if not class_sound.is_dir():
        return cards
    for item in sorted(class_sound.iterdir(), key=lambda p: p.name):
        if not re.fullmatch(r"card[0-9]+", item.name):
            continue
        match = re.fullmatch(r"card([0-9]+)", item.name)
        assert match
        index = int(match.group(1))
        try:
            endpoint = (item / "device").resolve(strict=True)
            if not _beneath(sysroot, endpoint):
                continue
        except OSError:
            continue
        proc_cards = root / "proc" / "asound" / "cards"
        try:
            lines = _read(proc_cards).decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        ids = []
        for line in lines:
            parsed = _CARD_ID.match(line)
            if parsed and int(parsed.group(1)) == index:
                ids.append(parsed.group(2).strip())
        if len(ids) == 1:
            cards.append((index, ids[0], endpoint))
    return cards


def _lock_identity(lock: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    if not isinstance(lock, Mapping) or lock.get("status") != "pass":
        raise ResolveError("device lock is not passing")
    data = lock.get("data")
    if not isinstance(data, dict):
        raise ResolveError("device lock data is missing")
    vid, pid = data.get("vid"), data.get("pid")
    if not isinstance(vid, str) or not _HEX4.fullmatch(vid) or not isinstance(pid, str) or not _HEX4.fullmatch(pid):
        raise ResolveError("device lock VID/PID malformed")
    serial = data.get("serial")
    physical = data.get("physical_usb_path")
    if serial is None and (not isinstance(physical, str) or not physical):
        raise ResolveError("device lock requires a physical path when serial is absent")
    if serial is not None and (not isinstance(serial, str) or not serial):
        raise ResolveError("device lock serial malformed")
    if not isinstance(physical, str) or not physical.startswith("/"):
        raise ResolveError("device lock physical USB path malformed")
    return data, _canonical_hash(lock)


def _raw_snapshot(root: Path) -> bytes:
    """Create deterministic descriptor evidence from observed USB/card/PCM/MIDI data."""
    sysroot = root / "sys"
    cards = _enumerate_cards(root)
    data: dict[str, Any] = {"cards": [], "pcm_nodes": [], "midi_nodes": []}
    for index, card_id, endpoint in sorted(cards, key=lambda value: value[0]):
        usb = _usb_ancestor(sysroot, endpoint)
        usb_data = None
        if usb is not None:
            fields = {}
            for field in ("idVendor", "idProduct", "serial", "busnum", "devnum"):
                try:
                    fields[field] = _read_text(usb / field)
                except (OSError, UnicodeError):
                    fields[field] = None
            usb_data = {"path": "/" + usb.relative_to(sysroot).as_posix(), **fields}
        data["cards"].append({"index": index, "id": card_id,
                              "sysfs": "/" + endpoint.relative_to(sysroot).as_posix(),
                              "usb": usb_data})
    for kind, pattern in (("pcm", _PCM), ("midi", _MIDI)):
        directory = sysroot / "class" / "sound"
        if directory.is_dir():
            for entry in sorted(directory.iterdir(), key=lambda p: p.name):
                match = pattern.fullmatch(entry.name)
                if not match:
                    continue
                try:
                    resolved = (entry / "device").resolve(strict=True)
                    if not _beneath(sysroot, resolved):
                        continue
                except OSError:
                    continue
                data["pcm_nodes" if kind == "pcm" else "midi_nodes"].append(
                    {"name": entry.name, "card": int(match.group(1)),
                     "device": int(match.group(2)),
                     "sysfs": "/" + resolved.relative_to(sysroot).as_posix()})
    return (json.dumps(data, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _report(run_id: str, identity_sha256: str | None, status: str,
            reason_codes: list[str], data: dict[str, Any] | None, raw: bytes) -> ResolveReport:
    return ResolveReport({"schema_version": 1, "kind": "device", "run_id": run_id,
                          "status": status, "reason_codes": reason_codes,
                          "identity_sha256": identity_sha256, "artifacts": [], "data": data}, raw=raw)


def resolve(lock: Mapping[str, Any], root: os.PathLike[str] | str,
            runner: Callable[..., Any]) -> ResolveReport:
    """Resolve one exact locked USB instance to one PCM and same-device MIDI ports.

    ``root`` is a fakeable root containing /sys and /proc. ``runner`` is used
    only for read-only ``aplay -l`` and ``amidi -l`` enumeration.
    """
    run_id = str(uuid.uuid4())
    identity_sha: str | None = None
    empty = b'{"cards":[],"midi_nodes":[],"pcm_nodes":[]}\n'
    try:
        lock_data, identity_sha = _lock_identity(lock)
    except ResolveError:
        return _report(run_id, None, "blocked", ["DEVICE_LOCK_INVALID"], None, empty)

    base = Path(root)
    if base.is_symlink() or not base.is_dir():
        return _report(run_id, identity_sha, "blocked", ["SYSFS_UNAVAILABLE"], None, empty)
    try:
        before = _raw_snapshot(base)
    except (OSError, ValueError, UnicodeError):
        return _report(run_id, identity_sha, "blocked", ["SYSFS_UNAVAILABLE"], None, empty)

    raw_commands: list[dict[str, Any]] = []
    for argv in (["aplay", "-l"], ["amidi", "-l"]):
        try:
            code, stdout, stderr = _run(runner, list(argv))
            raw_commands.append({"argv": argv, "exit_code": code,
                                 "stdout": stdout.decode("utf-8", "replace"),
                                 "stderr": stderr.decode("utf-8", "replace")})
        except (OSError, ResolveError, subprocess.TimeoutExpired):
            raw_commands.append({"argv": argv, "exit_code": None, "stdout": "", "stderr": "COMMAND_UNAVAILABLE"})
    try:
        snapshot = json.loads(before)
        snapshot["commands"] = raw_commands
        raw = (json.dumps(snapshot, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False) + "\n").encode("utf-8")
    except (json.JSONDecodeError, TypeError):
        raw = before

    # Preserve the pre-command observation as the baseline.  A device that
    # disappears or is re-enumerated while command output is collected must
    # not be silently treated as a fresh initial state.
    try:
        if _raw_snapshot(base) != before:
            return _report(run_id, identity_sha, "blocked", ["DEVICE_CHANGED"], None, raw)
    except (OSError, ValueError, UnicodeError):
        return _report(run_id, identity_sha, "blocked", ["DEVICE_CHANGED"], None, raw)

    sysroot = base / "sys"
    cards_now = _enumerate_cards(base)
    usb_matches: list[tuple[Path, dict[str, Any]]] = []
    for usb in sorted(_usb_device_paths(sysroot, cards_now), key=lambda path: path.as_posix()):
        try:
            vid = _read_text(usb / "idVendor").lower()
            pid = _read_text(usb / "idProduct").lower()
            physical = "/" + usb.relative_to(sysroot).as_posix()
            serial_path = usb / "serial"
            serial = _read_text(serial_path) if serial_path.exists() else None
        except (OSError, UnicodeError, ValueError):
            continue
        if vid != lock_data["vid"] or pid != lock_data["pid"]:
            continue
        if lock_data.get("serial") is not None:
            if serial != lock_data["serial"]:
                continue
        elif physical != lock_data["physical_usb_path"]:
            continue
        if lock_data.get("serial") is None and physical != lock_data["physical_usb_path"]:
            continue
        bus = _read_text(usb / "busnum") if (usb / "busnum").exists() else None
        dev = _read_text(usb / "devnum") if (usb / "devnum").exists() else None
        usb_matches.append((usb, {"vid": vid, "pid": pid,
                                  "serial": serial, "physical": physical,
                                  "busnum": bus, "devnum": dev}))
    # A single USB enclosure may expose multiple ALSA cards; identity itself
    # must still resolve exactly once before endpoint selection.
    unique_usb = {entry[0] for entry in usb_matches}
    if not unique_usb:
        try:
            if _raw_snapshot(base) != before:
                return _report(run_id, identity_sha, "blocked", ["DEVICE_CHANGED"], None, raw)
        except (OSError, ValueError, UnicodeError):
            return _report(run_id, identity_sha, "blocked", ["DEVICE_CHANGED"], None, raw)
        return _report(run_id, identity_sha, "blocked", ["DEVICE_NOT_FOUND"], None, raw)
    if len(unique_usb) != 1:
        return _report(run_id, identity_sha, "blocked", ["DEVICE_AMBIGUOUS"], None, raw)
    usb = next(iter(unique_usb))
    if lock_data.get("serial") is not None and usb_matches[0][1]["physical"] != lock_data["physical_usb_path"]:
        return _report(run_id, identity_sha, "blocked", ["DEVICE_NOT_FOUND"], None, raw)
    matching_cards = [card for card in cards_now
                      if _usb_ancestor(sysroot, card[2]) == usb]
    if not matching_cards:
        return _report(run_id, identity_sha, "blocked", ["PCM_UNAVAILABLE"], None, raw)

    pcm_candidates: list[tuple[int, int]] = []
    pcm_dir = sysroot / "class" / "sound"
    if pcm_dir.is_dir():
        for entry in sorted(pcm_dir.iterdir(), key=lambda path: path.name):
            match = _PCM.fullmatch(entry.name)
            if not match:
                continue
            try:
                endpoint = (entry / "device").resolve(strict=True)
                if not _beneath(sysroot, endpoint):
                    continue
            except OSError:
                continue
            if _usb_ancestor(sysroot, endpoint) == usb:
                pcm_candidates.append((int(match.group(1)), int(match.group(2))))
    if not pcm_candidates:
        return _report(run_id, identity_sha, "blocked", ["PCM_UNAVAILABLE"], None, raw)
    if len(set(pcm_candidates)) != 1:
        return _report(run_id, identity_sha, "blocked", ["AMBIGUOUS_PCM"], None, raw)
    card_index, pcm_device = pcm_candidates[0]
    card_ids = [card_id for index, card_id, _ in matching_cards if index == card_index]
    if len(card_ids) != 1:
        return _report(run_id, identity_sha, "blocked", ["PCM_UNAVAILABLE"], None, raw)

    midi_ports: list[str] = []
    if pcm_dir.is_dir():
        for entry in sorted(pcm_dir.iterdir(), key=lambda path: path.name):
            match = _MIDI.fullmatch(entry.name)
            if not match or int(match.group(1)) != card_index:
                continue
            try:
                endpoint = (entry / "device").resolve(strict=True)
                if _beneath(sysroot, endpoint) and _usb_ancestor(sysroot, endpoint) == usb:
                    midi_ports.append(f"/dev/snd/{entry.name}")
            except OSError:
                continue

    # Re-enumerate and compare the kernel incarnation after resolving endpoints.
    # Re-read exact fields independently; matching same path alone cannot
    # accept a replug.  Compare against the baseline captured before commands.
    try:
        after = _raw_snapshot(base)
        final_usb = _usb_ancestor(sysroot, next(iter(unique_usb)))
        final_values = {
            "vid": _read_text(usb / "idVendor").lower(),
            "pid": _read_text(usb / "idProduct").lower(),
            "serial": _read_text(usb / "serial") if (usb / "serial").exists() else None,
            "busnum": _read_text(usb / "busnum"),
            "devnum": _read_text(usb / "devnum"),
        }
        first_values = next(info for path, info in usb_matches if path == usb)
        same_identity = (after == before and usb.exists() and final_usb == usb
                         and final_values["vid"] == first_values["vid"]
                         and final_values["pid"] == first_values["pid"]
                         and final_values["serial"] == first_values["serial"]
                         and final_values["busnum"] == first_values["busnum"]
                         and final_values["devnum"] == first_values["devnum"])
    except (OSError, StopIteration, ValueError):
        same_identity = False
    if not same_identity:
        return _report(run_id, identity_sha, "blocked", ["DEVICE_CHANGED"], None, raw)

    # Keep report identity tied to the selected USB path.  Loop-local values
    # above may describe a later, unrelated USB candidate.
    selected_values = next(info for path, info in usb_matches if path == usb)
    selected_physical = selected_values["physical"]
    selected_bus = selected_values["busnum"]
    selected_dev = selected_values["devnum"]
    instance = f"{selected_physical}:{selected_bus}:{selected_dev}"
    output = {"usb_sysfs": selected_physical, "usb_instance": instance,
              "card_index": card_index, "card_id": card_ids[0],
              "pcm_device": pcm_device, "midi_ports": sorted(set(midi_ports)),
              "descriptor_sha256": hashlib.sha256(raw).hexdigest()}
    return _report(run_id, identity_sha, "pass", [], output, raw)


def _atomic_write(path: Path, payload: bytes) -> None:
    if path.exists() and path.is_symlink():
        raise ResolveError("output path is a symlink")
    if not path.parent.is_dir() or path.parent.is_symlink():
        raise ResolveError("output parent must be a real existing directory")
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--root", default="/", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        parsed_id = str(uuid.UUID(args.run_id))
        if parsed_id != args.run_id:
            raise ResolveError("run id must be canonical lowercase UUID")
        lock = contracts.read_json(args.lock)
        report = resolve(lock, args.root, _default_runner)
        report["run_id"] = parsed_id
        out = Path(args.out)
        raw_dir = out.parent / "raw"
        raw_dir.mkdir(mode=0o700, exist_ok=True)
        if raw_dir.is_symlink():
            raise ResolveError("raw evidence directory is a symlink")
        raw_path = raw_dir / "device-descriptor.json"
        _atomic_write(raw_path, report.raw)
        report["artifacts"] = [{"path": str(raw_path.resolve()),
                                "sha256": hashlib.sha256(report.raw).hexdigest(),
                                "bytes": len(report.raw)}]
        contracts.validate("device", report, args.schema)
        encoded = (json.dumps(report, sort_keys=True, separators=(",", ":"),
                              ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        _atomic_write(out, encoded)
        print(json.dumps({"status": report["status"], "reason_codes": report["reason_codes"]},
                         separators=(",", ":")))
        return {"pass": 0, "blocked": 3, "fail": 4}[report["status"]]
    except (contracts.ContractError, ResolveError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, separators=(",", ":")), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
