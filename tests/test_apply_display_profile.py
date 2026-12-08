"""Tests for the RPi-DJ Sway compositor display-profile apply/rollback tool.

Fixtures model the real ``swaymsg -t get_outputs``/``swaymsg -t get_tree``
JSON shapes captured live against the appliance and recorded in
docs/ORCHESTRATION-PROGRESS.md (HDMI-A-1 as a PM1562 1920x1080 panel,
DSI-2 as the 800x480 official 7-inch panel, org.mixxx.Mixxx and
rpi-dj-browser as real deployed app_ids). No live Sway IPC socket, no real
subprocess, and no sleeps are used anywhere in this file.
"""
from __future__ import annotations

import unittest

from tools.apply_display_profile import (
    AUXILIARY_APP_ID,
    BROWSER_APP_ID,
    MIXXX_APP_ID,
    ApplyDisplayProfileError,
    apply_profile,
    build_apply_plan,
    build_rollback_commands,
    capture_rollback_snapshot,
)
from tools.display_profile import (
    PROFILE_DUAL15_WAVEFORM7,
    PROFILE_NO_LARGE_DISPLAY,
    PROFILE_SINGLE15_ONLY,
    PROFILE_SINGLE15_WAVEFORM7,
)


def _assignment(**overrides) -> dict:
    base = {
        "desired": PROFILE_SINGLE15_WAVEFORM7,
        "effective": PROFILE_SINGLE15_WAVEFORM7,
        "main_output": "HDMI-A-1",
        "browser_output": None,
        "auxiliary_output": None,
        "main_transform": "normal",
        "browser_transform": None,
        "auxiliary_mode": None,
        "touch_identifier": None,
        "reason": "resolved single15_waveform7: main=HDMI-A-1",
    }
    base.update(overrides)
    return base


def _output_fixture(name: str, *, transform: str = "normal", width: int = 1920, height: int = 1080) -> dict:
    return {
        "name": name,
        "make": "PM1562",
        "model": "PM1562",
        "serial": "0x1",
        "active": True,
        "transform": transform,
        "current_mode": {"width": width, "height": height, "refresh": 60000},
        "rect": {"x": 0, "y": 0, "width": width, "height": height},
    }


def _leaf(app_id: str, *, visible: bool = True) -> dict:
    return {"type": "con", "app_id": app_id, "visible": visible, "nodes": [], "floating_nodes": []}


def _tree_fixture(placements: dict[str, str], *, visible: bool = True) -> dict:
    """Build a get_tree-shaped fixture placing each app_id on its output name.

    ``placements`` maps app_id -> output name. Matches the real captured
    shape: root -> nodes (outputs) -> nodes (workspaces) -> nodes (windows).
    """
    outputs: dict[str, list[dict]] = {}
    for app_id, output_name in placements.items():
        outputs.setdefault(output_name, []).append(_leaf(app_id, visible=visible))

    output_nodes = []
    for output_name, windows in outputs.items():
        output_nodes.append(
            {
                "type": "output",
                "name": output_name,
                "nodes": [
                    {
                        "type": "workspace",
                        "name": "1",
                        "nodes": windows,
                        "floating_nodes": [],
                    }
                ],
                "floating_nodes": [],
            }
        )
    return {"type": "root", "nodes": output_nodes, "floating_nodes": []}


class _FakeSway:
    """Deterministic fake Sway IPC: no socket, no subprocess, no sleeps."""

    def __init__(self, outputs: list[dict], tree: dict, fail_on: set[str] | None = None) -> None:
        self.outputs = outputs
        self.tree = tree
        self.fail_on = fail_on or set()
        self.run_calls: list[str] = []

    def get_outputs(self) -> list[dict]:
        return self.outputs

    def get_tree(self) -> dict:
        return self.tree

    def run_command(self, command: str, timeout_s: float) -> None:
        self.run_calls.append(command)
        for needle in self.fail_on:
            if needle in command:
                raise RuntimeError(f"simulated sway command failure: {command!r}")
        # Simulate the compositor actually applying placement commands by
        # updating self.tree, so a post-apply get_tree() call reflects it.
        if "move to output" in command:
            for app_id in (MIXXX_APP_ID, BROWSER_APP_ID, AUXILIARY_APP_ID):
                if f'app_id="{app_id}"' in command:
                    target = command.split('output "')[1].split('"')[0]
                    self.tree = _tree_fixture(self._current_placements() | {app_id: target})

    def _current_placements(self) -> dict[str, str]:
        placements: dict[str, str] = {}
        for output_node in self.tree.get("nodes", []):
            output_name = output_node.get("name")
            for ws in output_node.get("nodes", []):
                for win in ws.get("nodes", []):
                    app_id = win.get("app_id")
                    if app_id:
                        placements[app_id] = output_name
        return placements


