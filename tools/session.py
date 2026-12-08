#!/usr/bin/env python3
"""Fail-closed, non-root Mixxx session supervisor.

The state machine has no MIDI, ALSA, USB-write, network, or input-simulation
capability.  All side effects are isolated behind :class:`RuntimeAdapter`, so
unit tests exercise transitions without touching a host controller or Mixxx.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import contracts

try:  # fcntl is intentionally unavailable on the Windows authoring host.
    import fcntl
except ImportError:  # pragma: no cover - LocalAdapter is Linux-only
    fcntl = None  # type: ignore[assignment]

STATES = frozenset({"BOOT_CHECK", "WAIT_DEVICE", "RUNNING", "DEGRADED", "FAULT", "READY_REARM", "STOPPED"})
REARM_NS = 10_000_000_000
KILL_GRACE_SECONDS = 5


class SessionError(RuntimeError):
    """Raised for an unsafe supervisor invocation."""


class Child(Protocol):
    pid: int
    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...


class RuntimeAdapter(Protocol):
    """Narrow injectable boundary; implementations must not write USB devices."""
    def uid(self) -> int: ...
    def username(self) -> str: ...
    def monotonic_ns(self) -> int: ...
    def new_uuid(self) -> str: ...
    def boot_id(self) -> str: ...
    def acquire_lock(self) -> bool: ...
    def release_lock(self) -> None: ...
    def read_json(self, name: str) -> dict[str, Any] | None: ...
    def write_json(self, name: str, value: dict[str, Any]) -> None: ...
    def unlink(self, name: str) -> None: ...
    def append_log(self, line: str) -> None: ...
    def gates(self) -> tuple[bool, list[str], str, list[str]]: ...
    def resolve(self) -> tuple[dict[str, Any] | None, list[str]]: ...
    def spawn(self, argv: list[str]) -> Child: ...
    def sleep(self, seconds: float) -> None: ...


@dataclass
class SessionPaths:
    runtime_dir: Path
    state_dir: Path
    log_limit: int


class LocalAdapter:
    """Minimal production adapter. Missing qualification dependencies block launch."""
    def __init__(self, paths: SessionPaths, expected_user: str, profile: str, config_dir: Path,
                 schema_path: Path | None = None, root: Path = Path("/"), runner: Any = None):
        self.paths, self.expected_user, self.profile, self.config_dir = paths, expected_user, profile, config_dir
        self.schema_path = schema_path or Path(os.environ.get("RPI_DJ_SCHEMA", "/usr/local/share/rpi-dj/contracts.json"))
        self.root = root
        import resolve_device
        self.runner = runner or resolve_device._default_runner
        self._validate_private_directory(self.paths.runtime_dir, "XDG_RUNTIME_DIR")
        self._validate_private_directory(self.paths.state_dir, "RPI_DJ_STATE")
        self._lock_fd: int | None = None

    @staticmethod
    def _validate_private_directory(path: Path, label: str) -> None:
        """Require an existing, private directory before creating managed files."""
        try:
            metadata = os.lstat(path)
        except OSError as exc:
            raise SessionError(f"{label}_INVALID") from exc
        if (stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode)
                or metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) != 0o700):
            raise SessionError(f"{label}_INVALID")

    def uid(self) -> int: return os.geteuid()
    def username(self) -> str:
        import pwd
        return pwd.getpwuid(os.geteuid()).pw_name
    def monotonic_ns(self) -> int: return time.monotonic_ns()
    def new_uuid(self) -> str: return str(uuid.uuid4())
    def boot_id(self) -> str:
        try:
            value = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
            return str(uuid.UUID(value))
        except (OSError, ValueError) as exc:
            raise SessionError("BOOT_ID_UNAVAILABLE") from exc
    def _path(self, name: str) -> Path:
        if name in {"state", "arm", "log", "lock"}: return self.paths.runtime_dir / {"state":"state.json", "arm":"arm.json", "log":"session.log", "lock":"session.lock"}[name]
        if name == "fault": return self.paths.state_dir / "session-fault.json"
        raise SessionError("unknown managed file")
    def acquire_lock(self) -> bool:
        if fcntl is None:
            raise SessionError("SESSION_REQUIRES_LINUX_FLOCK")
        path = self._path("lock")
        self._lock_fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            os.close(self._lock_fd); self._lock_fd = None; return False
    def release_lock(self) -> None:
        if self._lock_fd is not None and fcntl is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN); os.close(self._lock_fd); self._lock_fd = None
    def read_json(self, name: str) -> dict[str, Any] | None:
        path = self._path(name)
        if not path.exists(): return None
        try:
            value = contracts.read_json(path)
        except contracts.ContractError as exc:
            raise SessionError(f"invalid {name}: {exc}") from exc
        if not isinstance(value, dict): raise SessionError(f"invalid {name} object")
        return value
    def write_json(self, name: str, value: dict[str, Any]) -> None:
        contracts.write_json_atomic(self._path(name), value)
    def unlink(self, name: str) -> None:
        path = self._path(name)
        if path.exists(): path.unlink()
    def append_log(self, line: str) -> None:
        path = self._path("log"); rotated = path.with_name(path.name + ".1")
        encoded = (line.rstrip("\n") + "\n").encode("utf-8", "replace")
        if path.exists() and path.stat().st_size + len(encoded) > self.paths.log_limit:
            if rotated.exists(): rotated.unlink()
            os.replace(path, rotated)
        with path.open("ab") as handle:
            handle.write(encoded); handle.flush(); os.fsync(handle.fileno())
    def gates(self) -> tuple[bool, list[str], str, list[str]]:
        settings_dir = self.paths.state_dir / "profiles" / self.profile / "mixxx"
        if self.profile not in {"2gb", "1gb"}:
            return False, ["PROFILE_PATH_UNAPPROVED"], "", []
        for lock_name in ("platform-lock.json", "device-lock.json", "route-lock.json", "profile-lock.json"):
            lock_path = self.config_dir / lock_name
            if not lock_path.is_file():
                return False, ["LOCK_FILE_MISSING"], "", []
            try:
                kind = lock_name.split(".")[0]
                obj = contracts.read_json(lock_path)
                contracts.validate(kind, obj, self.schema_path)
                if obj.get("status") != "pass":
                    return False, ["LOCK_STATUS_NOT_PASS"], "", []
            except Exception:
                return False, ["LOCK_VALIDATION_FAILED"], "", []
        mixxx_bin = self.root / "usr" / "bin" / "mixxx"
        if not os.access(mixxx_bin, os.X_OK):
            return False, ["MIXXX_BINARY_UNAVAILABLE"], "", []
        if not settings_dir.is_dir():
            return False, ["SETTINGS_DIR_UNAVAILABLE"], "", []
        return True, [], str(settings_dir), []
    def resolve(self) -> tuple[dict[str, Any] | None, list[str]]:
        device_lock_path = self.config_dir / "device-lock.json"
        if not device_lock_path.is_file():
            return None, ["DEVICE_LOCK_MISSING"]
        try:
            device_lock = contracts.read_json(device_lock_path)
        except Exception:
            return None, ["DEVICE_LOCK_INVALID"]
        import resolve_device
        report = resolve_device.resolve(device_lock, self.root, self.runner)
        if report.get("status") != "pass" or not report.get("data"):
            return None, report.get("reason_codes") or ["DEVICE_NOT_FOUND"]
        data = report["data"]
        runtime_device_path = self.paths.runtime_dir / "device.json"
        try:
            contracts.write_json_atomic(runtime_device_path, report)
        except Exception:
            pass
        import profile
        settings_dir = self.paths.state_dir / "profiles" / self.profile / "mixxx"
        if not profile._is_mixxx_active():
            prep_report = profile.prepare(
                config_dir=self.config_dir,
                settings_dir=settings_dir,
                schema=self.schema_path,
                run_id=self.new_uuid(),
                mode="prepare",
                root=self.root,
                device_path=runtime_device_path if runtime_device_path.exists() else None,
            )
            if prep_report.get("status") != "pass":
                return None, prep_report.get("reason_codes") or ["PROFILE_PREPARE_FAILED"]
        return data, []
    def child_start_ticks(self, pid: int) -> int | None:
        try:
            stat_text = (self.root / "proc" / str(pid) / "stat").read_text(encoding="ascii")
            fields = stat_text.rsplit(")", 1)[1].split()
            return int(fields[19])
        except (OSError, ValueError, IndexError):
            return None
    def spawn(self, argv: list[str]) -> Child:
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)  # type: ignore[return-value]
    def sleep(self, seconds: float) -> None: time.sleep(seconds)


class Supervisor:
    def __init__(self, adapter: RuntimeAdapter, expected_user: str = "dj"):
        self.a, self.expected_user = adapter, expected_user
        self.run_id = self.a.new_uuid(); self.nonce = self.a.new_uuid()
        self.state = "BOOT_CHECK"; self.child: Child | None = None; self.instance: str | None = None
        self._locked = False; self._faults = 0

    def _state(self, state: str, reasons: list[str] | None = None) -> None:
        if state not in STATES: raise SessionError("invalid state")
        self.state = state
        payload = {"schema_version": 1, "state": state, "run_id": self.run_id,
                   "instance_nonce": self.nonce, "pid": self.child.pid if self.child else None,
                   "reason_codes": list(reasons or [])}
        self.a.write_json("state", payload); self.a.append_log(f"{self.a.monotonic_ns()} {state} {' '.join(reasons or [])}")

    def _latch(self, state: str, child: Child | None = None) -> None:
        start_ticks = None
        if child is not None and hasattr(self.a, "child_start_ticks"):
            start_ticks = self.a.child_start_ticks(child.pid)
        value = {"schema_version": 1, "state": state, "boot_id": self.a.boot_id(),
                 "instance_nonce": self.nonce, "child_pid": child.pid if child else None,
                 "child_start_ticks": start_ticks, "consecutive_faults": self._faults}
        self.a.write_json("fault", value)

    def start(self) -> None:
        if self.a.uid() == 0 or self.a.username() != self.expected_user: raise SessionError("SESSION_REQUIRES_NONROOT_DJ")
        if not self.a.acquire_lock(): raise SessionError("SESSION_ALREADY_RUNNING")
        self._locked = True
        previous = self.a.read_json("fault")
        if previous:
            self._faults = int(previous.get("consecutive_faults", 0))
            if previous.get("state") == "running":
                self._faults += 1; self._latch("fault"); self._state("FAULT", ["ABRUPT_SUPERVISOR_EXIT"]); return
            if previous.get("state") == "fault":
                self._state("FAULT", ["PERSISTENT_FAULT"]); return
        self._state("BOOT_CHECK"); self._evaluate_start()

    def _evaluate_start(self) -> None:
        if self._faults >= 3:
            self._fault("FAULT_LOCKOUT"); return
        passed, reasons, settings_path, extra = self.a.gates()
        if not passed:
            self._fault(*(reasons or ["SESSION_GATES_BLOCKED"])); return
        device, device_reasons = self.a.resolve()
        if device is None:
            self._state("WAIT_DEVICE", device_reasons or ["DEVICE_NOT_FOUND"]); return
        instance = device.get("usb_instance")
        if not isinstance(instance, str) or not instance:
            self._fault("DEVICE_INSTANCE_INVALID"); return
        if not settings_path or not isinstance(extra, list) or any(not isinstance(v, str) for v in extra):
            self._fault("PROFILE_LAUNCH_INVALID"); return
        argv = ["/usr/bin/mixxx", "--full-screen", "--settings-path", settings_path, *extra]
        self._latch("running")  # durable pre-spawn latch
        try:
            self.child = self.a.spawn(argv)
        except Exception:
            self.child = None; self._fault("MIXXX_LAUNCH_FAILED"); return
        self.instance = instance; self._latch("running", self.child); self._state("RUNNING")

    def _terminate_reap(self) -> None:
        child = self.child
        if child is None: return
        if child.poll() is None:
            child.terminate()
            try: child.wait(KILL_GRACE_SECONDS)
            except Exception:
                if child.poll() is None: child.kill()
                try: child.wait(KILL_GRACE_SECONDS)
                except Exception: pass
        self.child = None

    def _fault(self, *reasons: str) -> None:
        self._terminate_reap(); self._faults += 1; self._latch("fault"); self._state("FAULT", list(reasons))

    def step(self) -> None:
        if self.state == "WAIT_DEVICE":
            device, reasons = self.a.resolve()
            if device is not None: self._evaluate_start()
            elif reasons: self._state("WAIT_DEVICE", reasons)
            return
        if self.state == "RUNNING":
            assert self.child is not None
            if self.child.poll() is not None: self._fault("MIXXX_EXITED"); return
            device, reasons = self.a.resolve()
            if device is None:
                # A controller that enters hardware standby temporarily vanishes
                # from ALSA/USB.  Keep the already-running GUI visible and do not
                # launch or play anything while the device is absent.  A crashed
                # Mixxx process is still a fault and is never auto-restarted.
                self._state("DEGRADED", reasons or ["DEVICE_CHANGED"]); return
            if device.get("usb_instance") != self.instance:
                self._fault("DEVICE_CHANGED"); return
            return
        if self.state == "DEGRADED":
            assert self.child is not None
            if self.child.poll() is not None: self._fault("MIXXX_EXITED"); return
            device, reasons = self.a.resolve()
            if device is None:
                self._state("DEGRADED", reasons or ["DEVICE_NOT_FOUND"]); return
            if device.get("usb_instance") != self.instance:
                self._fault("DEVICE_CHANGED"); return
            self._state("RUNNING")
            return
        if self.state == "FAULT":
            device, _ = self.a.resolve()
            if device is not None: self._state("READY_REARM", ["EXPLICIT_REARM_REQUIRED"])
            return
        if self.state == "READY_REARM":
            arm = self.a.read_json("arm")
            if arm is None: return
            valid = (arm.get("schema_version") == 1 and arm.get("instance_nonce") == self.nonce
                     and isinstance(arm.get("requested_monotonic_ns"), int)
                     and 0 <= self.a.monotonic_ns() - arm["requested_monotonic_ns"] <= REARM_NS)
            self.a.unlink("arm")
            if not valid:
                self._state("READY_REARM", ["REARM_INVALID_OR_EXPIRED"]); return
            self._evaluate_start()

    def arm(self, nonce: str) -> None:
        if self.a.uid() == 0 or self.a.username() != self.expected_user: raise SessionError("SESSION_REQUIRES_NONROOT_DJ")
        if self.state != "READY_REARM" or nonce != self.nonce: raise SessionError("REARM_NOT_AUTHORIZED")
        self.a.write_json("arm", {"schema_version": 1, "instance_nonce": nonce,
                                   "requested_monotonic_ns": self.a.monotonic_ns()})

    def shutdown(self) -> None:
        self._terminate_reap(); self._latch("clean"); self._state("STOPPED")
        if self._locked: self.a.release_lock(); self._locked = False


def _load_appliance_env() -> None:
    env_file = Path(os.environ.get("RPI_DJ_ENV_FILE", "/etc/rpi-dj/appliance.env"))
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if k and k not in os.environ:
                        os.environ[k] = v
        except Exception:
            pass
    runtime_dir_str = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir_str and "WAYLAND_DISPLAY" not in os.environ:
        runtime_path = Path(runtime_dir_str)
        for candidate in ("wayland-1", "wayland-0"):
            candidate_socket = runtime_path / candidate
            if candidate_socket.exists():
                os.environ["WAYLAND_DISPLAY"] = candidate
                break


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value: raise SessionError(f"missing environment: {name}")
    return value


def main(argv: list[str] | None = None) -> int:
    _load_appliance_env()
    parser = argparse.ArgumentParser(); sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run"); arm = sub.add_parser("arm"); arm.add_argument("--nonce", required=True)
    args = parser.parse_args(argv)
    try:
        runtime = Path(_env("XDG_RUNTIME_DIR"))
        paths = SessionPaths(runtime, Path(_env("RPI_DJ_STATE")), int(os.environ.get("RPI_DJ_LOG_MAX_BYTES", "1048576")))
        adapter = LocalAdapter(paths, _env("RPI_DJ_USER"), _env("RPI_DJ_PROFILE"), Path(_env("RPI_DJ_CONFIG")))
        supervisor = Supervisor(adapter, _env("RPI_DJ_USER"))
        if args.command == "arm":
            if adapter.uid() == 0 or adapter.username() != supervisor.expected_user:
                raise SessionError("SESSION_REQUIRES_NONROOT_DJ")
            state = adapter.read_json("state")
            if not state or state.get("state") != "READY_REARM" or state.get("instance_nonce") != args.nonce:
                raise SessionError("REARM_NOT_AUTHORIZED")
            adapter.write_json("arm", {"schema_version": 1, "instance_nonce": args.nonce,
                                       "requested_monotonic_ns": adapter.monotonic_ns()})
            return 0
        supervisor.start()
        stopping = False
        def request_stop(_signum: int, _frame: Any) -> None:
            nonlocal stopping
            stopping = True
        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGHUP, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        while not stopping:
            supervisor.a.sleep(0.25); supervisor.step()
        supervisor.shutdown()
        return 0
    except SessionError as exc:
        print(f"session: {exc}", file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())
