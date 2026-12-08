"""Tests for the real Sway-apply CLI wrapper and published state file (D3b).

No live Sway IPC socket, no real subprocess, and no sleeps anywhere in this
file: every I/O point of ``tools.apply_display_profile_cli.run()`` is
injected with a fake, matching the style of
``tests/test_apply_display_profile.py``'s ``_FakeSway``. Real filesystem
paths (``/run/rpi-dj``, ``/var/lib/rpi-dj``) are never touched here; all
paths are ``tempfile``-backed.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools.apply_display_profile import AUXILIARY_APP_ID, BROWSER_APP_ID, MIXXX_APP_ID
from tools.apply_display_profile_cli import (
    ApplyDisplayProfileCliError,
    build_runtime_state,
    discover_sway_socket,
    load_desired_state,
    publish_runtime_state,
    run,
    save_desired_state,
)
from tools.display_profile import PROFILE_AUTO, PROFILE_DUAL15_WAVEFORM7, PROFILE_SINGLE15_WAVEFORM7


def _output_fixture(name: str, *, transform: str = "normal", width: int = 1920, height: int = 1080) -> dict:
    return {
        "name": name,
        "make": "PM1562",
        "model": "PM1562",
        "serial": "0x01010101",
        "active": True,
        "transform": transform,
        "current_mode": {"width": width, "height": height, "refresh": 60000},
    }


def _tree_fixture(placements: dict[str, str]) -> dict:
    outputs: dict[str, list[dict]] = {}
    for app_id, output_name in placements.items():
        outputs.setdefault(output_name, []).append(
            {"type": "con", "app_id": app_id, "visible": True, "nodes": [], "floating_nodes": []}
        )
    output_nodes = []
    for output_name, windows in outputs.items():
        output_nodes.append(
            {
                "type": "output",
                "name": output_name,
                "nodes": [{"type": "workspace", "name": "1", "nodes": windows, "floating_nodes": []}],
                "floating_nodes": [],
            }
        )
    return {"type": "root", "nodes": output_nodes, "floating_nodes": []}


class _FakeSway:
    """Deterministic fake Sway IPC matching tests/test_apply_display_profile.py's style."""

    def __init__(self, outputs: list[dict], tree: dict, fail_on: set[str] | None = None) -> None:
        self.outputs = outputs
        self.tree = tree
        self.fail_on = fail_on or set()
        self.run_calls: list[str] = []

    def get_outputs(self) -> list[dict]:
        return self.outputs

    def get_inputs(self) -> list[dict]:
        return []

    def get_tree(self) -> dict:
        return self.tree

    def run_command(self, command: str, timeout_s: float) -> None:
        self.run_calls.append(command)
        self.assertNoUnsafeCommand(command)
        for needle in self.fail_on:
            if needle in command:
                raise RuntimeError(f"simulated sway command failure: {command!r}")
        if "move to output" in command:
            for app_id in (MIXXX_APP_ID, BROWSER_APP_ID, AUXILIARY_APP_ID):
                if f'app_id="{app_id}"' in command:
                    target = command.split('output "')[1].split('"')[0]
                    placements = self._current_placements()
                    placements[app_id] = target
                    self.tree = _tree_fixture(placements)

    def assertNoUnsafeCommand(self, command: str) -> None:
        assert "output *" not in command, f"wildcard output command leaked through: {command!r}"
        assert command.strip() != "exit", f"swaymsg exit leaked through: {command!r}"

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


def _make_desired_store(initial: dict | None = None):
    state = {"value": dict(initial) if initial else {}}

    def load() -> dict:
        return dict(state["value"])

    def save(new_state: dict) -> None:
        state["value"] = dict(new_state)

    return state, load, save