class TestBuildApplyPlan(unittest.TestCase):
    def test_single15_waveform7_moves_only_main(self) -> None:
        plan = build_apply_plan(_assignment())
        self.assertTrue(any("move to output" in c and MIXXX_APP_ID in c for c in plan.commands))
        self.assertFalse(any(BROWSER_APP_ID in c for c in plan.commands))
        self.assertFalse(any(AUXILIARY_APP_ID in c for c in plan.commands))
        self.assertEqual(plan.visibility_checks, [{"app_id": MIXXX_APP_ID, "output": "HDMI-A-1"}])

    def test_dual15_waveform7_moves_main_and_browser(self) -> None:
        assignment = _assignment(
            effective=PROFILE_DUAL15_WAVEFORM7,
            desired=PROFILE_DUAL15_WAVEFORM7,
            browser_output="HDMI-A-2",
            browser_transform="270",
        )
        plan = build_apply_plan(assignment)
        self.assertTrue(any(BROWSER_APP_ID in c and "HDMI-A-2" in c for c in plan.commands))
        self.assertTrue(any(MIXXX_APP_ID in c and "HDMI-A-1" in c for c in plan.commands))
        self.assertEqual(
            plan.visibility_checks,
            [
                {"app_id": MIXXX_APP_ID, "output": "HDMI-A-1"},
                {"app_id": BROWSER_APP_ID, "output": "HDMI-A-2"},
            ],
        )

    def test_browser_output_ignored_when_effective_is_not_dual(self) -> None:
        # A stray browser_output on a non-dual effective profile (should not
        # happen from D2, but this module must not trust it blindly) must
        # never produce a Browser placement command.
        assignment = _assignment(browser_output="HDMI-A-2", browser_transform="270")
        plan = build_apply_plan(assignment)
        self.assertFalse(any(BROWSER_APP_ID in c for c in plan.commands))

    def test_auxiliary_moves_waveform_window_and_maps_touch_only_there(self) -> None:
        assignment = _assignment(
            auxiliary_output="DSI-2",
            auxiliary_mode="waveform",
            touch_identifier="11-0038 generic ft5x06 (00)",
        )
        plan = build_apply_plan(assignment)
        aux_commands = [c for c in plan.commands if AUXILIARY_APP_ID in c]
        self.assertTrue(aux_commands)
        self.assertTrue(any("DSI-2" in c for c in aux_commands))

        touch_commands = [c for c in plan.commands if c.startswith("input ")]
        self.assertEqual(len(touch_commands), 1)
        self.assertIn("DSI-2", touch_commands[0])
        self.assertIn("11-0038 generic ft5x06 (00)", touch_commands[0])
        # Touch must never be mapped to main or browser.
        self.assertNotIn("HDMI-A-1", touch_commands[0])

    def test_no_touch_command_without_touch_identifier(self) -> None:
        assignment = _assignment(auxiliary_output="DSI-2", auxiliary_mode="waveform")
        plan = build_apply_plan(assignment)
        self.assertFalse(any(c.startswith("input ") for c in plan.commands))

    def test_no_large_display_produces_empty_plan(self) -> None:
        assignment = _assignment(
            desired=PROFILE_NO_LARGE_DISPLAY,
            effective=PROFILE_NO_LARGE_DISPLAY,
            main_output=None,
            main_transform=None,
            reason="no_large_display",
        )
        plan = build_apply_plan(assignment)
        self.assertEqual(plan.commands, [])
        self.assertEqual(plan.visibility_checks, [])

    def test_single15_only_never_emits_auxiliary_commands(self) -> None:
        assignment = _assignment(desired=PROFILE_SINGLE15_ONLY, effective=PROFILE_SINGLE15_ONLY)
        plan = build_apply_plan(assignment)
        self.assertFalse(any(AUXILIARY_APP_ID in c for c in plan.commands))

    def test_never_emits_wildcard_output_or_exit(self) -> None:
        assignment = _assignment(
            effective=PROFILE_DUAL15_WAVEFORM7,
            desired=PROFILE_DUAL15_WAVEFORM7,
            browser_output="HDMI-A-2",
            browser_transform="270",
            auxiliary_output="DSI-2",
            auxiliary_mode="waveform",
            touch_identifier="11-0038 generic ft5x06 (00)",
        )
        plan = build_apply_plan(assignment)
        for command in plan.commands:
            self.assertNotIn("output *", command)
            self.assertNotIn("exit", command)

    def test_never_emits_audio_or_mixxx_process_commands(self) -> None:
        assignment = _assignment(
            effective=PROFILE_DUAL15_WAVEFORM7,
            desired=PROFILE_DUAL15_WAVEFORM7,
            browser_output="HDMI-A-2",
            browser_transform="270",
            auxiliary_output="DSI-2",
            auxiliary_mode="waveform",
            touch_identifier="11-0038 generic ft5x06 (00)",
        )
        plan = build_apply_plan(assignment)
        for command in plan.commands:
            self.assertNotIn("systemctl", command)
            self.assertNotIn("kill", command)
            self.assertNotIn("pkill", command)


