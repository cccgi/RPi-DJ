#!/usr/bin/env python3
"""RPi-DJ real Sway-apply wrapper and published effective-state file (ticket D3b).

This is the thin, real executable entry point that was missing between the
two already-verified pure/injected-I/O modules:

- ``tools/display_profile.py`` (ticket D2) -- ``resolve_profile()`` is pure:
  it takes parsed Sway ``get_outputs``/``get_inputs`` JSON plus a persisted
  state dict and returns a validated assignment. It never shells out.
- ``tools/apply_display_profile.py`` (ticket D3) -- ``build_apply_plan()`` is
  pure, and ``apply_profile()`` takes injected ``run_command``/``get_outputs``/
  ``get_tree`` callables precisely so a real caller can supply real Sway IPC
  calls. It never shells out itself either.

Neither module has ever called a real ``swaymsg`` socket, and nothing
published a file a future UI status widget could read. This module closes
both gaps, following this repository's standard plan/execute split: the
orchestration in :func:`run` is a thin wrapper around the two already-tested
pure/injected functions above; the only new logic here is (1) real
subprocess calls to ``swaymsg`` behind small, swappable callables, matching
the signatures ``resolve_profile``/``apply_profile`` already expect, and
(2) an atomic write of the resulting effective state.

Two persisted files are involved, with two different lifetimes:

- ``/var/lib/rpi-dj/display-profile-desired.json`` (default; override with
  ``--desired-state-path``) -- the operator's **persisted preference**
  (``desired`` profile, plus the ``role_by_serial``/``role_by_connector``/
  ``main_transform``/``browser_transform`` persisted-state shape
  ``resolve_profile()`` already reads -- see ``tools/display_profile.py``).
  This lives under ``/var/lib/rpi-dj`` (not ``/run``) because it must survive
  a reboot: the product contract requires "a missing cable does not erase
  the preference" and "on boot or hotplug, reapply the desired profile".
- ``/run/rpi-dj/display-profile-state.json`` (default; override with
  ``--runtime-state-path``) -- the **published effective state**: exactly
  the shape ``resolve_profile()`` returns (see
  ``spec/display-profiles.schema.json``) plus ``updated_at_ms`` and
  ``applied``. This is ephemeral (tmpfs, cleared on reboot) because it
  describes *this session's* actually-applied state, not a preference. A
  future U1 status widget reads this file to show live profile/fallback
  text; it is written fresh on every CLI invocation and never partially
  visible to a reader (atomic write via ``tools.contracts.write_json_atomic``,
  the same temp-file-then-``os.replace`` pattern already used throughout
  this repository, e.g. ``tools/media_ingest.py``, ``tools/power_action.py``).

User/privilege model: this CLI runs as the ``dj`` user -- the same user that
owns the live Sway session and its IPC socket (confirmed live on the
appliance: ``/run/user/1001/sway-ipc.1001.<pid>.sock`` is
``srwxrwxr-x dj:dj``). It needs no root and no privilege boundary, unlike
``tools/power_action.py`` (ticket P1), whose ``poweroff`` action crosses a
real privilege boundary into root. Nothing in this module invokes ``sudo``,
``systemctl``, or any setuid helper.

``swaymsg`` does **not** auto-discover its socket when ``$SWAYSOCK`` is
unset in the calling shell (verified live: running plain ``swaymsg`` as
``dj`` via ``sudo -u dj`` without ``$SWAYSOCK`` fails with "Unable to
retrieve socket path", even though exactly one Sway instance is running).
:func:`discover_sway_socket` does this discovery explicitly instead of
assuming the caller's environment has it set, then passes it to ``swaymsg``
via its own ``-s`` flag (verified live) rather than relying on environment
propagation.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
import glob
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

from tools import contracts
from tools.apply_display_profile import ApplyDisplayProfileError, apply_profile
from tools.display_profile import (
    DESIRED_PROFILES,
    PROFILE_AUTO,
    DisplayProfileError,
    resolve_profile,
)

DEFAULT_DESIRED_STATE_PATH = Path("/var/lib/rpi-dj/display-profile-desired.json")
DEFAULT_RUNTIME_STATE_PATH = Path("/run/rpi-dj/display-profile-state.json")
DEFAULT_TIMEOUT_S = 5.0

# The exact field order/shape tools/display_profile.py's resolve_profile()
# returns (see spec/display-profiles.schema.json). Used only to build the
# published runtime state record without inventing a divergent shape.
_ASSIGNMENT_FIELDS = (
    "desired",
    "effective",
    "main_output",
    "browser_output",
    "auxiliary_output",
    "main_transform",
    "browser_transform",
    "auxiliary_mode",
    "touch_identifier",
    "reason",
)


class ApplyDisplayProfileCliError(RuntimeError):
    """Raised for a CLI-level failure: no Sway socket, bad swaymsg output, etc.

    Never raised for an ordinary resolve/apply failure -- those are reported
    through the normal resolve_profile()/apply_profile() result shapes, same
    as the two modules this wraps.
    """

    def __init__(self, message: str, code: str = "APPLY_DISPLAY_PROFILE_CLI_ERROR") -> None:
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Real Sway IPC: thin, swappable, real subprocess calls only live here.
# ---------------------------------------------------------------------------


def discover_sway_socket(env: Mapping[str, str] | None = None) -> str:
    """Find the live Sway IPC socket path, the way swaymsg itself does not.

    Prefers ``$SWAYSOCK`` if the calling environment already sets it (e.g. a
    future systemd unit started inside the dj Sway session could export it).
    Otherwise globs ``/run/user/<uid>/sway-ipc.<uid>.*.sock`` -- the real
    live path pattern confirmed on the appliance -- and requires exactly one
    match; this never guesses between multiple candidates.
    """
    env = env if env is not None else os.environ
    sock = env.get("SWAYSOCK")
    if sock:
        return sock
    uid = os.getuid() if hasattr(os, "getuid") else None
    if uid is None:
        raise ApplyDisplayProfileCliError(
            "cannot discover Sway socket: no $SWAYSOCK and no POSIX getuid() available",
            code="NO_SWAY_SOCKET",
        )
    candidates = sorted(glob.glob(f"/run/user/{uid}/sway-ipc.{uid}.*.sock"))
    if not candidates:
        raise ApplyDisplayProfileCliError(
            f"no $SWAYSOCK set and no sway-ipc socket found under /run/user/{uid}",
            code="NO_SWAY_SOCKET",
        )
    if len(candidates) > 1:
        raise ApplyDisplayProfileCliError(
            f"multiple sway-ipc sockets found, ambiguous: {candidates}",
            code="AMBIGUOUS_SWAY_SOCKET",
        )
    return candidates[0]


def _swaymsg_query(sway_socket: str, message_type: str, timeout_s: float) -> Any:
    """Run one real ``swaymsg -t <message_type>`` query and parse its JSON."""
    try:
        completed = subprocess.run(
            ["swaymsg", "-s", sway_socket, "-t", message_type],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ApplyDisplayProfileCliError(
            f"swaymsg -t {message_type} failed to run: {exc}", code="SWAYMSG_EXEC_ERROR"
        ) from exc
    if completed.returncode != 0:
        raise ApplyDisplayProfileCliError(
            f"swaymsg -t {message_type} exited {completed.returncode}: {completed.stderr.strip()}",
            code="SWAYMSG_FAILED",
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ApplyDisplayProfileCliError(
            f"swaymsg -t {message_type} produced invalid JSON: {exc}", code="SWAYMSG_BAD_JSON"
        ) from exc


def make_real_get_outputs(sway_socket: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Callable[[], list[Any]]:
    return lambda: _swaymsg_query(sway_socket, "get_outputs", timeout_s)


def make_real_get_inputs(sway_socket: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Callable[[], list[Any]]:
    return lambda: _swaymsg_query(sway_socket, "get_inputs", timeout_s)


def make_real_get_tree(sway_socket: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Callable[[], Any]:
    return lambda: _swaymsg_query(sway_socket, "get_tree", timeout_s)


def make_real_run_command(sway_socket: str) -> Callable[[str, float], None]:
    """Build the real ``run_command(command, timeout_s)`` callable apply_profile() needs.

    Raises on a non-zero swaymsg exit or a timeout, exactly as
    ``tools.apply_display_profile.apply_profile``'s docstring requires so it
    can trigger its own rollback path. Never passes a wildcard or multiple
    commands in one call: each ``command`` string from
    ``build_apply_plan()`` is passed to swaymsg as a single argv element,
    the same explicit per-output-name strings D3 already builds and tests.
    """

    def run_command(command: str, timeout_s: float) -> None:
        try:
            completed = subprocess.run(
                ["swaymsg", "-s", sway_socket, command],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"swaymsg command timed out after {timeout_s}s: {command!r}") from exc
        except OSError as exc:
            raise RuntimeError(f"swaymsg command failed to run: {command!r}: {exc}") from exc
        if completed.returncode != 0:
            raise RuntimeError(
                f"swaymsg command exited {completed.returncode}: {command!r}: {completed.stderr.strip()}"
            )

    return run_command


# ---------------------------------------------------------------------------
# Persisted desired-profile state (survives reboot; /var/lib/rpi-dj).
# ---------------------------------------------------------------------------


def load_desired_state(path: Path) -> dict[str, Any]:
    """Load the persisted desired-profile state dict, or {} if absent/invalid.

    Never raises for a missing or malformed file -- a first boot or a
    corrupted file both fall back to an empty persisted state, which
    resolve_profile() already treats as "no persisted role assignments" and
    the CLI treats as "no persisted desired profile" (defaults to Auto).
    """
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_desired_state(path: Path, state: Mapping[str, Any]) -> None:
    """Atomically persist the desired-profile state (temp file + os.replace).

    Uses this repository's house atomic-write helper
    (``tools.contracts.write_json_atomic``), the same temp-file-then-
    ``os.replace`` pattern used by ``tools/media_ingest.py`` and
    ``tools/power_action.py``, so no reader ever observes a partially
    written file.
    """
    contracts.write_json_atomic(path, dict(state))


# ---------------------------------------------------------------------------
# Published effective-state file (/run/rpi-dj; ephemeral, this session only).
# ---------------------------------------------------------------------------


def build_runtime_state(
    assignment: Mapping[str, Any],
    applied: bool,
    now_ms: int,
) -> dict[str, Any]:
    """Build the exact publishable record a future U1 status widget reads.

    Pure function: reuses resolve_profile()'s own field shape verbatim (see
    spec/display-profiles.schema.json) and adds only `updated_at_ms` and
    `applied`, per this ticket -- never a divergent shape.
    """
    record: dict[str, Any] = {field: assignment.get(field) for field in _ASSIGNMENT_FIELDS}
    record["updated_at_ms"] = now_ms
    record["applied"] = bool(applied)
    return record


def publish_runtime_state(path: Path, record: Mapping[str, Any]) -> None:
    contracts.write_json_atomic(path, dict(record))


# ---------------------------------------------------------------------------
# Orchestration: thin glue between the two already-tested pure modules.
# ---------------------------------------------------------------------------


def run(
    *,
    desired_override: str | None,
    get_outputs: Callable[[], list[Any]],
    get_inputs: Callable[[], list[Any]],
    get_tree: Callable[[], Any],
    run_command: Callable[[str, float], None],
    load_desired: Callable[[], dict[str, Any]],
    save_desired: Callable[[dict[str, Any]], None],
    publish_state: Callable[[dict[str, Any]], None],
    now_ms: Callable[[], int],
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    """Resolve -> plan -> apply -> publish, with every I/O point injected.

    This is the orchestration tested by tests/test_apply_display_profile_cli.py
    with fake callables; main() below is the only place that wires in real
    swaymsg/filesystem calls. Never calls resolve_profile()/apply_profile()
    with anything but their existing, unmodified signatures.
    """
    persisted = load_desired()
    if not isinstance(persisted, dict):
        persisted = {}

    if desired_override is not None:
        persisted = dict(persisted)
        persisted["desired"] = desired_override
        save_desired(persisted)

    desired = persisted.get("desired")
    if desired not in DESIRED_PROFILES:
        desired = PROFILE_AUTO

    outputs = get_outputs()
    inputs = get_inputs()

    assignment = resolve_profile(desired, outputs, inputs, persisted)

    apply_result = apply_profile(assignment, run_command, get_outputs, get_tree, timeout_s)

    record = build_runtime_state(assignment, applied=bool(apply_result.get("ok")), now_ms=now_ms())
    publish_state(record)

    return {"assignment": assignment, "apply_result": apply_result, "published_state": record}


def _now_ms() -> int:
    return int(time.time() * 1000)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "RPi-DJ real Sway-apply wrapper (ticket D3b): resolves the persisted "
            "desired display profile against live Sway IPC, applies it, and "
            "publishes the effective state for a future UI status widget."
        )
    )
    parser.add_argument(
        "--desired",
        choices=DESIRED_PROFILES,
        default=None,
        help="Change and persist the desired profile. Omit to reapply the currently persisted desired profile.",
    )
    parser.add_argument("--desired-state-path", type=Path, default=DEFAULT_DESIRED_STATE_PATH)
    parser.add_argument("--runtime-state-path", type=Path, default=DEFAULT_RUNTIME_STATE_PATH)
    parser.add_argument("--sway-socket", default=None, help="Override Sway IPC socket path (skips auto-discovery).")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    args = parser.parse_args(argv)

    try:
        sway_socket = args.sway_socket or discover_sway_socket()

        result = run(
            desired_override=args.desired,
            get_outputs=make_real_get_outputs(sway_socket, args.timeout),
            get_inputs=make_real_get_inputs(sway_socket, args.timeout),
            get_tree=make_real_get_tree(sway_socket, args.timeout),
            run_command=make_real_run_command(sway_socket),
            load_desired=lambda: load_desired_state(args.desired_state_path),
            save_desired=lambda state: save_desired_state(args.desired_state_path, state),
            publish_state=lambda record: publish_runtime_state(args.runtime_state_path, record),
            now_ms=_now_ms,
            timeout_s=args.timeout,
        )
    except (ApplyDisplayProfileCliError, DisplayProfileError, ApplyDisplayProfileError) as exc:
        code = getattr(exc, "code", "APPLY_DISPLAY_PROFILE_CLI_ERROR")
        sys.stderr.write(f"apply_display_profile_cli error [{code}]: {exc}\n")
        return 1
    except contracts.ContractError as exc:
        sys.stderr.write(f"apply_display_profile_cli state-write error: {exc}\n")
        return 1

    print(json.dumps(result, indent=2))
    return 0 if result["apply_result"].get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
