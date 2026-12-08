#!/usr/bin/env python3
"""Read-only, bounded platform inventory for the RPi-DJ appliance.

The public ``collect(root, runner, clock)`` function is intentionally injectable
so its parsers and failure behavior can be exercised without host-device access.
The CLI materializes the returned raw command captures inside its selected
evidence directory and emits the closed inventory report envelope.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import selectors
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable


COMMAND_TIMEOUT_S = 10
MAX_OUTPUT_BYTES = 1024 * 1024
MAX_INPUT_BYTES = 1024 * 1024
_LIVE_ROOT = Path(os.path.sep)
_PLATFORM_INPUTS = frozenset({
    "proc/device-tree/model",
    "proc/meminfo",
    "proc/swaps",
    "etc/os-release",
})


class InventoryReport(dict):
    """Standard report mapping plus private raw captures for CLI materializing."""

    def __init__(self, *args: Any, raw_outputs: list[bytes], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.raw_outputs = raw_outputs


def _decode(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _bounded_runner(argv: list[str], *, timeout: int, max_output_bytes: int) -> subprocess.CompletedProcess:
    """Run without a shell and stop the child if combined output exceeds its cap."""
    process = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        close_fds=True,
    )
    assert process.stdout is not None and process.stderr is not None
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
    chunks: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}
    deadline = time.monotonic() + timeout
    output_exceeded = False
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.wait()
                raise subprocess.TimeoutExpired(argv, timeout)
            for key, _ in selector.select(min(remaining, 0.25)):
                stream = key.fileobj
                block = os.read(stream.fileno(), 65536)
                if not block:
                    selector.unregister(stream)
                    stream.close()
                    continue
                name = key.data
                room = max_output_bytes - sum(len(part) for part in chunks.values())
                if room > 0:
                    chunks[name].extend(block[:room])
                if len(block) > room:
                    output_exceeded = True
                    process.kill()
                    process.wait()
                    # Drain/close streams so the selector cannot retain pipes.
                    for registered in list(selector.get_map().values()):
                        selector.unregister(registered.fileobj)
                        registered.fileobj.close()
                    break
            if output_exceeded:
                break
        returncode = process.wait(timeout=max(0.1, deadline - time.monotonic()))
    finally:
        selector.close()
        if process.poll() is None:
            process.kill()
            process.wait()
        for stream in (process.stdout, process.stderr):
            if not stream.closed:
                stream.close()
    stderr = bytes(chunks["stderr"])
    if output_exceeded:
        stderr = (stderr + b"\nOUTPUT_LIMIT_EXCEEDED").decode("utf-8", "replace").encode("utf-8")
    return subprocess.CompletedProcess(argv, returncode, bytes(chunks["stdout"]), stderr)


def _safe_root(root: os.PathLike[str] | str) -> Path:
    path = Path(root)
    if path.is_symlink():
        raise ValueError("inventory root may not be a symlink")
    if not path.is_dir():
        raise ValueError("inventory root must be an existing directory")
    return path


def _read_bounded_file(path: Path) -> bytes:
    """Read at most one bounded input plus an overflow sentinel byte."""
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError(f"inventory input exceeds {MAX_INPUT_BYTES} bytes: {path}")
    return raw


def _read_root_file(root: Path, relative: str) -> bytes:
    """Read a small file beneath the injected root without traversing symlinks."""
    rel = PurePosixPath(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("unsafe inventory input path")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise OSError(f"symlink inventory input: /{relative}")
    if not current.is_file():
        raise FileNotFoundError(f"missing inventory input: /{relative}")
    return _read_bounded_file(current)


def _read_live_platform_file(relative: str) -> bytes:
    """Read an allowlisted live-system platform input, including its OS symlinks."""
    if relative not in _PLATFORM_INPUTS:
        raise ValueError("unsafe live inventory input path")
    return _read_bounded_file(_LIVE_ROOT / PurePosixPath(relative))


def _read_platform_file(root: Path, relative: str,
                        live_reader: Callable[[str], bytes] | None = None) -> bytes:
    """Select strict synthetic-root or allowlisted live-root platform reads.

    Test roots never traverse symlinks. The real root may use normal distro and
    kernel symlinks, but only the four fixed platform inputs above are readable.
    """
    if root == _LIVE_ROOT:
        if relative not in _PLATFORM_INPUTS:
            raise ValueError("unsafe live inventory input path")
        return (live_reader or _read_live_platform_file)(relative)
    return _read_root_file(root, relative)


def _parse_os_release(raw: bytes) -> tuple[str | None, str | None]:
    values: dict[str, str] = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in {"ID", "VERSION_ID"}:
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
                value = value[1:-1]
            values[key] = value
    return values.get("ID"), values.get("VERSION_ID")


def _parse_mem_total(raw: bytes) -> int | None:
    text = raw.decode("ascii", "replace")
    matches = re.findall(r"^MemTotal:\s*([0-9]+)\s+kB\s*$", text, re.MULTILINE)
    if len(matches) != 1:
        return None
    return int(matches[0])


def _parse_swap_active(raw: bytes) -> bool | None:
    try:
        lines = raw.decode("utf-8", "strict").splitlines()
    except UnicodeDecodeError:
        return None
    if not lines or not lines[0].split() or lines[0].split()[0] != "Filename":
        return None
    return any(line.strip() for line in lines[1:])


def _parse_sway_outputs(text: str) -> list[str]:
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(value, list):
        return []
    return sorted({item["name"] for item in value if isinstance(item, dict)
                   and item.get("active") is True and isinstance(item.get("name"), str)})


def _parse_sway_inputs(text: str) -> list[str]:
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(value, list):
        return []
    identifiers: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            continue
        identifier = item.get("identifier")
        if not isinstance(identifier, str):
            continue
        device_type = str(item.get("type", "")).lower()
        label = " ".join(str(item.get(key, "")) for key in ("name", "identifier")).lower()
        if device_type == "touch" or "touch" in label:
            identifiers.add(identifier)
    return sorted(identifiers)


def _read_only_commands(root: Path) -> list[list[str]]:
    commands = [
        ["uname", "-m"], ["uname", "-r"], ["id", "-u"], ["id", "-Gn"],
        ["lsusb", "-t"], ["lsusb"], ["aplay", "-l"], ["arecord", "-l"],
        ["amidi", "-l"], ["aconnect", "-l"],
        ["swaymsg", "-t", "get_outputs", "-r"], ["swaymsg", "-t", "get_inputs", "-r"],
        ["vcgencmd", "get_throttled"],
    ]
    sound_dir = root / "dev/snd"
    if sound_dir.is_dir() and not sound_dir.is_symlink():
        for entry in sorted(sound_dir.iterdir(), key=lambda item: item.name):
            if entry.is_symlink():
                continue
            commands.append(["fuser", "-v", "/dev/snd/" + entry.name])
    else:
        commands.append(["fuser", "-v"])
    return commands


def collect(root: os.PathLike[str] | str = "/", runner: Callable[..., Any] | None = None,
            clock: Callable[[], float] | None = None) -> InventoryReport:
    """Return a standard inventory report using only injected inputs.

    In production root is ``/``. Tests pass a temporary filesystem image and a
    fake runner; this function never writes files or opens host devices itself.
    """
    root_path = _safe_root(root)
    invoke = runner or _bounded_runner
    monotonic = clock or time.monotonic
    monotonic()  # Read through the injected clock; duration is intentionally not a contract field.
    reasons: set[str] = set()
    captures: list[bytes] = []
    command_records: list[dict[str, Any]] = []
    parsed: dict[str, subprocess.CompletedProcess] = {}

    for index, argv in enumerate(_read_only_commands(root_path)):
        timed_out = False
        output_limited = False
        try:
            result = invoke(argv, timeout=COMMAND_TIMEOUT_S, max_output_bytes=MAX_OUTPUT_BYTES)
            if not isinstance(result, subprocess.CompletedProcess):
                raise TypeError("runner must return subprocess.CompletedProcess")
            stdout = _decode(result.stdout).encode("utf-8", "replace")
            stderr = _decode(result.stderr).encode("utf-8", "replace")
            if len(stdout) + len(stderr) > MAX_OUTPUT_BYTES:
                output_limited = True
                combined = stdout + stderr
                stdout = combined[:MAX_OUTPUT_BYTES]
                stderr = b"OUTPUT_LIMIT_EXCEEDED"
                result = subprocess.CompletedProcess(argv, 125, stdout, stderr)
            elif b"OUTPUT_LIMIT_EXCEEDED" in stderr:
                output_limited = True
            exit_code = int(result.returncode)
            parsed[" ".join(argv)] = subprocess.CompletedProcess(argv, exit_code, stdout, stderr)
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = None
            stdout = _decode(exc.stdout).encode("utf-8", "replace")[:MAX_OUTPUT_BYTES]
            stderr = _decode(exc.stderr).encode("utf-8", "replace")[:MAX_OUTPUT_BYTES]
            reasons.add("COMMAND_TIMEOUT")
        except (FileNotFoundError, PermissionError, OSError) as exc:
            # Conventional sysexits-like codes preserve a numeric failure while
            # the raw file carries the concrete exception detail.
            exit_code = 127 if isinstance(exc, FileNotFoundError) else 126
            stdout = b""
            stderr = (type(exc).__name__ + ": " + str(exc)).encode("utf-8", "replace")[:MAX_OUTPUT_BYTES]
            reasons.add("COMMAND_UNAVAILABLE" if exit_code == 127 else "COMMAND_PERMISSION_DENIED")
        except (TypeError, ValueError) as exc:
            exit_code = 125
            stdout = b""
            stderr = (type(exc).__name__ + ": " + str(exc)).encode("utf-8", "replace")[:MAX_OUTPUT_BYTES]
            reasons.add("COMMAND_RUNNER_ERROR")

        if output_limited:
            reasons.add("OUTPUT_LIMIT_EXCEEDED")
        artifact_name = f"command-{index:02d}.txt"
        raw = b"ARGV: " + json.dumps(argv, ensure_ascii=False).encode("utf-8") + b"\n"
        raw += b"STDOUT:\n" + stdout + b"\nSTDERR:\n" + stderr
        captures.append(raw[:MAX_OUTPUT_BYTES])
        command_records.append({
            "argv": argv,
            "exit_code": exit_code,
            "timed_out": timed_out,
            # CLI replaces this with the exact absolute evidence path.
            "artifact": "/rpi-dj/raw/" + artifact_name,
        })
        # fuser returns 1 when none of the queried paths has an owning process.
        # That is the normal, useful observation for an idle ALSA device, not a
        # failed probe.  Preserve its raw capture and exit code either way.
        fuser_no_owner_observation = argv[0] == "fuser" and exit_code == 1
        if exit_code != 0 and not timed_out and not fuser_no_owner_observation:
            reasons.add("COMMAND_FAILED_" + Path(argv[0]).name.upper())

    def stdout(command: str) -> bytes | None:
        result = parsed.get(command)
        return result.stdout if result is not None and result.returncode == 0 else None

    architecture_raw = stdout("uname -m")
    kernel_raw = stdout("uname -r")
    uid_raw = stdout("id -u")
    groups_raw = stdout("id -Gn")
    model_raw: bytes | None
    mem_raw: bytes | None
    swaps_raw: bytes | None
    os_raw: bytes | None
    for name, variable in (("proc/device-tree/model", "model"), ("proc/meminfo", "mem"),
                           ("proc/swaps", "swaps"), ("etc/os-release", "os")):
        try:
            raw = _read_platform_file(root_path, name)
        except (OSError, ValueError) as exc:
            raw = None
            reasons.add("PLATFORM_INPUT_UNAVAILABLE" if isinstance(exc, FileNotFoundError) else "PLATFORM_INPUT_INVALID")
        if variable == "model":
            model_raw = raw
        elif variable == "mem":
            mem_raw = raw
        elif variable == "swaps":
            swaps_raw = raw
        else:
            os_raw = raw

    pi_model = model_raw.decode("utf-8", "replace").rstrip("\x00\r\n ") if model_raw is not None else None
    if not pi_model:
        pi_model = None
        reasons.add("PI_MODEL_UNOBSERVED")
    mem_total = _parse_mem_total(mem_raw) if mem_raw is not None else None
    if mem_total is None:
        reasons.add("MEMORY_UNOBSERVED")
    swap_active = _parse_swap_active(swaps_raw) if swaps_raw is not None else None
    if swap_active is None:
        reasons.add("SWAP_UNOBSERVED")
    os_id, os_version = _parse_os_release(os_raw) if os_raw is not None else (None, None)
    if os_id is None or os_version is None:
        reasons.add("OS_UNOBSERVED")
    architecture = architecture_raw.decode("utf-8", "replace").strip() if architecture_raw is not None else None
    kernel_release = kernel_raw.decode("utf-8", "replace").strip() if kernel_raw is not None else None
    if not architecture:
        reasons.add("ARCHITECTURE_UNOBSERVED")
        architecture = None
    if not kernel_release:
        reasons.add("KERNEL_UNOBSERVED")
        kernel_release = None
    try:
        uid = int(uid_raw.decode("ascii", "strict").strip()) if uid_raw is not None else None
    except (ValueError, UnicodeDecodeError):
        uid = None
    if uid is None or uid < 0:
        reasons.add("UID_UNOBSERVED")
        uid = 0  # R contract requires u; reason/status marks this sentinel unusable.
    groups = groups_raw.decode("utf-8", "replace").split() if groups_raw is not None else []
    if groups_raw is None:
        reasons.add("GROUPS_UNOBSERVED")

    output_command = parsed.get("swaymsg -t get_outputs -r")
    input_command = parsed.get("swaymsg -t get_inputs -r")
    output_names = _parse_sway_outputs(_decode(output_command.stdout)) if output_command and output_command.returncode == 0 else []
    touch_ids = _parse_sway_inputs(_decode(input_command.stdout)) if input_command and input_command.returncode == 0 else []
    if output_command is None or output_command.returncode != 0 or not output_names:
        reasons.add("GRAPHICS_UNOBSERVED")
    if input_command is None or input_command.returncode != 0:
        reasons.add("GRAPHICS_UNOBSERVED")
    power = parsed.get("vcgencmd get_throttled")
    throttled_hex: str | None = None
    if power is not None and power.returncode == 0:
        match = re.search(r"\bthrottled=(0x[0-9a-fA-F]+)\b", _decode(power.stdout))
        throttled_hex = match.group(1).lower() if match else None
    if throttled_hex is None:
        reasons.add("POWER_UNOBSERVED")

    owners: set[str] = set()
    for argv_key, result in parsed.items():
        if argv_key.startswith("fuser "):
            text = _decode(result.stdout) + " " + _decode(result.stderr)
            owners.update(re.findall(r"(?<![A-Za-z0-9])([0-9]+)(?![A-Za-z0-9])", text))

    status = "blocked" if reasons else "pass"
    data = {
        "commands": command_records,
        "pi_model": pi_model,
        "mem_total_kib": mem_total,
        "architecture": architecture,
        "kernel_release": kernel_release,
        "os_id": os_id,
        "os_version": os_version,
        "uid": uid,
        "groups": sorted(set(groups)),
        "swap_active": swap_active,
        "output_names": output_names,
        "touch_identifiers": touch_ids,
        "audio_owners": sorted(owners),
        "throttled_hex": throttled_hex,
    }
    report = InventoryReport({
        "schema_version": 1,
        "kind": "inventory",
        "run_id": str(uuid.uuid4()),
        "status": status,
        "reason_codes": sorted(reasons),
        "identity_sha256": None,
        "artifacts": [],
        "data": data,
    }, raw_outputs=captures)
    monotonic()
    return report


def _atomic_write(path: Path, payload: bytes, mode: int = 0o600) -> None:
    if path.exists() and path.is_symlink():
        raise OSError(f"refusing symlink output: {path}")
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    temp_path = Path(name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        finally:
            raise


def _prepare_out_dir(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("--out-dir must be an absolute path")
    for parent in reversed(path.parents):
        if parent.exists() and parent.is_symlink():
            raise ValueError("--out-dir may not traverse a symlink")
    if path.exists() and path.is_symlink():
        raise ValueError("--out-dir may not be a symlink")
    path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise ValueError("--out-dir must be a directory")
    return path.resolve(strict=True)


def _materialize(report: InventoryReport, out_dir: Path, run_id: str) -> dict[str, Any]:
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(mode=0o700, exist_ok=True)
    if raw_dir.is_symlink():
        raise OSError("raw evidence directory may not be a symlink")
    manifest: list[dict[str, Any]] = []
    commands = report["data"]["commands"]
    if len(commands) != len(report.raw_outputs):
        raise ValueError("command/evidence count mismatch")
    for index, (command, raw) in enumerate(zip(commands, report.raw_outputs)):
        filename = f"command-{index:02d}.txt"
        target = raw_dir / filename
        if target.is_symlink():
            raise OSError(f"refusing symlink evidence target: {target}")
        _atomic_write(target, raw)
        command["artifact"] = str(target)
        manifest.append({
            "path": str(target),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        })
    output = dict(report)
    output["run_id"] = run_id
    output["artifacts"] = manifest
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect bounded, read-only RPi-DJ platform inventory")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", required=True)
    arguments = parser.parse_args(argv)
    try:
        run_id = str(uuid.UUID(arguments.run_id))
        if run_id != arguments.run_id:
            raise ValueError("--run-id must be a canonical lowercase UUID")
        out_dir = _prepare_out_dir(arguments.out_dir)
        report = collect("/", runner=_bounded_runner, clock=time.monotonic)
        output = _materialize(report, out_dir, run_id)
        report_path = out_dir / "inventory.json"
        encoded = (json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        _atomic_write(report_path, encoded)
        contracts_path = Path(__file__).with_name("contracts.py")
        if not contracts_path.is_file():
            raise RuntimeError("tools/contracts.py is required by the inventory CLI")
        import importlib.util

        spec = importlib.util.spec_from_file_location("rpi_dj_contracts", contracts_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("could not load tools/contracts.py")
        contracts = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(contracts)
        contracts.validate("inventory", output, arguments.schema)
        print(json.dumps({"valid": True, "status": output["status"], "report": str(report_path)}, sort_keys=True))
        return 0 if output["status"] == "pass" else 3 if output["status"] == "blocked" else 4
    except (OSError, ValueError, RuntimeError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "status": "blocked", "errors": [str(exc)]}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