class TestRollbackSnapshot(unittest.TestCase):
    def test_captures_prior_transforms_and_window_placements(self) -> None:
        outputs = [_output_fixture("HDMI-A-1", transform="normal"), _output_fixture("HDMI-A-2", transform="270")]
        tree = _tree_fixture({MIXXX_APP_ID: "HDMI-A-1", BROWSER_APP_ID: "HDMI-A-2"})
        snapshot = capture_rollback_snapshot(outputs, tree, [MIXXX_APP_ID, BROWSER_APP_ID, AUXILIARY_APP_ID])
        self.assertEqual(snapshot.output_transforms, {"HDMI-A-1": "normal", "HDMI-A-2": "270"})
        self.assertEqual(snapshot.window_outputs, {MIXXX_APP_ID: "HDMI-A-1", BROWSER_APP_ID: "HDMI-A-2"})

    def test_missing_windows_are_not_invented(self) -> None:
        outputs = [_output_fixture("HDMI-A-1")]
        tree = _tree_fixture({MIXXX_APP_ID: "HDMI-A-1"})
        snapshot = capture_rollback_snapshot(outputs, tree, [MIXXX_APP_ID, BROWSER_APP_ID, AUXILIARY_APP_ID])
        self.assertEqual(snapshot.window_outputs, {MIXXX_APP_ID: "HDMI-A-1"})
        self.assertNotIn(BROWSER_APP_ID, snapshot.window_outputs)

    def test_build_rollback_commands_never_uses_wildcard(self) -> None:
        snapshot = {
            "output_transforms": {"HDMI-A-1": "normal", "HDMI-A-2": "270"},
            "window_outputs": {MIXXX_APP_ID: "HDMI-A-1"},
        }
        commands = build_rollback_commands(snapshot)
        self.assertTrue(any('output "HDMI-A-1" transform normal' == c for c in commands))
        self.assertTrue(any('output "HDMI-A-2" transform 270' == c for c in commands))
        for command in commands:
            self.assertNotIn("output *", command)


