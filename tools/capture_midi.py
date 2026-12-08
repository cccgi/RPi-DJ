#!/usr/bin/env python3
"""Capture a bounded, byte-exact FLX10 MIDI input observation.

This utility is intentionally one-way: it resolves a locked device, invokes
``amidi`` only with receive/dump arguments, and writes observed bytes.  It
does not initialise, configure, or otherwise communicate with a controller.
All side effects are supplied as adapters so the capture logic is testable
without ALSA, MIDI, or USB hardware.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import selectors
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

import contracts
import resolve_device


DURATION_S = 60
PROCESS_TIMEOUT_S = 62
MAX_CAPTURE_BYTES = 1024 * 1024


class CaptureError(ValueError):
    """Unsafe or malformed capture input."""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _atomic_bytes(path: Path, content: bytes) -> None:
    """Atomically write a regular file under an existing non-symlink parent."""
    if path.exists() and path.is_symlink():
        raise CaptureError(f"output is a symlink: {path}")
    if path.parent.is_symlink() or not path.parent.is_dir():
        raise CaptureError(f"unsafe output directory: {path.parent}")
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary: Path | None = Path(name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _regular_file(path: Path) -> bytes:
    try:
        mode = path.lstat().st_mode
        if not stat.S_ISREG(mode):
            raise CaptureError(f"not a regular file: {path}")
        data = path.read_bytes()
    except OSError as exc:
        raise CaptureError(f"cannot read {path}: {exc}") from exc
    if len(data) > MAX_CAPTURE_BYTES:
        raise CaptureError(f"file exceeds {MAX_CAPTURE_BYTES} bytes: {path}")
    return data


def _validate_action_log(path: Path) -> tuple[bytes, dict[str, Any]]:
    raw = _regular_file(path)
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CaptureError(f"invalid action log: {exc}") from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get("operator"), str) or not parsed["operator"]:
        raise CaptureError("action log requires a non-empty operator")
    actions = parsed.get("actions")
    if not isinstance(actions, list):
        raise CaptureError("action log requires actions list")
    for action in actions:
        if not isinstance(action, dict) or not isinstance(action.get("monotonic_ns"), int):
            raise CaptureError("action log has invalid monotonic_ns")
        if not isinstance(action.get("control"), str) or not isinstance(action.get("action"), str):
            raise CaptureError("action log has invalid action fields")
    return raw, parsed


def _safe_resolve(lock: Mapping[str, Any], root: str | os.PathLike[str], runner: Callable[..., Any]) -> Mapping[str, Any]:
    return resolve_device.resolve(lock, root, runner)


def _default_capture(argv: list[str], timeout: int, on_chunk: Callable[[bytes], None]) -> tuple[int, bytes]:
    """Run a read-only amidi dump and stream bytes to the supplied sink."""
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, shell=False, close_fds=True)
    assert process.stdout is not None
    assert process.stderr is not None
    stderr_parts: list[bytes] = []
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
    deadline = time.monotonic() + timeout
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(argv, timeout)
            for key, _ in selector.select(remaining):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                elif key.data == "stdout":
                    on_chunk(chunk)
                elif sum(map(len, stderr_parts)) < MAX_CAPTURE_BYTES:
                    stderr_parts.append(chunk[:MAX_CAPTURE_BYTES - sum(map(len, stderr_parts))])
        process.wait(timeout=max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        return 124, b"".join(stderr_parts)
    finally:
        selector.close()
    return process.returncode, b"".join(stderr_parts)


def _blocked(run_id: str, identity: str | None, reason: str, artifacts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"schema_version": 1, "kind": "midi", "run_id": run_id, "status": "blocked",
            "reason_codes": [reason], "identity_sha256": identity,
            "artifacts": artifacts or [], "data": None}


def capture(lock: Mapping[str, Any], root: str | os.PathLike[str], *, run_id: str,
            resolve_runner: Callable[..., Any], capture_runner: Callable[..., Any],
            monotonic_ns: Callable[[], int] = time.monotonic_ns,
            action_log: Path | None = None) -> tuple[dict[str, Any], bytes, bytes | None]:
    """Perform one bounded read-only capture; return report, raw bytes, action bytes.

    ``capture_runner`` receives ``(argv, timeout, on_chunk)``.  Its argv is
    fixed to ``amidi --dump -p DEVICE``; callers cannot request output modes.
    """
    identity: str | None = None
    action_bytes: bytes | None = None
    try:
        if str(uuid.UUID(run_id)) != run_id:
            raise CaptureError("run id must be a canonical lowercase UUID")
        resolved = _safe_resolve(lock, root, resolve_runner)
        identity = resolved.get("identity_sha256") if isinstance(resolved, Mapping) else None
        if not isinstance(resolved, Mapping) or resolved.get("status") != "pass":
            return _blocked(run_id, identity, "DEVICE_RESOLUTION_BLOCKED"), b"", None
        data = resolved.get("data")
        ports = data.get("midi_ports") if isinstance(data, Mapping) else None
        if not isinstance(ports, list) or not all(isinstance(port, str) and port.startswith("/dev/snd/midiC") for port in ports):
            return _blocked(run_id, identity, "MIDI_PORT_UNAVAILABLE"), b"", None
        unique = sorted(set(ports))
        if len(unique) != 1:
            return _blocked(run_id, identity, "MIDI_PORT_AMBIGUOUS"), b"", None
        if action_log is not None:
            action_bytes, _ = _validate_action_log(action_log)
    except (CaptureError, ValueError, OSError):
        return _blocked(run_id, identity, "INPUT_INVALID"), b"", None

    chunks: list[bytes] = []
    timestamps: list[int] = []
    total = 0
    overflow = False

    def receive(chunk: bytes) -> None:
        nonlocal total, overflow
        value = bytes(chunk)
        timestamps.append(monotonic_ns())
        total += len(value)
        if total > MAX_CAPTURE_BYTES:
            overflow = True
            return
        chunks.append(value)

    # --dump makes amidi write received bytes to stdout; no -S/--send exists.
    argv = ["amidi", "--dump", "-p", unique[0]]
    try:
        result = capture_runner(argv, PROCESS_TIMEOUT_S, receive)
        code, diagnostic = result if isinstance(result, tuple) and len(result) == 2 else (1, b"invalid capture runner result")
        raw = b"".join(chunks)
        # Re-resolve after capture.  A same path with a changed devnum is blocked.
        after = _safe_resolve(lock, root, resolve_runner)
        changed = not isinstance(after, Mapping) or after.get("status") != "pass" or after.get("identity_sha256") != identity
        if changed:
            return _blocked(run_id, identity, "DEVICE_CHANGED"), raw, action_bytes
        if overflow:
            return _blocked(run_id, identity, "MIDI_CAPTURE_TOO_LARGE"), raw, action_bytes
        if code == 124:
            return _blocked(run_id, identity, "MIDI_CAPTURE_TIMEOUT"), raw, action_bytes
        if code != 0:
            text = bytes(diagnostic).lower()
            reason = "MIDI_PORT_BUSY" if b"busy" in text else "MIDI_CAPTURE_FAILED"
            return _blocked(run_id, identity, reason), raw, action_bytes
        if not raw:
            return _blocked(run_id, identity, "NO_MIDI_EVENTS"), raw, action_bytes
    except (OSError, subprocess.TimeoutExpired):
        return _blocked(run_id, identity, "MIDI_PORT_UNAVAILABLE"), b"".join(chunks), action_bytes

    # Timestamp data deliberately remains observational: chunks are never parsed.
    event_count = len(chunks)
    report = {"schema_version": 1, "kind": "midi", "run_id": run_id, "status": "pass",
              "reason_codes": [], "identity_sha256": identity, "artifacts": [],
              "data": {"port": unique[0], "duration_s": DURATION_S, "events_artifact": "",
                       "event_count": event_count, "operator_action_log": None},
              # Private until main serializes a separate evidence artifact; it
              # is never part of the public contract's data schema.
              "_chunk_timestamps_ns": timestamps}
    return report, b"".join(chunks), action_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--action-log")
    parser.add_argument("--root", default="/", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    output = Path(args.out_dir)
    try:
        if output.exists() and output.is_symlink():
            raise CaptureError("output directory is a symlink")
        output.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = contracts.read_json(args.lock)
        action = Path(args.action_log) if args.action_log else None
        report, raw, action_bytes = capture(lock, args.root, run_id=args.run_id,
                                            resolve_runner=resolve_device._default_runner,
                                            capture_runner=_default_capture, action_log=action)
        raw_path = output / "midi-events.raw"
        _atomic_bytes(raw_path, raw)
        artifacts = [{"path": str(raw_path.resolve()), "sha256": _sha256_bytes(raw), "bytes": len(raw)}]
        timestamps = report.pop("_chunk_timestamps_ns", [])
        timestamp_path = output / "midi-chunks.json"
        timestamp_bytes = (json.dumps({"monotonic_ns": timestamps}, separators=(",", ":")) + "\n").encode()
        _atomic_bytes(timestamp_path, timestamp_bytes)
        artifacts.append({"path": str(timestamp_path.resolve()), "sha256": _sha256_bytes(timestamp_bytes),
                          "bytes": len(timestamp_bytes)})
        if action_bytes is not None and action is not None:
            artifacts.append({"path": str(action.resolve()), "sha256": _sha256_bytes(action_bytes), "bytes": len(action_bytes)})
        report["artifacts"] = artifacts
        if report["status"] == "pass":
            report["data"]["events_artifact"] = str(raw_path.resolve())
            report["data"]["operator_action_log"] = str(action.resolve()) if action else None
        contracts.validate("midi", report, args.schema)
        _atomic_bytes(output / "midi.json", (json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode())
        print(json.dumps({"status": report["status"], "reason_codes": report["reason_codes"]}, separators=(",", ":")))
        return {"pass": 0, "blocked": 3, "fail": 4}[report["status"]]
    except (CaptureError, contracts.ContractError, OSError, ValueError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, separators=(",", ":")), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
