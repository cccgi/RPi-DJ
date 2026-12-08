#!/usr/bin/env python3
"""Fail-closed direct-ALSA capability measurement for a resolver-bound PCM.

This program never changes USB state and deliberately uses ``hw:`` rather than
an ALSA plugin device.  Its public functions take injected readers/runners so
their decisions can be tested using a synthetic sysfs/proc root.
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
import resolve_device

PERIOD_FRAMES = 1024
BUFFER_FRAMES = 4096
MAX_CAPTURE = 1024 * 1024
FORMAT_ORDER = ("S32_LE", "S24_3LE", "S16_LE")
RATE_ORDER = (44100, 48000)


class CapsError(ValueError):
    pass


def _hash(value: Any) -> str:
    return contracts.canonical_sha256(value)


def _read_bounded(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_CAPTURE:
        raise OSError("unsafe or oversized stream evidence")
    return path.read_text(encoding="utf-8", errors="replace")


def parse_stream(text: str) -> list[dict[str, Any]]:
    """Extract only fully-described USB alternate settings from ALSA stream text."""
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^Altset\s+[0-9]+", stripped):
            if current is not None:
                entries.append(current)
            current = {"formats": set(), "rates": set(), "channels": None}
            continue
        if current is None:
            continue
        if stripped.startswith("Format:"):
            current["formats"].add(stripped.split(":", 1)[1].strip())
        elif stripped.startswith("Channels:"):
            value = stripped.split(":", 1)[1].strip()
            if value.isdecimal():
                current["channels"] = int(value)
        elif stripped.startswith("Rates:"):
            current["rates"].update(int(item) for item in re.findall(r"\b[0-9]{4,6}\b", stripped))
    if current is not None:
        entries.append(current)
    return entries


def choose_configuration(stream_text: str) -> dict[str, Any] | None:
    """Choose one advertised conservative configuration, or ``None`` if unsure."""
    candidates: list[dict[str, Any]] = []
    for entry in parse_stream(stream_text):
        channels = entry["channels"]
        if not isinstance(channels, int) or not 1 <= channels <= 32:
            continue
        formats = [item for item in FORMAT_ORDER if item in entry["formats"]]
        rates = [item for item in RATE_ORDER if item in entry["rates"]]
        if not formats or not rates:
            continue
        candidates.append({"format": formats[0], "rate": rates[0], "channels": channels})
    if not candidates:
        return None
    maximum = max(item["channels"] for item in candidates)
    winners = [item for item in candidates if item["channels"] == maximum]
    return winners[0] if len(winners) == 1 else None


def _result(runner: Callable[..., Any], argv: list[str]) -> tuple[int, bytes, bytes]:
    try:
        value = runner(argv, timeout=5, max_output_bytes=MAX_CAPTURE)
    except TypeError:
        value = runner(argv)
    if isinstance(value, tuple) and len(value) == 3:
        code, stdout, stderr = value
    else:
        code, stdout, stderr = value.returncode, value.stdout, value.stderr
    stdout = stdout.encode() if isinstance(stdout, str) else bytes(stdout)
    stderr = stderr.encode() if isinstance(stderr, str) else bytes(stderr)
    if len(stdout) + len(stderr) > MAX_CAPTURE:
        raise CapsError("command output exceeded evidence limit")
    return int(code), stdout, stderr


def _runner(argv: list[str], *, timeout: int, max_output_bytes: int) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=False, shell=False, close_fds=True)


def _hw_params_matches(text: str, config: Mapping[str, Any]) -> bool:
    normalized = text.replace(" ", "")
    checks = (f"format:{config['format']}", f"channels:{config['channels']}",
              f"rate:{config['rate']}", f"period_size:{PERIOD_FRAMES}",
              f"buffer_size:{BUFFER_FRAMES}")
    return all(check in normalized for check in checks)


def measure(lock: Mapping[str, Any], root: str | os.PathLike[str], runner: Callable[..., Any],
            hw_reader: Callable[[Path], str] = _read_bounded) -> dict[str, Any]:
    """Return a caps envelope; all uncertainty is a blocked result."""
    device = resolve_device.resolve(lock, root, runner)
    identity = device["identity_sha256"]
    raw: dict[str, Any] = {"device": device, "stream": None, "dump": None, "stderr": ""}
    def blocked(code: str) -> dict[str, Any]:
        return {"schema_version": 1, "kind": "caps", "run_id": str(uuid.uuid4()), "status": "blocked",
                "reason_codes": [code], "identity_sha256": identity, "artifacts": [], "data": None,
                "_raw": raw}
    if device["status"] != "pass":
        return blocked("DEVICE_UNAVAILABLE")
    info = device["data"]
    assert isinstance(info, dict)
    base = Path(root)
    stream = base / "proc" / "asound" / f"card{info['card_index']}" / f"stream{info['pcm_device']}"
    try:
        stream_text = hw_reader(stream)
    except OSError:
        return blocked("STREAM_UNAVAILABLE")
    raw["stream"] = stream_text
    config = choose_configuration(stream_text)
    if config is None:
        return blocked("PCM_CONFIG_UNSUPPORTED")
    pcm = f"hw:{info['card_index']},{info['pcm_device']}"
    dump_argv = ["aplay", "-D", pcm, "--dump-hw-params", "-t", "raw", "-f", config["format"],
                "-c", str(config["channels"]), "-r", str(config["rate"]), "/dev/zero"]
    try:
        _, dump, dump_err = _result(runner, dump_argv)
        raw["dump"] = dump.decode("utf-8", "replace")
        raw["stderr"] = dump_err.decode("utf-8", "replace")
        play_argv = ["aplay", "-D", pcm, "-t", "raw", "-f", config["format"], "-c", str(config["channels"]),
                     "-r", str(config["rate"]), f"--period-size={PERIOD_FRAMES}",
                     f"--buffer-size={BUFFER_FRAMES}", "--duration=1", "/dev/zero"]
        exit_code, _, stderr = _result(runner, play_argv)
        raw["stderr"] += stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return blocked("PCM_OPEN_TIMEOUT")
    except (OSError, CapsError):
        return blocked("PCM_OPEN_FAILED")
    if exit_code != 0:
        return blocked("PCM_BUSY" if b"busy" in stderr.lower() else "PCM_OPEN_FAILED")
    params = base / "proc" / "asound" / f"card{info['card_index']}" / f"pcm{info['pcm_device']}p" / "sub0" / "hw_params"
    try:
        params_text = hw_reader(params)
    except OSError:
        return blocked("NEGOTIATED_PARAMS_UNAVAILABLE")
    raw["hw_params"] = params_text
    after = resolve_device.resolve(lock, root, runner)
    if after["status"] != "pass" or _hash(after) != _hash(device):
        return blocked("DEVICE_CHANGED")
    if not _hw_params_matches(params_text, config):
        return blocked("NEGOTIATED_PARAMS_DIFFER")
    data = {"pcm": pcm, **config, "period_frames": PERIOD_FRAMES, "buffer_frames": BUFFER_FRAMES,
            "verified_open": True, "stream_artifact": ""}
    return {"schema_version": 1, "kind": "caps", "run_id": str(uuid.uuid4()), "status": "pass",
            "reason_codes": [], "identity_sha256": identity, "artifacts": [], "data": data, "_raw": raw}


def _write_report(report: dict[str, Any], out_dir: Path, schema: str) -> int:
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if out_dir.is_symlink(): raise CapsError("output directory symlink")
    raw_path = out_dir / "caps-raw.json"
    raw = json.dumps(report.pop("_raw"), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
    contracts.write_json_atomic(raw_path, json.loads(raw.decode()))
    report["artifacts"] = [{"path": str(raw_path.resolve()), "sha256": contracts.sha256_file(raw_path), "bytes": raw_path.stat().st_size}]
    if report["data"] is not None: report["data"]["stream_artifact"] = str(raw_path.resolve())
    contracts.validate("caps", report, schema)
    contracts.write_json_atomic(out_dir / "caps.json", report)
    print(json.dumps({"status": report["status"], "reason_codes": report["reason_codes"]}, separators=(",", ":")))
    return {"pass": 0, "blocked": 3, "fail": 4}[report["status"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--lock", required=True); parser.add_argument("--out-dir", required=True)
    parser.add_argument("--schema", required=True); parser.add_argument("--run-id", required=True); parser.add_argument("--root", default="/", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if str(uuid.UUID(args.run_id)) != args.run_id: raise CapsError("run id must be canonical lowercase UUID")
        report = measure(contracts.read_json(args.lock), args.root, _runner); report["run_id"] = args.run_id
        return _write_report(report, Path(args.out_dir), args.schema)
    except (CapsError, contracts.ContractError, OSError, ValueError) as exc:
        print(json.dumps({"status":"invalid","error":str(exc)}, separators=(",", ":")), file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())