class TestApplyProfileSuccess(unittest.TestCase):
    def test_single15_waveform7_apply_succeeds_and_confirms_visibility(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1")],
            tree=_tree_fixture({}),
        )
        result = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertTrue(result["ok"])
        self.assertIsNone(result["error"])
        self.assertTrue(result["applied_commands"])

    def test_dual15_waveform7_apply_moves_main_and_browser(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1"), _output_fixture("HDMI-A-2", transform="270")],
            tree=_tree_fixture({}),
        )
        assignment = _assignment(
            effective=PROFILE_DUAL15_WAVEFORM7,
            desired=PROFILE_DUAL15_WAVEFORM7,
            browser_output="HDMI-A-2",
            browser_transform="270",
        )
        result = apply_profile(assignment, sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertTrue(result["ok"])
        placements = sway._current_placements()
        self.assertEqual(placements[MIXXX_APP_ID], "HDMI-A-1")
        self.assertEqual(placements[BROWSER_APP_ID], "HDMI-A-2")

    def test_no_large_display_is_a_no_op_and_touches_nothing(self) -> None:
        sway = _FakeSway(outputs=[], tree=_tree_fixture({}))
        assignment = _assignment(
            desired=PROFILE_NO_LARGE_DISPLAY,
            effective=PROFILE_NO_LARGE_DISPLAY,
            main_output=None,
            main_transform=None,
        )
        result = apply_profile(assignment, sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertTrue(result["ok"])
        self.assertEqual(result["applied_commands"], [])
        self.assertEqual(sway.run_calls, [])

    def test_is_idempotent_when_called_twice(self) -> None:
        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({}))
        first = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        second = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])


class TestApplyProfileFailureAndRollback(unittest.TestCase):
    def test_command_failure_triggers_rollback_and_reports_error(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1", transform="normal")],
            tree=_tree_fixture({MIXXX_APP_ID: "HDMI-A-1"}),
            fail_on={"fullscreen enable"},
        )
        result = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertFalse(result["ok"])
        self.assertIsNotNone(result["error"])
        self.assertIn("rollback_commands", result)
        # The prior transform/placement must be the ones restored.
        self.assertTrue(any("HDMI-A-1" in c and "transform normal" in c for c in result["rollback_commands"]))

    def test_timeout_like_exception_triggers_rollback(self) -> None:
        class _Boom(Exception):
            pass

        def run_command(command: str, timeout_s: float) -> None:
            if "move to output" in command:
                raise _Boom("simulated timeout")

        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({MIXXX_APP_ID: "HDMI-A-1"}))
        result = apply_profile(_assignment(), run_command, sway.get_outputs, sway.get_tree)
        self.assertFalse(result["ok"])
        self.assertIn("simulated timeout", result["error"])

    def test_visibility_not_confirmed_triggers_rollback(self) -> None:
        # Commands "succeed" (no exception) but the window never actually
        # becomes visible on the target output -- must still be treated as
        # a failure and rolled back, never reported as success.
        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({}))
        sway.run_command = lambda command, timeout_s: sway.run_calls.append(command)  # no-op, tree never updates
        result = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertFalse(result["ok"])
        self.assertIn("visible", result["error"])

    def test_rollback_never_touches_audio_or_mixxx_process(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1")],
            tree=_tree_fixture({MIXXX_APP_ID: "HDMI-A-1"}),
            fail_on={"fullscreen enable"},
        )
        result = apply_profile(_assignment(), sway.run_command, sway.get_outputs, sway.get_tree)
        for command in result["rollback_commands"]:
            self.assertNotIn("systemctl", command)
            self.assertNotIn("kill", command)
            self.assertNotIn("mixxx_resident", command)

    def test_rollback_errors_are_collected_not_raised(self) -> None:
        def always_fail(command: str, timeout_s: float) -> None:
            raise RuntimeError(f"always fails: {command}")

        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({MIXXX_APP_ID: "HDMI-A-1"}))
        result = apply_profile(_assignment(), always_fail, sway.get_outputs, sway.get_tree)
        self.assertFalse(result["ok"])
        self.assertTrue(result["rollback_errors"])


class TestApplyProfileContractErrors(unittest.TestCase):
    def test_non_mapping_assignment_raises(self) -> None:
        sway = _FakeSway(outputs=[], tree=_tree_fixture({}))
        with self.assertRaises(ApplyDisplayProfileError) as ctx:
            apply_profile(["not", "a", "mapping"], sway.run_command, sway.get_outputs, sway.get_tree)
        self.assertEqual(ctx.exception.code, "INVALID_ASSIGNMENT")


if __name__ == "__main__":
    unittest.main()