class TestRunOrchestration(unittest.TestCase):
    def test_no_desired_override_reapplies_persisted_desired(self) -> None:
        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({}))
        state, load, save = _make_desired_store({"desired": PROFILE_SINGLE15_WAVEFORM7})
        published: list[dict] = []

        result = run(
            desired_override=None,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 1234567890,
        )

        self.assertEqual(result["assignment"]["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertTrue(result["apply_result"]["ok"])
        # Omitting --desired must never persist/overwrite the desired state.
        self.assertEqual(state["value"]["desired"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(len(published), 1)
        self.assertTrue(published[0]["applied"])
        self.assertEqual(published[0]["updated_at_ms"], 1234567890)
        self.assertEqual(published[0]["main_output"], "HDMI-A-1")

    def test_no_persisted_desired_defaults_to_auto(self) -> None:
        sway = _FakeSway(outputs=[_output_fixture("HDMI-A-1")], tree=_tree_fixture({}))
        _state, load, save = _make_desired_store(None)
        published: list[dict] = []

        result = run(
            desired_override=None,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 1,
        )
        # Auto with one landscape HDMI resolves to single15_waveform7.
        self.assertEqual(result["assignment"]["desired"], PROFILE_AUTO)
        self.assertEqual(result["assignment"]["effective"], PROFILE_SINGLE15_WAVEFORM7)

    def test_desired_override_persists_new_desired(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1"), _output_fixture("HDMI-A-2", transform="270")],
            tree=_tree_fixture({}),
        )
        state, load, save = _make_desired_store({"desired": PROFILE_SINGLE15_WAVEFORM7})
        published: list[dict] = []

        result = run(
            desired_override=PROFILE_DUAL15_WAVEFORM7,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 2,
        )
        self.assertEqual(state["value"]["desired"], PROFILE_DUAL15_WAVEFORM7)
        self.assertEqual(result["assignment"]["effective"], PROFILE_DUAL15_WAVEFORM7)
        self.assertTrue(result["apply_result"]["ok"])

    def test_sway_apply_failure_publishes_applied_false_with_resolved_assignment(self) -> None:
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1")],
            tree=_tree_fixture({MIXXX_APP_ID: "HDMI-A-1"}),
            fail_on={"fullscreen enable"},
        )
        _state, load, save = _make_desired_store({"desired": PROFILE_SINGLE15_WAVEFORM7})
        published: list[dict] = []

        result = run(
            desired_override=None,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 99,
        )
        self.assertFalse(result["apply_result"]["ok"])
        self.assertEqual(len(published), 1)
        self.assertFalse(published[0]["applied"])
        # The resolved assignment is still published even on apply failure.
        self.assertEqual(published[0]["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(published[0]["main_output"], "HDMI-A-1")

    def test_no_large_display_is_published_as_applied_true_with_no_commands(self) -> None:
        sway = _FakeSway(outputs=[], tree=_tree_fixture({}))
        _state, load, save = _make_desired_store({"desired": PROFILE_SINGLE15_WAVEFORM7})
        published: list[dict] = []

        result = run(
            desired_override=None,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 7,
        )
        self.assertTrue(result["apply_result"]["ok"])
        self.assertEqual(result["assignment"]["effective"], "no_large_display")
        self.assertEqual(sway.run_calls, [])
        self.assertTrue(published[0]["applied"])

    def test_never_calls_wildcard_output_or_exit(self) -> None:
        # Regression guard: the CLI wrapper must not bypass D3's own safety
        # invariant by constructing or forwarding any wildcard/exit command.
        sway = _FakeSway(
            outputs=[_output_fixture("HDMI-A-1"), _output_fixture("HDMI-A-2", transform="270")],
            tree=_tree_fixture({}),
        )
        _state, load, save = _make_desired_store({"desired": PROFILE_DUAL15_WAVEFORM7})
        published: list[dict] = []

        run(
            desired_override=None,
            get_outputs=sway.get_outputs,
            get_inputs=sway.get_inputs,
            get_tree=sway.get_tree,
            run_command=sway.run_command,
            load_desired=load,
            save_desired=save,
            publish_state=published.append,
            now_ms=lambda: 1,
        )
        for command in sway.run_calls:
            self.assertNotIn("output *", command)
            self.assertNotIn("exit", command)


class TestBuildRuntimeState(unittest.TestCase):
    def test_shape_matches_schema_fields_plus_updated_at_and_applied(self) -> None:
        assignment = {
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
            "extra_field_that_should_be_dropped": "nope",
        }
        record = build_runtime_state(assignment, applied=True, now_ms=42)
        self.assertNotIn("extra_field_that_should_be_dropped", record)
        self.assertEqual(record["updated_at_ms"], 42)
        self.assertIs(record["applied"], True)
        self.assertEqual(record["main_output"], "HDMI-A-1")
        self.assertEqual(record["reason"], "resolved single15_waveform7: main=HDMI-A-1")


def _portable_atomic_write(path: Path, obj: dict) -> None:
    """A temp-file-then-os.replace write usable in this cross-platform test.

    ``tools.contracts.write_json_atomic`` additionally fsyncs the destination
    *directory* file descriptor after the rename, which is the correct, more
    rigorous durability guarantee for the real Linux deployment target but is
    not supported by opening a directory with ``os.open(..., os.O_RDONLY)``
    on Windows (confirmed: this raises ``PermissionError`` even for a
    directory the test process just created and owns -- a platform
    limitation of Windows, not a bug in ``tools/contracts.py`` or in this
    module). These tests exercise ``save_desired_state``/``load_desired_state``'s
    own logic (what gets written, atomic temp-file-then-rename, no partial
    file ever visible) using this simpler cross-platform equivalent of the
    same pattern; the directory-fsync durability step itself is
    ``tools.contracts.write_json_atomic``'s existing, independently
    maintained responsibility and is exercised for real on the live Pi
    (Linux) in this ticket's live verification, not re-tested here.
    """
    import os
    import tempfile as _tempfile

    encoded = json.dumps(obj, sort_keys=True).encode("utf-8")
    fd, tmp_name = _tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


class TestPersistedDesiredStateAtomicIO(unittest.TestCase):
    def test_save_then_load_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "display-profile-desired.json"
            with mock.patch("tools.apply_display_profile_cli.contracts.write_json_atomic", _portable_atomic_write):
                save_desired_state(path, {"desired": PROFILE_DUAL15_WAVEFORM7, "role_by_connector": {"HDMI-A-1": "main"}})
            loaded = load_desired_state(path)
            self.assertEqual(loaded["desired"], PROFILE_DUAL15_WAVEFORM7)
            self.assertEqual(loaded["role_by_connector"], {"HDMI-A-1": "main"})

    def test_save_is_atomic_no_partial_file_left_behind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "display-profile-desired.json"
            with mock.patch("tools.apply_display_profile_cli.contracts.write_json_atomic", _portable_atomic_write):
                save_desired_state(path, {"desired": PROFILE_SINGLE15_WAVEFORM7})
            # No stray temp files left in the directory after a successful save.
            leftovers = [p for p in Path(tmp).iterdir() if p.name != path.name]
            self.assertEqual(leftovers, [])
            # File content is valid, complete JSON (never a half-write).
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["desired"], PROFILE_SINGLE15_WAVEFORM7)

    def test_save_delegates_to_house_atomic_write_helper(self) -> None:
        # Confirms save_desired_state actually uses the house
        # temp-file-then-os.replace helper (tools.contracts.write_json_atomic)
        # rather than a bespoke write path, per this ticket's requirement to
        # reuse the existing B1-style atomic-write convention.
        with mock.patch("tools.apply_display_profile_cli.contracts.write_json_atomic") as mocked:
            save_desired_state(Path("/var/lib/rpi-dj/display-profile-desired.json"), {"desired": "Auto"})
            mocked.assert_called_once_with(
                Path("/var/lib/rpi-dj/display-profile-desired.json"), {"desired": "Auto"}
            )

    def test_load_missing_file_returns_empty_dict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "does-not-exist.json"
            self.assertEqual(load_desired_state(path), {})

    def test_load_malformed_file_returns_empty_dict_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "display-profile-desired.json"
            path.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(load_desired_state(path), {})


class TestPublishRuntimeStateAtomicIO(unittest.TestCase):
    def test_publish_delegates_to_house_atomic_write_helper(self) -> None:
        with mock.patch("tools.apply_display_profile_cli.contracts.write_json_atomic") as mocked:
            record = {"effective": PROFILE_SINGLE15_WAVEFORM7, "applied": True, "updated_at_ms": 1}
            publish_runtime_state(Path("/run/rpi-dj/display-profile-state.json"), record)
            mocked.assert_called_once_with(Path("/run/rpi-dj/display-profile-state.json"), record)


class TestDiscoverSwaySocket(unittest.TestCase):
    def test_prefers_swaysock_env_var(self) -> None:
        sock = discover_sway_socket(env={"SWAYSOCK": "/run/user/1001/sway-ipc.1001.761.sock"})
        self.assertEqual(sock, "/run/user/1001/sway-ipc.1001.761.sock")

    def test_raises_cli_error_without_env_or_getuid(self) -> None:
        # No SWAYSOCK and (simulated) no way to glob a real /run/user/<uid>
        # path on this dev host -- must raise a typed error, never guess.
        with self.assertRaises(ApplyDisplayProfileCliError):
            discover_sway_socket(env={})


if __name__ == "__main__":
    unittest.main()
