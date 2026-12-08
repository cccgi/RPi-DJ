#!/usr/bin/env python3
"""Fail-closed, bounded, read-only Mixxx soak metrics collection.

The collector deliberately contains no process-control, ALSA, USB, scheduler,
or cache-management operation.  Its adapter is a read-only observation
boundary; only evidence files below the caller-selected output directory are
written by this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

import contracts

SAMPLE_NS = 2_000_000_000
MAX_GAP_NS = 5_000_000_000
EVIDENCE_LIMIT = 256 * 1024 * 1024
MAX_READ_BYTES = 4 * 1024 * 1024


class MetricsError(ValueError):
    """Unsafe or incomplete metrics invocation."""


class ReadOnlyAdapter(Protocol):
    """All host observations. Implementations must never mutate the host."""
    def monotonic_ns(self) -> int: ...
    def sleep(self, seconds: float) -> None: ...
    def boot_id(self) -> str: ...
    def process(self, pid: int) -> Mapping[str, Any] | None: ...
    def session(self) -> Mapping[str, Any] | None: ...
    def read_json(self, path: Path) -> Mapping[str, Any]: ...
    def sha256(self, path: Path) -> str: ...
    def read_metrics(self, pid: int) -> Mapping[str, Any]: ...
    def controller(self) -> Mapping[str, Any] | None: ...
    def log_path(self, pid: int) -> Path | None: ...
    def read_log(self, path: Path, offset: int) -> tuple[int, bytes, bool]: ...


def _regular(path: Path) -> None:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_size > MAX_READ_BYTES:
        raise MetricsError("UNSAFE_FILE")


class LocalAdapter:
    """Production observer; all methods read procfs/sysfs or execute vcgencmd."""
    def monotonic_ns(self) -> int: return time.monotonic_ns()
    def sleep(self, seconds: float) -> None: time.sleep(seconds)
    def boot_id(self) -> str:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    def read_json(self, path: Path) -> Mapping[str, Any]:
        value = contracts.read_json(path)
        if not isinstance(value, Mapping): raise MetricsError("JSON_OBJECT_REQUIRED")
        return value
    def sha256(self, path: Path) -> str: return contracts.sha256_file(path)
    def process(self, pid: int) -> Mapping[str, Any] | None:
        proc = Path("/proc") / str(pid)
        try:
            stat_text = (proc / "stat").read_text(encoding="ascii")
            fields = stat_text.rsplit(")", 1)[1].split()
            # field 22 is starttime; after comm/state it is index 19 here.
            start = int(fields[19])
            exe = (proc / "exe").resolve(strict=True)
            uid = (proc / "status").read_text(encoding="ascii").split("Uid:", 1)[1].split()[0]
            return {"start_ticks": start, "uid": int(uid), "exe": str(exe), "exe_sha256": self.sha256(exe)}
        except (OSError, ValueError, IndexError): return None
    def session(self) -> Mapping[str, Any] | None:
        try:
            value = contracts.read_json("/var/lib/rpi-dj/session-fault.json")
            return value if isinstance(value, Mapping) else None
        except contracts.ContractError: return None
    def read_metrics(self, pid: int) -> Mapping[str, Any]:
        result: dict[str, Any] = {"rss_kib": None, "mem_available_kib": None, "pswpin": None,
                                  "pswpout": None, "temperature_c": None, "throttled_hex": None}
        try:
            status = (Path("/proc") / str(pid) / "status").read_text(encoding="ascii")
            match = re.search(r"^VmRSS:\s+(\d+)\s+kB$", status, re.M)
            result["rss_kib"] = int(match.group(1)) if match else None
        except (OSError, ValueError): pass
        try:
            meminfo = Path("/proc/meminfo").read_text(encoding="ascii")
            match = re.search(r"^MemAvailable:\s+(\d+)\s+kB$", meminfo, re.M)
            result["mem_available_kib"] = int(match.group(1)) if match else None
        except (OSError, ValueError): pass
        try:
            vmstat = Path("/proc/vmstat").read_text(encoding="ascii")
            for key in ("pswpin", "pswpout"):
                match = re.search(rf"^{key}\s+(\d+)$", vmstat, re.M)
                result[key] = int(match.group(1)) if match else None
        except (OSError, ValueError): pass
        try:
            raw = Path("/sys/class/thermal/thermal_zone0/temp").read_text(encoding="ascii").strip()
            result["temperature_c"] = int(raw) / 1000.0
        except (OSError, ValueError): pass
        try:
            completed = subprocess.run(["vcgencmd", "get_throttled"], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=False, shell=False)
            match = re.fullmatch(rb"throttled=(0x[0-9a-fA-F]+)\s*", completed.stdout)
            if completed.returncode == 0 and match: result["throttled_hex"] = match.group(1).decode().lower()
        except (OSError, subprocess.SubprocessError): pass
        return result
    def controller(self) -> Mapping[str, Any] | None:
        try:
            return self.read_json(Path("/etc/rpi-dj/device.json"))
        except (MetricsError, contracts.ContractError, OSError): return None
    def log_path(self, pid: int) -> Path | None:
        fd_dir = Path("/proc") / str(pid) / "fd"
        try:
            candidates = []
            for fd in fd_dir.iterdir():
                try:
                    target = fd.resolve(strict=True)
                    if target.name.lower().endswith(".log") and target.is_file() and not target.is_symlink(): candidates.append(target)
                except OSError: continue
            return sorted(candidates, key=lambda item: item.as_posix())[0] if len(candidates) == 1 else None
        except OSError: return None
    def read_log(self, path: Path, offset: int) -> tuple[int, bytes, bool]:
        _regular(path); size = path.stat().st_size
        if size < offset: return size, b"", False
        with path.open("rb") as handle:
            handle.seek(offset); data = handle.read(MAX_READ_BYTES + 1)
        if len(data) > MAX_READ_BYTES: raise MetricsError("LOG_TOO_LARGE")
        return size, data, True


@dataclass(frozen=True)
class BoundContext:
    boot_id: str
    platform_sha256: str; device_sha256: str; caps_sha256: str; route_sha256: str; profile_sha256: str
    binary_sha256: str; pid: int; start_ticks: int; uid: int; usb_instance: str
    xrun_patterns: tuple[bytes, ...]; audio_patterns: tuple[bytes, ...]


def _valid_uuid(value: str) -> str:
    parsed = str(uuid.UUID(value))
    if parsed != value: raise MetricsError("RUN_ID_INVALID")
    return value


def _load_passing(adapter: ReadOnlyAdapter, path: Path, kind: str, schema: Path) -> Mapping[str, Any]:
    value = adapter.read_json(path); contracts.validate(kind, value, schema)
    if value.get("status") != "pass" or not isinstance(value.get("data"), Mapping): raise MetricsError(f"{kind.upper()}_UNAVAILABLE")
    return value


def _bind(adapter: ReadOnlyAdapter, *, pid: int, config_dir: Path, schema: Path) -> BoundContext:
    platform = _load_passing(adapter, config_dir / "platform-lock.json", "platform-lock", schema)
    device_lock = _load_passing(adapter, config_dir / "device-lock.json", "device-lock", schema)
    route = _load_passing(adapter, config_dir / "route-lock.json", "route-lock", schema)
    profile = _load_passing(adapter, config_dir / "profile.json", "profile", schema)
    caps = _load_passing(adapter, config_dir / "caps.json", "caps", schema)
    process = adapter.process(pid)
    session = adapter.session()
    controller = adapter.controller()
    if not process or not session or not controller: raise MetricsError("PROCESS_OR_SESSION_UNAVAILABLE")
    if process.get("exe_sha256") != platform["data"]["mixxx_binary_sha256"]: raise MetricsError("BINARY_HASH_MISMATCH")
    if session.get("state") != "running" or session.get("child_pid") != pid or session.get("child_start_ticks") != process.get("start_ticks"):
        raise MetricsError("SESSION_SINGLETON_MISMATCH")
    identity = contracts.canonical_sha256(device_lock)
    if controller.get("status") != "pass" or controller.get("identity_sha256") != identity: raise MetricsError("DEVICE_IDENTITY_STALE")
    cdata = controller.get("data")
    if not isinstance(cdata, Mapping) or not isinstance(cdata.get("usb_instance"), str): raise MetricsError("USB_INSTANCE_UNAVAILABLE")
    pdata = platform["data"]; log = pdata.get("log_evidence")
    if not isinstance(log, Mapping): raise MetricsError("LOG_INSTRUMENTATION_MISSING")
    source, source_hash = log.get("source_path"), log.get("source_sha256")
    patterns, opens = log.get("xrun_patterns"), log.get("audio_open_patterns")
    if (not isinstance(source, str) or not isinstance(source_hash, str) or adapter.sha256(Path(source)) != source_hash
            or not isinstance(patterns, list) or not patterns or not isinstance(opens, list) or not opens
            or not all(isinstance(item, str) and item for item in patterns + opens)):
        raise MetricsError("LOG_INSTRUMENTATION_MISSING")
    if profile["data"].get("device_sha256") != identity or profile["data"].get("route_sha256") != contracts.canonical_sha256(route):
        raise MetricsError("PROFILE_BINDING_MISMATCH")
    return BoundContext(adapter.boot_id(), adapter.sha256(config_dir / "platform-lock.json"), identity,
        adapter.sha256(config_dir / "caps.json"), adapter.sha256(config_dir / "route-lock.json"),
        adapter.sha256(config_dir / "profile.json"), str(process["exe_sha256"]), pid, int(process["start_ticks"]),
        int(process["uid"]), str(cdata["usb_instance"]), tuple(item.encode() for item in patterns), tuple(item.encode() for item in opens))


def _safe_out(path: Path) -> None:
    if path.exists() and (path.is_symlink() or not path.is_dir()): raise MetricsError("OUT_DIR_UNSAFE")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink(): raise MetricsError("OUT_DIR_UNSAFE")


def _write_limited(handle: Any, payload: bytes, written: int) -> int:
    if written + len(payload) > EVIDENCE_LIMIT: raise MetricsError("EVIDENCE_QUOTA")
    handle.write(payload); handle.flush(); return written + len(payload)


def _unchanged(adapter: ReadOnlyAdapter, context: BoundContext, config_dir: Path) -> tuple[bool, bool, bool]:
    process = adapter.process(context.pid); controller = adapter.controller(); lost = controller is None
    changed = (not process or process.get("start_ticks") != context.start_ticks or process.get("uid") != context.uid
               or process.get("exe_sha256") != context.binary_sha256)
    if controller:
        data = controller.get("data") if isinstance(controller, Mapping) else None
        changed |= (controller.get("status") != "pass" or controller.get("identity_sha256") != context.device_sha256
                    or not isinstance(data, Mapping) or data.get("usb_instance") != context.usb_instance)
    hashes = (context.platform_sha256, context.caps_sha256, context.route_sha256, context.profile_sha256)
    paths = (config_dir / "platform-lock.json", config_dir / "caps.json", config_dir / "route-lock.json", config_dir / "profile.json")
    try: changed |= tuple(adapter.sha256(path) for path in paths) != hashes
    except (OSError, contracts.ContractError): changed = True
    return not changed, bool(changed and lost), bool(changed and not lost)


def collect(*, pid: int, duration: int, out_dir: Path, schema: Path, run_id: str, config_dir: Path,
            adapter: ReadOnlyAdapter | None = None) -> dict[str, Any]:
    """Collect observations. Environmental uncertainty returns a blocked report."""
    adapter = adapter or LocalAdapter(); _valid_uuid(run_id)
    if pid < 1 or duration < 1: raise MetricsError("ARGUMENT_INVALID")
    _safe_out(out_dir)
    reasons: set[str] = set(); context: BoundContext | None = None; samples: list[dict[str, Any]] = []
    written = 0; log_complete = True; xruns: int | None = 0; audio_open = False; device_lost = process_changed = False
    start = end = adapter.monotonic_ns(); log_offset = 0; log_path: Path | None = None
    metrics_path, raw_log_path, power_path = out_dir / "metrics.jsonl", out_dir / "mixxx-log.appended", out_dir / "power.jsonl"
    try:
        context = _bind(adapter, pid=pid, config_dir=config_dir, schema=schema)
        log_path = adapter.log_path(pid)
        if log_path is None: raise MetricsError("LOG_INSTRUMENTATION_MISSING")
        log_offset, _, stable = adapter.read_log(log_path, 0)
        if not stable:
            log_complete = False; xruns = None
            raise MetricsError("LOG_ROTATED")
        start = adapter.monotonic_ns(); deadline = start + duration * 1_000_000_000
        with metrics_path.open("xb") as metrics, raw_log_path.open("xb") as raw_log, power_path.open("xb") as power:
            while True:
                now = adapter.monotonic_ns()
                unchanged, lost, changed = _unchanged(adapter, context, config_dir)
                device_lost |= lost; process_changed |= changed
                if not unchanged:
                    reasons.add("DEVICE_LOST" if lost else "CONTEXT_CHANGED"); break
                values = adapter.read_metrics(pid)
                controller = adapter.controller()
                offset, appended, stable = adapter.read_log(log_path, log_offset)
                if not stable: log_complete = False; reasons.add("LOG_ROTATED")
                log_offset = offset
                if stable:
                    written = _write_limited(raw_log, appended, written)
                    for pattern in context.xrun_patterns:
                        count = appended.count(pattern)
                        if count: xruns = None if count != 1 and xruns is None else (xruns or 0) + count
                    audio_open |= any(pattern in appended for pattern in context.audio_patterns)
                else: xruns = None
                sample = {"schema_version": 1, "run_id": run_id, "monotonic_ns": now, "pid": pid,
                          "process_start_ticks": context.start_ticks, "rss_kib": values.get("rss_kib"),
                          "mem_available_kib": values.get("mem_available_kib"), "pswpin": values.get("pswpin"),
                          "pswpout": values.get("pswpout"), "temperature_c": values.get("temperature_c"),
                          "throttled_hex": values.get("throttled_hex"), "controller_present": controller is not None,
                          "mixxx_log_bytes": offset if stable else None}
                contracts.validate("metric-sample", sample, schema)
                encoded = (json.dumps(sample, sort_keys=True, separators=(",", ":")) + "\n").encode()
                written = _write_limited(metrics, encoded, written); samples.append(sample)
                p = json.dumps({"monotonic_ns": now, "temperature_c": sample["temperature_c"], "throttled_hex": sample["throttled_hex"]}, separators=(",", ":")).encode() + b"\n"
                written = _write_limited(power, p, written)
                end = now
                if now >= deadline: break
                adapter.sleep(max(0.0, (min(deadline, now + SAMPLE_NS) - adapter.monotonic_ns()) / 1_000_000_000))
    except MetricsError as exc: reasons.add(str(exc))
    except (OSError, contracts.ContractError, ValueError) as exc: reasons.add("INSTRUMENTATION_UNAVAILABLE")
    end = adapter.monotonic_ns()
    if context is None:
        return {"schema_version":1,"kind":"metrics-summary","run_id":run_id,"status":"blocked","reason_codes":sorted(reasons or {"CONTEXT_UNAVAILABLE"}),"identity_sha256":None,"artifacts":[],"data":None}
    if len(samples) < 2: reasons.add("INSUFFICIENT_SAMPLES")
    gaps = [(right["monotonic_ns"] - left["monotonic_ns"]) / 1e9 for left, right in zip(samples, samples[1:])]
    max_gap = max(gaps, default=0.0)
    if max_gap * 1e9 > MAX_GAP_NS: reasons.add("SAMPLE_GAP")
    telemetry = ("rss_kib", "mem_available_kib", "pswpin", "pswpout", "temperature_c", "throttled_hex")
    if any(sample[field] is None for sample in samples for field in telemetry): reasons.add("INSTRUMENTATION_UNAVAILABLE")
    def extrema(field: str, op: Any) -> Any:
        values = [sample[field] for sample in samples]
        return None if not values or any(value is None for value in values) else op(values)
    def delta(field: str) -> int | None:
        values = [sample[field] for sample in samples]
        if len(values) < 2 or any(value is None for value in values) or any(b < a for a, b in zip(values, values[1:])): return None
        return values[-1] - values[0]
    swap_in, swap_out = delta("pswpin"), delta("pswpout")
    if swap_in is None or swap_out is None: reasons.add("SWAP_COUNTER_INVALID")
    if not log_complete or xruns is None: reasons.add("LOG_INCOMPLETE")
    if not audio_open: reasons.add("AUDIO_OPEN_NOT_OBSERVED")
    context_unchanged, lost, changed = _unchanged(adapter, context, config_dir)
    device_lost |= lost; process_changed |= changed
    if not context_unchanged: reasons.add("CONTEXT_CHANGED")
    artifacts = []
    for path in (metrics_path, raw_log_path, power_path):
        if path.exists(): artifacts.append({"path": str(path.resolve()), "sha256": contracts.sha256_file(path), "bytes": path.stat().st_size})
    data = {"boot_id":context.boot_id,"start_monotonic_ns":start,"end_monotonic_ns":end,"platform_sha256":context.platform_sha256,"device_sha256":context.device_sha256,"caps_sha256":context.caps_sha256,"route_sha256":context.route_sha256,"profile_sha256":context.profile_sha256,"mixxx_binary_sha256":context.binary_sha256,"context_unchanged":context_unchanged,"duration_s":max(0.0,(end-start)/1e9),"samples":len(samples),"max_gap_s":max_gap,"min_available_kib":extrema("mem_available_kib",min),"max_rss_kib":extrema("rss_kib",max),"swap_in_delta":swap_in,"swap_out_delta":swap_out,"max_temperature_c":extrema("temperature_c",max),"throttled_nonzero":None if any(s["throttled_hex"] is None for s in samples) else any(int(s["throttled_hex"],16) != 0 for s in samples),"device_lost":device_lost,"process_changed":process_changed,"log_complete":log_complete,"xruns":xruns,"audio_open_observed":audio_open}
    observed_failure = (device_lost or process_changed or xruns not in (None, 0)
                        or data["throttled_nonzero"] is True)
    if xruns not in (None, 0): reasons.add("XRUN_OBSERVED")
    if data["throttled_nonzero"] is True: reasons.add("THROTTLING_OBSERVED")
    status = "fail" if observed_failure else ("blocked" if reasons else "pass")
    if status == "pass" and (data["duration_s"] < duration or len(samples) < duration // 2 + 1): status="blocked"; reasons.add("DURATION_INCOMPLETE")
    return {"schema_version":1,"kind":"metrics-summary","run_id":run_id,"status":status,"reason_codes":sorted(reasons),"identity_sha256":context.device_sha256,"artifacts":artifacts,"data":data}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int); parser.add_argument("--duration", type=int, default=1800)
    parser.add_argument("--out-dir", required=True); parser.add_argument("--schema", required=True)
    parser.add_argument("--run-id", required=True); parser.add_argument("--config-dir", required=True)
    args = parser.parse_args(argv)
    try:
        report = collect(pid=args.pid, duration=args.duration, out_dir=Path(args.out_dir), schema=Path(args.schema), run_id=args.run_id, config_dir=Path(args.config_dir))
        contracts.validate("metrics-summary", report, args.schema)
        contracts.write_json_atomic(Path(args.out_dir) / "metrics-summary.json", report)
        print(json.dumps({"status":report["status"],"reason_codes":report["reason_codes"]}, separators=(",", ":")))
        return {"pass":0,"blocked":3,"fail":4}[report["status"]]
    except (MetricsError, contracts.ContractError, OSError, ValueError) as exc:
        print(json.dumps({"status":"invalid","error":str(exc)}, separators=(",", ":")), file=sys.stderr); return 2


if __name__ == "__main__": raise SystemExit(main())
