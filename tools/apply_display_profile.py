#!/usr/bin/env python3
"""RPi-DJ Sway compositor application of a resolved display profile assignment.

This is ticket D3: it takes the validated assignment produced by
``tools/display_profile.py``'s ``resolve_profile()`` (ticket D2) and computes
the explicit, named Sway IPC commands needed to apply it, then applies them
through a thin, swappable executor with rollback on failure.

Mirrors this repository's standard plan-function / thin-executor split (see
``tools/media_mount.py``): ``build_apply_plan()`` is pure and side-effect
free, producing an ordered list of Sway command strings and the rollback
snapshot needed to undo them. ``apply_profile()`` is the thin executor: it
takes callables for running a Sway command and for querying ``get_tree``/
``get_outputs`` so it can be exercised in tests against fixtures, with no
real Sway IPC socket, no real Mixxx process, and no sleeps.

Hard constraints (see plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md,
ticket D3 and "Orchestrator rules"):

- Only explicit, per-output-name Sway commands are ever emitted. This module
  never constructs a wildcard ``output * transform ...`` command and never
  emits ``swaymsg exit``.
- The full Mixxx window is moved to ``main_output`` in every effective
  profile that has one. The same-process Browser window is moved to
  ``browser_output`` only when the effective profile is
  ``dual15_waveform7``. The waveform-only auxiliary window is moved to
  ``auxiliary_output`` only when the assignment sets one.
- A touch input is mapped only to ``auxiliary_output``, and only when both
  ``touch_identifier`` and ``auxiliary_output`` are set. This module never
  emits a command mapping touch to the main or Browser output, and never
  emits a global ``input "type:touch" { map_to_output ... }`` override from
  here (that static default lives in ``rootfs/etc/rpi-dj/sway.conf``,
  because this hardware has exactly one touch-capable panel, the DSI
  auxiliary). This is a deliberate fix for the historical touch-coordinate
  bug recorded in docs/ORCHESTRATION-PROGRESS.md (steps 9-10), where an
  *unmapped* touch input spanned the combined multi-output desktop and
  landed on the wrong screen -- never repeat that by mapping touch to a
  Browser/main output or leaving it unmapped when an auxiliary is active.
- ``apply_profile()`` never issues any audio or Mixxx-process command. On a
  Sway command failure or a timeout, it restores the prior per-output
  transform and prior per-window output assignment captured before the
  first command ran, and returns a failure result; it never kills Mixxx or
  the audio engine to fix window placement.
- A successful apply is only reported once ``get_tree`` confirms the main
  Mixxx window is visible on ``main_output`` and, when ``browser_output`` is
  set, the Browser window is visible there too.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import json
import sys
from typing import Any

from tools.display_profile import PROFILE_DUAL15_WAVEFORM7

# Wayland app_ids this module places. The Browser app_id matches the one
# already deployed in rootfs/etc/rpi-dj/sway.conf; which process actually
# implements that window is ticket B1's responsibility, not this module's --
# tools/portrait_browser.py is a temporary diagnostic only (see
# docs/ORCHESTRATION-PROGRESS.md) and must never be treated here as the
# permanent Browser architecture.
MIXXX_APP_ID = "org.mixxx.Mixxx"
MIXXX_TITLE_CRITERION = "^Mixxx$"
BROWSER_APP_ID = "rpi-dj-browser"
AUXILIARY_APP_ID = "rpi-dj-auxiliary"

DEFAULT_TIMEOUT_S = 5.0


class ApplyDisplayProfileError(RuntimeError):
    """Raised for a malformed assignment or an apply failure after rollback."""

    def __init__(self, message: str, code: str = "APPLY_DISPLAY_PROFILE_ERROR") -> None:
        super().__init__(message)
        self.code = code


def _criteria(app_id: str, title: str | None = None) -> str:
    if title:
        return f'[app_id="{app_id}" title="{title}"]'
    return f'[app_id="{app_id}"]'


@dataclass(frozen=True)
class ApplyPlan(Mapping):
    """Immutable, pure plan of Sway commands for one resolved assignment."""

    commands: list[str]
    visibility_checks: list[dict[str, str]]
    effective: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "commands": list(self.commands),
            "visibility_checks": [dict(v) for v in self.visibility_checks],
            "effective": self.effective,
        }

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key)

    def __iter__(self):
        yield from ("commands", "visibility_checks", "effective")

    def __len__(self) -> int:
        return 3


def build_apply_plan(assignment: Mapping[str, Any]) -> ApplyPlan:
    """Build the ordered, explicit Sway command list for a D2 assignment.

    Pure function: no I/O, no subprocess calls, no Sway IPC socket access.
    Never emits a wildcard ``output *`` command or ``swaymsg exit``.
    """
    main_output = assignment.get("main_output")
    browser_output = assignment.get("browser_output")
    auxiliary_output = assignment.get("auxiliary_output")
    main_transform = assignment.get("main_transform")
    browser_transform = assignment.get("browser_transform")
    touch_identifier = assignment.get("touch_identifier")
    effective = assignment.get("effective")

    commands: list[str] = []
    visibility_checks: list[dict[str, str]] = []

    if main_output:
        commands.append(f'output "{main_output}" transform {main_transform or "normal"}')
        commands.append(f'{_criteria(MIXXX_APP_ID, MIXXX_TITLE_CRITERION)} move to output "{main_output}"')
        commands.append(f'{_criteria(MIXXX_APP_ID, MIXXX_TITLE_CRITERION)} fullscreen enable')
        visibility_checks.append({"app_id": MIXXX_APP_ID, "output": main_output})

    if browser_output and effective == PROFILE_DUAL15_WAVEFORM7:
        commands.append(f'output "{browser_output}" transform {browser_transform or "270"}')
        commands.append(f'{_criteria(BROWSER_APP_ID)} move to output "{browser_output}"')
        commands.append(f'{_criteria(BROWSER_APP_ID)} fullscreen enable')
        visibility_checks.append({"app_id": BROWSER_APP_ID, "output": browser_output})

    if auxiliary_output:
        commands.append(f'{_criteria(AUXILIARY_APP_ID)} move to output "{auxiliary_output}"')
        commands.append(f'{_criteria(AUXILIARY_APP_ID)} fullscreen enable')
        visibility_checks.append({"app_id": AUXILIARY_APP_ID, "output": auxiliary_output})
        if touch_identifier:
            # Touch is mapped ONLY to the auxiliary surface, never main or
            # browser, and only by this exact device identifier -- never a
            # wildcard "type:touch" override from this module.
            commands.append(f'input "{touch_identifier}" map_to_output "{auxiliary_output}"')

    return ApplyPlan(commands=commands, visibility_checks=visibility_checks, effective=effective)


@dataclass(frozen=True)
class RollbackSnapshot(Mapping):
    """Prior output transforms and window->output assignments to restore on failure."""

    output_transforms: dict[str, str]
    window_outputs: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "output_transforms": dict(self.output_transforms),
            "window_outputs": dict(self.window_outputs),
        }

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key)

    def __iter__(self):
        yield from ("output_transforms", "window_outputs")

    def __len__(self) -> int:
        return 2


def _find_output_for_node(node: Any, target_app_id: str, current_output: str | None = None) -> str | None:
    """Walk a get_tree-shaped node, returning the output name hosting target_app_id."""
    if not isinstance(node, dict):
        return None
    node_type = node.get("type")
    next_output = node.get("name") if node_type == "output" else current_output
    if node.get("app_id") == target_app_id and next_output:
        return next_output
    for child_key in ("nodes", "floating_nodes"):
        children = node.get(child_key)
        if not isinstance(children, list):
            continue
        for child in children:
            found = _find_output_for_node(child, target_app_id, next_output)
            if found:
                return found
    return None


def capture_rollback_snapshot(
    outputs: list[Any],
    tree: Any,
    watched_app_ids: list[str],
) -> RollbackSnapshot:
    """Pure function: capture prior output transforms and window placements.

    Only records state for outputs that are present and for app_ids actually
    found in the tree, so a failed apply restores exactly what existed
    before, never inventing placements for windows that were not there.
    """
    output_transforms: dict[str, str] = {}
    for item in outputs:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        transform = item.get("transform")
        if isinstance(name, str) and name and isinstance(transform, str) and transform:
            output_transforms[name] = transform

    window_outputs: dict[str, str] = {}
    for app_id in watched_app_ids:
        found = _find_output_for_node(tree, app_id)
        if found:
            window_outputs[app_id] = found

    return RollbackSnapshot(output_transforms=output_transforms, window_outputs=window_outputs)


def build_rollback_commands(snapshot: Mapping[str, Any]) -> list[str]:
    """Pure function: turn a rollback snapshot back into explicit Sway commands.

    Never emits a wildcard ``output *`` command.
    """
    commands: list[str] = []
    for output_name, transform in snapshot.get("output_transforms", {}).items():
        commands.append(f'output "{output_name}" transform {transform}')
    for app_id, output_name in snapshot.get("window_outputs", {}).items():
        commands.append(f'[app_id="{app_id}"] move to output "{output_name}"')
    return commands


def _node_visible_on_output(node: Any, target_app_id: str, target_output: str, current_output: str | None = None) -> bool:
    if not isinstance(node, dict):
        return False
    node_type = node.get("type")
    next_output = node.get("name") if node_type == "output" else current_output
    if node.get("app_id") == target_app_id:
        visible = node.get("visible", True)
        return bool(visible) and next_output == target_output
    for child_key in ("nodes", "floating_nodes"):
        children = node.get(child_key)
        if not isinstance(children, list):
            continue
        for child in children:
            if _node_visible_on_output(child, target_app_id, target_output, next_output):
                return True
    return False


def _visibility_satisfied(tree: Any, checks: list[dict[str, str]]) -> bool:
    return all(_node_visible_on_output(tree, c["app_id"], c["output"]) for c in checks)


def apply_profile(
    assignment: Mapping[str, Any],
    run_command: Callable[[str, float], None],
    get_outputs: Callable[[], list[Any]],
    get_tree: Callable[[], Any],
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    """Apply a resolved D2 assignment via Sway IPC, with rollback on failure.

    ``run_command(command, timeout_s)`` must raise on failure or timeout
    (e.g. a non-zero swaymsg exit or a timeout exception); this function
    does not inspect return codes itself, only exceptions. ``get_outputs``
    and ``get_tree`` are zero-argument callables returning parsed JSON, so
    this function never opens a socket itself and is fully testable against
    fixtures.

    Never raises for an ordinary Sway command failure: that path is caught,
    rolled back, and reported in the returned dict's ``ok``/``error`` fields.
    Only raises ``ApplyDisplayProfileError`` for a malformed assignment.
    Never issues any audio or Mixxx-process command; Mixxx/audio are left
    completely untouched by this function in every path.
    """
    if not isinstance(assignment, Mapping):
        raise ApplyDisplayProfileError("assignment must be a mapping", code="INVALID_ASSIGNMENT")

    plan = build_apply_plan(assignment)

    if not plan.commands:
        # e.g. effective == no_large_display: nothing to place, nothing to
        # roll back, audio/session untouched.
        return {
            "ok": True,
            "effective": plan.effective,
            "applied_commands": [],
            "error": None,
        }

    watched_app_ids = [MIXXX_APP_ID, BROWSER_APP_ID, AUXILIARY_APP_ID]
    prior_outputs = get_outputs()
    prior_tree = get_tree()
    snapshot = capture_rollback_snapshot(prior_outputs, prior_tree, watched_app_ids)

    applied: list[str] = []
    failure: str | None = None

    for command in plan.commands:
        try:
            run_command(command, timeout_s)
            applied.append(command)
        except Exception as exc:  # noqa: BLE001 - any executor failure triggers rollback
            failure = f"command failed: {command!r}: {exc}"
            break

    if failure is None:
        try:
            new_tree = get_tree()
        except Exception as exc:  # noqa: BLE001
            failure = f"post-apply get_tree failed: {exc}"
        else:
            if not _visibility_satisfied(new_tree, plan.visibility_checks):
                failure = "main/browser window did not become visible on the target output"

    if failure is None:
        return {
            "ok": True,
            "effective": plan.effective,
            "applied_commands": applied,
            "error": None,
        }

    rollback_commands = build_rollback_commands(snapshot.to_dict())
    rollback_errors: list[str] = []
    for command in rollback_commands:
        try:
            run_command(command, timeout_s)
        except Exception as exc:  # noqa: BLE001 - best-effort rollback, keep going
            rollback_errors.append(f"rollback command failed: {command!r}: {exc}")

    return {
        "ok": False,
        "effective": plan.effective,
        "applied_commands": applied,
        "error": failure,
        "rollback_commands": rollback_commands,
        "rollback_errors": rollback_errors,
    }


def _load_json_arg(value: str) -> Any:
    from pathlib import Path

    path = Path(value)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(value)


def main(argv: list[str] | None = None) -> int:
    """CLI wrapper: print the pure plan for a given assignment. Does not apply it.

    Real application against a live Sway socket is intentionally not wired
    into this CLI: this repository is not deploying to the Pi from this
    ticket (see plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md orchestrator
    rules). A future privileged caller supplies real run_command/get_outputs/
    get_tree callables to apply_profile() directly.
    """
    parser = argparse.ArgumentParser(
        description="RPi-DJ display profile Sway apply-plan preview (plan only; does not apply)"
    )
    parser.add_argument("--assignment", required=True, help="Path to a D2 resolve_profile() JSON result, or raw JSON")
    args = parser.parse_args(argv)

    try:
        assignment = _load_json_arg(args.assignment)
        plan = build_apply_plan(assignment)
        print(json.dumps(plan.to_dict(), indent=2))
        return 0
    except ApplyDisplayProfileError as exc:
        sys.stderr.write(f"apply_display_profile error [{exc.code}]: {exc}\n")
        return 1
    except (json.JSONDecodeError, OSError) as exc:
        sys.stderr.write(f"apply_display_profile input error: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
