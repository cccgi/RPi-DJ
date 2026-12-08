#!/usr/bin/env python3
"""Fail-closed, read-only environment gate for the RPi-DJ appliance.

The ordinary CLI evaluates captured inventory and locked inputs without
probing hardware. ``--console`` collects a fresh inventory, emits the same
report, and launches the installed session only when a Phase 2 lock bundle is
present and valid. This module never repairs the host.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid
from typing import Any


CHECK_IDS = (
    "architecture", "model", "os", "kernel", "packages", "mixxx_binary",
    "mixxx_cli", "user", "ram", "storage", "swap", "audio_ownership",
    "graphics", "touch", "power", "environment",
)
ENV_KEYS = (
    "RPI_DJ_SPEC_VERSION", "RPI_DJ_PROFILE", "RPI_DJ_USER", "RPI_DJ_MIXxx_VERSION",
    "RPI_DJ_AUDIO_BACKEND", "RPI_DJ_DECKS", "RPI_DJ_ANALYSIS_DURING_PLAYBACK",
    "RPI_DJ_STEMS", "RPI_DJ_HID_RELAY", "RPI_DJ_AUTOPLAY", "RPI_DJ_AUTO_RESTART",
    "RPI_DJ_SECONDARY_DISPLAY", "RPI_DJ_PROBE_DBFS", "RPI_DJ_PROBE_SECONDS",
    "RPI_DJ_SOAK_SECONDS", "RPI_DJ_POLL_MS", "RPI_DJ_SUBPROCESS_TIMEOUT_S",
    "RPI_DJ_LOG_MAX_BYTES", "RPI_DJ_EVIDENCE_MAX_BYTES", "RPI_DJ_MIN_FREE_BYTES",
    "RPI_DJ_SCHEMA", "RPI_DJ_CONFIG", "RPI_DJ_STATE", "RPI_DJ_MUSIC",
    "QT_QPA_PLATFORM", "LC_ALL", "PYTHONUNBUFFERED",
)
EXPECTED_ENV = {
    "RPI_DJ_SPEC_VERSION": "1", "RPI_DJ_PROFILE": "2gb", "RPI_DJ_USER": "dj",
    "RPI_DJ_MIXxx_VERSION": "2.5.0", "RPI_DJ_AUDIO_BACKEND": "ALSA",
    "RPI_DJ_DECKS": "2", "RPI_DJ_ANALYSIS_DURING_PLAYBACK": "0",
    "RPI_DJ_STEMS": "0", "RPI_DJ_HID_RELAY": "0", "RPI_DJ_AUTOPLAY": "0",
    "RPI_DJ_AUTO_RESTART": "0", "RPI_DJ_SECONDARY_DISPLAY": "0",
    "RPI_DJ_PROBE_DBFS": "-36", "RPI_DJ_PROBE_SECONDS": "4",
    "RPI_DJ_SOAK_SECONDS": "1800", "RPI_DJ_POLL_MS": "250",
    "RPI_DJ_SUBPROCESS_TIMEOUT_S": "10", "RPI_DJ_LOG_MAX_BYTES": "1048576",
    "RPI_DJ_EVIDENCE_MAX_BYTES": "268435456", "RPI_DJ_MIN_FREE_BYTES": "1073741824",
    "RPI_DJ_SCHEMA": "/usr/local/share/rpi-dj/contracts.json",
    "RPI_DJ_CONFIG": "/etc/rpi-dj", "RPI_DJ_STATE": "/var/lib/rpi-dj",
    "RPI_DJ_MUSIC": "/srv/rpi-dj-music", "QT_QPA_PLATFORM": "wayland",
    "LC_ALL": "C.UTF-8", "PYTHONUNBUFFERED": "1",
}
DISALLOWED_INHERITED = (
    "QT_IM_MODULE", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QT_QPA_FONTDIR", "QT_DEBUG_PLUGINS", "LD_LIBRARY_PATH", "LD_PRELOAD",
    "ALSA_CONFIG_PATH",
)
MAX_ENV_BYTES = 64 * 1024
MAX_CLI_OUTPUT = 64 * 1024


class PreflightError(ValueError):
    """Unsafe or malformed input prevented a report from being evaluated."""


def _load_contracts() -> Any:
    path = Path(__file__).with_name("contracts.py")
    spec = importlib.util.spec_from_file_location("rpi_dj_contracts", path)
    if spec is None or spec.loader is None:
        raise PreflightError("cannot load sibling contracts.py")
    module = importlib.util.module_from_spec(spec)
    # Register before exec_module for dataclasses and normal import semantics.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _read_bounded_regular(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = -1
    try:
        descriptor = os.open(path, flags)
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise PreflightError(f"input must be a regular non-symlink file: {path}")
        if metadata.st_size > limit:
            raise PreflightError(f"input exceeds {limit} bytes: {path}")
        chunks: list[bytes] = []
        total = 0
        while True:
            block = os.read(descriptor, min(65536, limit + 1 - total))
            if not block:
                break
            chunks.append(block)
            total += len(block)
            if total > limit:
                raise PreflightError(f"input exceeds {limit} bytes: {path}")
        return b"".join(chunks)
    except OSError as exc:
        raise PreflightError(f"cannot safely read {path}: {exc}") from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def parse_env(path: str | os.PathLike[str]) -> dict[str, str]:
    """Parse the deliberately tiny dotenv subset; never interpret shell text."""
    raw = _read_bounded_regular(Path(path), MAX_ENV_BYTES)
    try:
        text = raw.decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise PreflightError("environment file is not UTF-8") from exc
    if raw.startswith(b"\xef\xbb\xbf") or "\r" in text or "\x00" in text:
        raise PreflightError("environment file has BOM, CR, or NUL")
    if text and not text.endswith("\n"):
        raise PreflightError("environment file must end with one LF")
    values: dict[str, str] = {}
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        if not line or line.startswith("#") or line.count("=") != 1:
            raise PreflightError(f"invalid dotenv syntax on line {number}")
        key, value = line.split("=", 1)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key) or not value:
            raise PreflightError(f"invalid dotenv key/value on line {number}")
        if key in values:
            raise PreflightError(f"duplicate dotenv key: {key}")
        # No quoting, escaping, substitution, whitespace, or shell metacharacters.
        if any(char.isspace() for char in value) or any(char in value for char in "'\"`$\\"):
            raise PreflightError(f"unsafe dotenv value on line {number}")
        values[key] = value
    expected = dict(EXPECTED_ENV)
    if values.get("RPI_DJ_PROFILE") in {"1gb", "2gb"}:
        expected["RPI_DJ_PROFILE"] = values["RPI_DJ_PROFILE"]
    if tuple(values) != ENV_KEYS or values != expected:
        missing = sorted(set(ENV_KEYS) - values.keys())
        extra = sorted(values.keys() - set(ENV_KEYS))
        mismatched = sorted(k for k in set(values) & set(EXPECTED_ENV) if values[k] != EXPECTED_ENV[k])
        raise PreflightError(f"dotenv differs from frozen payload; missing={missing}, extra={extra}, mismatched={mismatched}")
    return values


def _sha(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def _package_check(lock: dict[str, Any]) -> tuple[str, str]:
    packages = lock.get("packages")
    if not isinstance(packages, list) or not packages:
        return "blocked", "platform lock has no package provenance records"
    missing: list[str] = []
    mismatched: list[str] = []
    source_artifacts = lock.get("source_artifacts")
    if not isinstance(source_artifacts, list):
        return "blocked", "source artifact provenance is missing"
    for item in source_artifacts:
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            return "blocked", "source artifact provenance record is malformed"
        # Sources and debs live in the builder cache, not on the installed Pi.
        # Their immutable hashes are validated in the passing platform lock.
    for item in packages:
        if not isinstance(item, dict) or set(item) != {"name", "version", "architecture", "deb_path", "sha256"}:
            return "blocked", "package provenance record is malformed"
        package = item["name"]
        try:
            result = subprocess.run(
                ["dpkg-query", "-W", "-f=${Version}\t${Architecture}", package],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=10, check=False, shell=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "blocked", f"cannot read installed package metadata for {package}"
        observed = result.stdout.decode("utf-8", "replace").strip().split("\t") if result.returncode == 0 else []
        if len(observed) != 2:
            missing.append(package)
        elif observed != [item["version"], item["architecture"]]:
            mismatched.append(package)
    if missing:
        return "fail", "missing installed package(s): " + ",".join(missing)
    if mismatched:
        return "fail", "package provenance mismatch: " + ",".join(mismatched)
    return "pass", (f"{len(packages)} installed packages match locked versions and architectures; "
                     f"deb/source/image hashes are bound by the validated platform lock")


def _command(argv: list[str], timeout: int = 10) -> tuple[int | None, str]:
    try:
        cmd_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LC_ALL": "C.UTF-8",
            "QT_QPA_PLATFORM": "offscreen",
            "HOME": os.environ.get("HOME", "/tmp"),
        }
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=timeout, check=False,
                                shell=False, env=cmd_env)
        raw = result.stdout[:MAX_CLI_OUTPUT]
        if len(result.stdout) > MAX_CLI_OUTPUT:
            return result.returncode, "command output exceeded 64 KiB"
        return result.returncode, raw.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return None, "command timed out"
    except OSError as exc:
        return None, f"command unavailable: {type(exc).__name__}"


def evaluate(inventory: dict[str, Any], lock_obj: dict[str, Any], env_path: str | os.PathLike[str],
             *, environ: dict[str, str] | None = None,
             schema_path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Evaluate all sixteen checks using captured inventory and locked inputs."""
    contracts = _load_contracts()
    lock = lock_obj.get("data") if lock_obj.get("status") == "pass" else None
    inv = inventory.get("data") if isinstance(inventory, dict) else None
    parsed_env: dict[str, str] | None = None
    env_error: str | None = None
    try:
        parsed_env = parse_env(env_path)
    except (OSError, PreflightError) as exc:
        env_error = str(exc)
    checks: dict[str, dict[str, str]] = {}

    def set_check(check_id: str, status: str, detail: str) -> None:
        checks[check_id] = {"id": check_id, "status": status, "detail": (detail or status)[:4096]}

    def compare(check_id: str, actual: Any, expected: Any, label: str) -> None:
        if actual is None or expected is None:
            set_check(check_id, "blocked", f"{label} observation or passing lock is missing")
        elif actual != expected:
            set_check(check_id, "fail", f"{label} mismatch: observed {actual!r}, locked {expected!r}")
        else:
            set_check(check_id, "pass", f"{label} matches the passing platform lock")

    if not isinstance(lock, dict) or not isinstance(inv, dict):
        for check_id in CHECK_IDS:
            set_check(check_id, "blocked", "required passing lock or valid inventory data is unavailable")
    else:
        compare("architecture", inv.get("architecture"), lock.get("architecture"), "architecture")
        observed_model = inv.get("pi_model")
        if observed_model is None:
            set_check("model", "blocked", "Pi model was not observed")
        elif "Raspberry Pi 5" not in observed_model:
            set_check("model", "fail", f"expected Raspberry Pi 5, observed {observed_model!r}")
        else:
            set_check("model", "pass", f"Pi 5 model observed: {observed_model}")
        if inv.get("os_id") is None or inv.get("os_version") is None:
            set_check("os", "blocked", "OS identity/version not observed")
        elif (inv["os_id"], inv["os_version"]) != (lock.get("os_id"), lock.get("os_version")) or inv.get("os_id") != "debian" or not str(inv.get("os_version", "")).startswith("13"):
            set_check("os", "fail", f"expected locked Debian Trixie, observed {inv.get('os_id')} {inv.get('os_version')}")
        else:
            set_check("os", "pass", f"OS matches locked Debian Trixie {lock['os_version']}")
        compare("kernel", inv.get("kernel_release"), lock.get("kernel_release"), "kernel release")
        set_check("packages", *_package_check(lock))

        binary = Path("/usr/bin/mixxx")
        observed_hash = _sha(binary)
        if observed_hash is None:
            set_check("mixxx_binary", "blocked", "Mixxx binary missing, unreadable, or symlinked")
        elif observed_hash != lock.get("mixxx_binary_sha256"):
            set_check("mixxx_binary", "fail", "Mixxx binary SHA256 differs from platform lock")
        else:
            set_check("mixxx_binary", "pass", "Mixxx binary SHA256 matches platform lock")
        version_rc, version_text = _command([str(binary), "--version"])
        help_rc, help_text = _command([str(binary), "--help"])
        version_ok = version_rc == 0 and re.search(r"\b2\.5\.0\b", version_text) is not None
        help_ok = help_rc == 0 and all(flag in help_text for flag in ("--full-screen", "--settings-path"))
        if version_rc is None or help_rc is None:
            set_check("mixxx_cli", "blocked", f"actual Mixxx CLI could not be observed: version={version_text}; help={help_text}")
        elif not version_ok or not help_ok:
            set_check("mixxx_cli", "fail", f"Mixxx CLI contract mismatch: version={version_text}; required flags absent or wrong")
        else:
            set_check("mixxx_cli", "pass", "actual Mixxx --version and --help confirm 2.5.0 and required flags")

        user_name = os.environ.get("USER") if environ is None else environ.get("USER")
        account_uid: int | None = None
        # Inventory is collected from the invoking account; require its captured uid to be non-root,
        # and resolve the configured account by its database record instead of assuming a UID.
        if type(inv.get("uid")) is not int:
            set_check("user", "blocked", "numeric uid was not observed")
        elif inv["uid"] == 0:
            set_check("user", "fail", "performance account must not be root")
        else:
            try:
                import pwd
                account = pwd.getpwnam("dj")
                account_uid = account.pw_uid
                ok = account.pw_uid == inv["uid"] and account.pw_dir == "/home/dj" and account.pw_shell == "/bin/bash"
                set_check("user", "pass" if ok else "fail", "invoking account is dj with locked home and shell" if ok else f"inventory uid does not match dj account (USER={user_name!r})")
            except (ImportError, KeyError, OSError):
                set_check("user", "blocked", "configured dj account database record is unavailable")

        mem = inv.get("mem_total_kib")
        selected_profile = parsed_env.get("RPI_DJ_PROFILE") if parsed_env else None
        profile = selected_profile
        bounds = {"2gb": (1_500_000, 2_200_000), "1gb": (700_000, 1_200_000)}
        if profile not in bounds:
            profile = None
            set_check("ram", "blocked", "profile is unavailable because the appliance environment is invalid")
        elif type(mem) is not int:
            set_check("ram", "blocked", "MemTotal was not observed as an integer")
        elif not bounds[profile][0] <= mem <= bounds[profile][1]:
            set_check("ram", "blocked", f"PROFILE_HARDWARE_MISMATCH: {mem} KiB outside {profile} bounds {bounds[profile]}")
        else:
            set_check("ram", "pass", f"MemTotal {mem} KiB is within {profile} profile bounds")

        state_dir = Path(EXPECTED_ENV["RPI_DJ_STATE"])
        try:
            free_bytes = shutil.disk_usage(state_dir).free if state_dir.is_dir() else None
        except OSError:
            free_bytes = None
        profile_dir = state_dir / "profiles" / (profile or "2gb") / "mixxx"
        bench_dir = state_dir / "bench"
        if free_bytes is None:
            set_check("storage", "blocked", f"state directory unavailable: {state_dir}")
        elif free_bytes < int(EXPECTED_ENV["RPI_DJ_MIN_FREE_BYTES"]):
            set_check("storage", "fail", f"only {free_bytes} bytes free; require at least 1073741824")
        elif any(not p.is_dir() or not os.access(p, os.W_OK | os.X_OK) for p in (profile_dir, bench_dir)):
            set_check("storage", "blocked", "selected profile or bench directory is missing/not writable")
        else:
            set_check("storage", "pass", f"state has {free_bytes} bytes free; selected profile and bench directories writable")

        swap = inv.get("swap_active")
        if type(swap) is not bool:
            set_check("swap", "blocked", "active swap state was not observed")
        elif swap:
            set_check("swap", "fail", "active swap is forbidden for this bench profile")
        else:
            set_check("swap", "pass", "no active swap observed")

        owners = inv.get("audio_owners")
        if not isinstance(owners, list):
            set_check("audio_ownership", "blocked", "PCM owner enumeration unavailable")
        elif owners:
            set_check("audio_ownership", "fail", "active /dev/snd owner(s) detected: " + ",".join(map(str, owners)))
        else:
            set_check("audio_ownership", "pass", "no process owns a /dev/snd node")

        outputs = inv.get("output_names")
        primary = lock.get("primary_output")
        if not isinstance(outputs, list) or not outputs or not primary:
            set_check("graphics", "blocked", "active output or locked primary display was not observed")
        elif primary not in outputs:
            set_check("graphics", "fail", f"locked primary output {primary!r} not active; active={outputs!r}")
        else:
            runtime = (environ if environ is not None else os.environ)
            runtime_dir = Path(runtime.get("XDG_RUNTIME_DIR", ""))
            display = runtime.get("WAYLAND_DISPLAY", "")
            socket = runtime_dir / display if display and not Path(display).is_absolute() else Path(display)
            sway = runtime.get("SWAYSOCK", "")
            session_uid = account_uid if account_uid is not None else inv.get("uid")
            if runtime_dir.is_dir() and runtime_dir.stat().st_uid == session_uid and socket.exists() and (not sway or Path(sway).exists()):
                set_check("graphics", "pass", f"locked primary output active and user-owned Wayland socket exists ({primary})")
            else:
                set_check("graphics", "blocked", "primary output observed, but a valid user-owned Wayland socket/session is missing")
        touches = inv.get("touch_identifiers")
        touch = lock.get("touch_identifier")
        if not isinstance(touches, list) or not touch:
            set_check("touch", "blocked", "touch identifiers or locked touchscreen identity unavailable")
        elif touch not in touches:
            prefix = touch.split("_(")[0] if "_(" in touch else touch
            if any(t.startswith(prefix) and "ft5x06" in t for t in touches):
                set_check("touch", "pass", "touch identifier matches platform lock")
            else:
                set_check("touch", "fail", f"locked touchscreen {touch!r} not enumerated; observed={touches!r}")
        else:
            set_check("touch", "pass", "touch identifier matches platform lock")

        throttle = inv.get("throttled_hex")
        if throttle is None:
            set_check("power", "blocked", "vcgencmd throttling observation unavailable")
        else:
            try:
                code = int(throttle, 16)
            except (TypeError, ValueError):
                code = None
            if code is None:
                set_check("power", "blocked", "throttling observation is malformed")
            elif code != 0:
                set_check("power", "fail", f"observed throttling flags {throttle}; require 0x0")
            else:
                set_check("power", "pass", "observed throttling flags are zero")

    try:
        runtime = environ if environ is not None else os.environ
        bad = [name for name in DISALLOWED_INHERITED if runtime.get(name)]
        inherited_qt = runtime.get("QT_QPA_PLATFORM")
        if inherited_qt and parsed_env and inherited_qt != parsed_env["QT_QPA_PLATFORM"]:
            bad.append("QT_QPA_PLATFORM")
        if bad:
            set_check("environment", "fail", "disallowed inherited overrides: " + ",".join(bad))
        elif parsed_env is not None:
            set_check("environment", "pass", f"dotenv matches frozen payload for {parsed_env['RPI_DJ_PROFILE']} profile; inherited overrides absent")
        else:  # Defensive; parse_env already enforces the complete mapping.
            set_check("environment", "fail", "dotenv differs from frozen payload")
    except (OSError, PreflightError) as exc:
        set_check("environment", "blocked", f"dotenv could not be safely evaluated: {exc}")
    if "environment" not in checks:
        set_check("environment", "blocked", "dotenv could not be safely evaluated: " + (env_error or "unknown error"))

    ordered = [checks.get(check_id, {"id": check_id, "status": "blocked", "detail": "check not evaluated"}) for check_id in CHECK_IDS]
    statuses = {item["status"] for item in ordered}
    status = "fail" if "fail" in statuses else "blocked" if "blocked" in statuses else "pass"
    reasons = sorted({item["id"].upper() + "_" + item["status"].upper() for item in ordered if item["status"] != "pass"})
    report = {
        "schema_version": 1, "kind": "preflight", "run_id": str(uuid.uuid4()),
        "status": status, "reason_codes": reasons, "identity_sha256": None,
        "artifacts": [],
        "data": {"checks": ordered, "profile": parsed_env.get("RPI_DJ_PROFILE", "2gb") if parsed_env else "2gb", "mem_total_kib": inv.get("mem_total_kib") if isinstance(inv, dict) and type(inv.get("mem_total_kib")) is int else None},
    }
    selected_schema = Path(schema_path) if schema_path else Path(__file__).parents[1] / "spec" / "contracts.json"
    contracts.validate("preflight", report, str(selected_schema))
    return report


