#!/usr/bin/env python3
"""RPi-DJ controlled standby/shutdown backend (ticket P1).

This module is the ONLY place in the appliance that is allowed to ask systemd
to power the machine off, and the only place that decides what "Standby"
means at the OS level. It deliberately does very little:

  * ``build_action_plan(request)`` is a pure function.  It accepts a plain
    dict (already JSON-decoded) and either returns an :class:`ActionPlan` or
    raises :class:`PowerActionError`.  It never touches the filesystem,
    subprocess, or a socket.  The accepted ``action`` values are a strict
    allow-list -- ``"standby"``, ``"wake"``, ``"shutdown"`` -- and nothing
    else is ever interpreted as, or interpolated into, a shell command.
  * :class:`LocalPowerAdapter` plus :func:`execute` is the only code path
    that is allowed to call ``subprocess`` (and only with the fixed,
    hard-coded argv ``["systemctl", "poweroff"]`` -- never anything built
    from caller-supplied strings).
  * :func:`serve_forever` is a small Unix-domain-socket server that is the
    "local restricted service" the non-root UI talks to.  It is started by
    ``rpi-dj-power-action.service`` as root (that is the privilege
    boundary -- the UI process itself never runs as root and never directly
    calls ``systemctl``).  The socket is created with mode ``0660`` and
    additionally checked with ``SO_PEERCRED`` so only the ``dj`` UI user can
    complete a request even if filesystem permissions are ever
    misconfigured.

Standby, by design, does **not** power off displays and does **not** touch
audio on its own.  Per
``plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md``, real display power-off
requires a physically verified wake input, which does not exist yet.  Until
that hardware gate is satisfied, a "standby" request here only persists a
``power_state`` marker that the UI layer (ticket U1) uses to show a dimmed
full-screen overlay.  It never calls ``sway`` and never pauses playback --
"pauses audio only after explicit selection" is satisfied by the fact that
this function is reachable *only* through an explicit, single, enum-valued
request; nothing in this module subscribes to ALSA/MIDI/USB hotplug events.

IMPORTANT -- DO NOT WIRE STANDBY TO A HARDWARE EVENT:
    There must be no code path, anywhere in this appliance, that calls
    ``build_action_plan({"action": "standby", ...})`` (or otherwise reaches
    :func:`execute` with a standby plan) except in direct response to an
    explicit user action relayed verbatim over the restricted socket this
    module owns.  In particular, a future integrator must NOT call this
    module's standby path from:
      - an ALSA/MIDI disconnect or error callback,
      - a udev rule or USB hotplug handler,
      - the FLX-10 sleep/idle timer, or
      - any other automatic/periodic trigger.
    ``plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md`` is explicit that
    "Profile switching and controller sleep never enter Standby."  If you are
    reading this because you are about to add such a call: don't. Add an
    explicit UI confirmation step instead and go through the socket like
    every other caller.

Shutdown additionally requires the caller to have already obtained a second
deliberate confirmation gesture from the human (e.g. a UI "hold for 2
seconds") -- this module only knows how to check that the request carries a
literal JSON ``"confirmed": true``; it has no notion of gestures or timing
itself. Everything about *how* that confirmation was obtained is ticket U1's
responsibility.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

ALLOWED_ACTIONS = frozenset({"standby", "wake", "shutdown"})
DEFAULT_SOCKET_PATH = Path("/run/rpi-dj/power-action.sock")
DEFAULT_STATE_FILE = Path("/run/rpi-dj/power-state.json")
DEFAULT_DJ_UID = 1001
MAX_REQUEST_BYTES = 4096
ACCEPT_POLL_SECONDS = 0.5


class PowerActionError(ValueError):
    """Raised when a power-action request violates the enum/confirmation contract."""

    def __init__(self, message: str, code: str = "POWER_ACTION_ERROR") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ActionPlan:
    """Immutable description of what :func:`execute` would do.

    ``argv`` is ``None`` for every action except ``shutdown``, where it is
    always the fixed tuple ``("systemctl", "poweroff")`` -- never built from
    caller input.
    """

    action: str
    argv: tuple[str, ...] | None
    state_after: str | None
    confirmed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "argv": list(self.argv) if self.argv is not None else None,
            "state_after": self.state_after,
            "confirmed": self.confirmed,
        }


def get_dj_uid() -> int:
    """Resolve the numeric UID of user 'dj', falling back to 1001."""
    try:
        import pwd

        return pwd.getpwnam("dj").pw_uid
    except Exception:
        return DEFAULT_DJ_UID


def build_action_plan(request: Any) -> ActionPlan:
    """Validate a decoded JSON request and return the plan it authorizes.

    Pure function: no subprocess, filesystem, or socket access. Strict
    allow-list validation only -- this is what stands between "non-root UI
    submits only the enum standby/wake/shutdown" and arbitrary command
    execution.
    """
    if not isinstance(request, dict):
        raise PowerActionError("request must be a JSON object", code="MALFORMED_REQUEST")

    extra_keys = set(request.keys()) - {"action", "confirmed"}
    if extra_keys:
        raise PowerActionError(
            f"unknown field(s) in request: {sorted(extra_keys)}", code="UNKNOWN_FIELD"
        )

    action = request.get("action")
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        raise PowerActionError(
            f"action must be one of {sorted(ALLOWED_ACTIONS)}", code="INVALID_ACTION"
        )

    if "confirmed" in request:
        confirmed_raw = request["confirmed"]
        if not isinstance(confirmed_raw, bool):
            raise PowerActionError("confirmed must be a JSON boolean", code="INVALID_CONFIRMED_TYPE")
        confirmed = confirmed_raw
    else:
        confirmed = False

    if action == "shutdown":
        if confirmed is not True:
            raise PowerActionError(
                "shutdown requires a second deliberate confirmation (confirmed: true)",
                code="SHUTDOWN_NOT_CONFIRMED",
            )
        return ActionPlan(action="shutdown", argv=("systemctl", "poweroff"), state_after=None, confirmed=True)

    if action == "standby":
        return ActionPlan(action="standby", argv=None, state_after="standby", confirmed=confirmed)

    # action == "wake" (the only remaining allow-listed value)
    return ActionPlan(action="wake", argv=None, state_after="awake", confirmed=confirmed)


class PowerRuntimeAdapter(Protocol):
    """Narrow injectable boundary. Only a real implementation may call subprocess."""

    def run_privileged(self, argv: list[str]) -> None: ...
    def write_state(self, state: dict[str, Any]) -> None: ...
    def monotonic_ns(self) -> int: ...


class LocalPowerAdapter:
    """Production adapter. The ONLY class in this module that calls subprocess.

    ``dry_run=True`` proves the request/validation/state-write logic without
    ever invoking ``systemctl poweroff`` for real; this is the gate the
    ticket's test suite runs under. A physical cold-boot/shutdown cycle is a
    separate, later, human-supervised step that this module does not attempt.
    """

    def __init__(self, state_file: Path = DEFAULT_STATE_FILE, dry_run: bool = False) -> None:
        self.state_file = Path(state_file)
        self.dry_run = dry_run
        self.privileged_calls: list[list[str]] = []

    def run_privileged(self, argv: list[str]) -> None:
        if argv != ["systemctl", "poweroff"]:
            # Defense in depth: even if a future bug fed execute() a bad
            # plan, this adapter refuses to run anything else.
            raise PowerActionError("refusing non-allow-listed privileged command", code="INTERNAL_ARGV_MISMATCH")
        self.privileged_calls.append(list(argv))
        if self.dry_run:
            return
        subprocess.run(argv, check=True)  # no shell=True; argv is a fixed literal tuple

    def write_state(self, state: dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True, mode=0o775)
        tmp = self.state_file.with_name(self.state_file.name + ".tmp")
        tmp.write_text(json.dumps(state, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.state_file)

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()


def execute(plan: ActionPlan, adapter: PowerRuntimeAdapter) -> dict[str, Any]:
    """Apply an already-validated :class:`ActionPlan`.

    This function performs side effects only through ``adapter`` and never
    re-derives a command from raw caller input -- everything it needs is
    already fixed inside ``plan``.
    """
    if plan.action == "shutdown":
        adapter.write_state(
            {
                "schema_version": 1,
                "power_state": "shutting_down",
                "updated_monotonic_ns": adapter.monotonic_ns(),
            }
        )
        adapter.run_privileged(list(plan.argv))
        return {"status": "ok", "action": "shutdown", "executed": True}

    adapter.write_state(
        {
            "schema_version": 1,
            "power_state": plan.state_after,
            "updated_monotonic_ns": adapter.monotonic_ns(),
        }
    )
    return {"status": "ok", "action": plan.action, "executed": True}


def handle_request(raw_request: Any, adapter: PowerRuntimeAdapter) -> dict[str, Any]:
    """Validate + execute in one step, turning any rejection into an error dict."""
    try:
        plan = build_action_plan(raw_request)
    except PowerActionError as exc:
        return {"status": "error", "code": exc.code, "message": str(exc)}
    return execute(plan, adapter)


# --- Local restricted-service transport (Unix domain socket) --------------
#
# Chosen over a TCP port, FIFO, or D-Bus service because: it is filesystem-
# permission-gated (matches this repo's existing convention of restricting
# access via directory/file mode + 'dj' group, see tools/media_mount.py and
# rootfs/etc/systemd/system/rpi-dj-media-ingest.service), requires no extra
# system services (no D-Bus policy file, no Polkit action beyond systemd's
# own), and supports SO_PEERCRED so the server can positively identify the
# connecting UID rather than relying on socket permissions alone.


def _check_peer_allowed(conn: socket.socket, allowed_uids: frozenset[int]) -> bool:
    """Reject non-appliance callers using SO_PEERCRED. Fails closed if unsupported."""
    if not hasattr(socket, "SO_PEERCRED"):
        return False
    try:
        creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    except OSError:
        return False
    _pid, uid, _gid = struct.unpack("3i", creds)
    return uid in allowed_uids


def _recv_line(conn: socket.socket, max_bytes: int = MAX_REQUEST_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while total < max_bytes:
        chunk = conn.recv(256)
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if b"\n" in chunk:
            break
    data = b"".join(chunks)
    return data.split(b"\n", 1)[0]


def handle_connection(
    conn: socket.socket, adapter: PowerRuntimeAdapter, allowed_uids: frozenset[int]
) -> None:
    try:
        if not _check_peer_allowed(conn, allowed_uids):
            response: dict[str, Any] = {"status": "error", "code": "CALLER_NOT_ALLOWED"}
            conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
            return

        raw = _recv_line(conn)
        try:
            request = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = {"status": "error", "code": "MALFORMED_REQUEST"}
        else:
            response = handle_request(request, adapter)

        conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
    finally:
        conn.close()


def _bind_socket(socket_path: Path) -> socket.socket:
    if socket_path.exists():
        socket_path.unlink()
    socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(socket_path))
    os.chmod(socket_path, 0o660)
    try:
        import grp

        dj_gid = grp.getgrnam("dj").gr_gid
        os.chown(socket_path, -1, dj_gid)
    except Exception:
        pass
    server.listen(5)
    return server


def serve_forever(
    socket_path: Path,
    adapter: PowerRuntimeAdapter,
    allowed_uids: frozenset[int],
    stop_predicate: Any = lambda: False,
) -> None:
    """Accept connections one at a time until ``stop_predicate()`` is true.

    Only usable on platforms with ``AF_UNIX``/``SO_PEERCRED`` (Linux). This
    is the function the systemd unit's ExecStart ultimately runs.
    """
    server = _bind_socket(socket_path)
    try:
        server.settimeout(ACCEPT_POLL_SECONDS)
        while not stop_predicate():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            handle_connection(conn, adapter, allowed_uids)
    finally:
        server.close()
        if socket_path.exists():
            socket_path.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RPi-DJ controlled standby/shutdown service")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the restricted local power-action socket server")
    serve.add_argument("--socket-path", type=Path, default=DEFAULT_SOCKET_PATH)
    serve.add_argument("--state-file", type=Path, default=DEFAULT_STATE_FILE)
    serve.add_argument("--allowed-uid", type=int, action="append", default=None)
    serve.add_argument("--dry-run", action="store_true", help="Never actually call systemctl poweroff")

    args = parser.parse_args(argv)

    if args.command == "serve":
        if not hasattr(socket, "AF_UNIX"):
            sys.stderr.write("power_action: AF_UNIX unix domain sockets are not available on this platform\n")
            return 2
        allowed_uids = frozenset(args.allowed_uid) if args.allowed_uid else frozenset({get_dj_uid()})
        adapter = LocalPowerAdapter(state_file=args.state_file, dry_run=args.dry_run)
        serve_forever(args.socket_path, adapter, allowed_uids)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