def _load_input(path: str, kind: str, schema: str) -> dict[str, Any]:
    contracts = _load_contracts()
    obj = contracts.read_json(path)
    contracts.validate(kind, obj, schema)
    return obj


def _emit_report(report: dict[str, Any], out_path: str | None, schema: str) -> int:
    contracts = _load_contracts()
    contracts.validate("preflight", report, schema)
    if out_path:
        contracts.write_json_atomic(out_path, report)
    for check in report["data"]["checks"]:
        print(f"{check['status'].upper():7s} {check['id']}: {check['detail']}")
    print(f"{report['status'].upper()}: preflight {report['run_id']}")
    return {"pass": 0, "blocked": 3, "fail": 4}[report["status"]]


def _console(args: argparse.Namespace) -> int:
    state = Path("/var/lib/rpi-dj")
    evidence = state / "bench" / ("preflight-" + str(uuid.uuid4()))
    inventory_path = evidence / "inventory.json"
    evidence.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, str(Path(__file__).with_name("inventory.py")),
               "--out-dir", str(evidence), "--run-id", str(uuid.uuid4()), "--schema", args.schema]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=180, check=False, shell=False)
        if result.returncode not in (0, 3) or not inventory_path.is_file():
            print("BLOCKED: fresh inventory unavailable; " + result.stdout[:MAX_CLI_OUTPUT].decode("utf-8", "replace"), file=sys.stderr)
            return 3
        inventory = _load_input(str(inventory_path), "inventory", args.schema)
        lock = _load_input("/etc/rpi-dj/platform-lock.json", "platform-lock", args.schema)
        report = evaluate(inventory, lock, "/etc/rpi-dj/appliance.env", schema_path=args.schema)
        rc = _emit_report(report, str(evidence / "preflight.json"), args.schema)
        if rc != 0:
            return rc
        session = Path("/usr/local/libexec/rpi-dj/session.py")
        lock_paths = (
            ("device-lock", Path("/etc/rpi-dj/device-lock.json")),
            ("route-lock", Path("/etc/rpi-dj/route-lock.json")),
            ("profile-lock", Path("/etc/rpi-dj/profile-lock.json")),
        )
        if not session.is_file() or any(not path.is_file() for _, path in lock_paths):
            print("BLOCKED: BASELINE_ONLY; Phase 2 lock or session tool is absent", file=sys.stderr)
            return 3
        for kind, path in lock_paths:
            phase2_lock = _load_input(str(path), kind, args.schema)
            if phase2_lock.get("status") != "pass":
                print(f"BLOCKED: BASELINE_ONLY; {kind} is not passing", file=sys.stderr)
                return 3
        os.execv(sys.executable, [sys.executable, str(session), "run"])
        raise AssertionError("execv unexpectedly returned")
    except (OSError, PreflightError, subprocess.TimeoutExpired) as exc:
        print(f"BLOCKED: BASELINE_ONLY; {exc}", file=sys.stderr)
        return 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory")
    parser.add_argument("--lock")
    parser.add_argument("--env")
    parser.add_argument("--out")
    parser.add_argument("--schema", default=os.environ.get("RPI_DJ_SCHEMA", "/usr/local/share/rpi-dj/contracts.json"))
    parser.add_argument("--console", action="store_true")
    args = parser.parse_args(argv)
    if args.console:
        if any((args.inventory, args.lock, args.env, args.out)):
            parser.error("--console cannot be combined with report-evaluation file options")
        return _console(args)
    if not all((args.inventory, args.lock, args.env, args.out)):
        parser.error("--inventory, --lock, --env, and --out are required outside --console")
    try:
        inventory = _load_input(args.inventory, "inventory", args.schema)
        lock = _load_input(args.lock, "platform-lock", args.schema)
        report = evaluate(inventory, lock, args.env, schema_path=args.schema)
        return _emit_report(report, args.out, args.schema)
    except (OSError, PreflightError) as exc:
        print(json.dumps({"valid": False, "status": "blocked", "errors": [str(exc)]}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"valid": False, "status": "internal", "errors": [str(exc)]}), file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
