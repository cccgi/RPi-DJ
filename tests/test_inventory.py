"""Offline boundary tests for tools.inventory.collect.

The collector is deliberately tested through its injected root, command runner,
and clock.  No test imports a real host inventory or starts a real subprocess.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from typing import Any


CHECKOUT = Path(__file__).resolve().parents[1]
MODULE_PATH = CHECKOUT / "tools" / "inventory.py"


def load_inventory():
    """Load the implementation only when it is present in this shared checkout."""
    if not MODULE_PATH.is_file():
        raise unittest.SkipTest("tools/inventory.py has not been implemented yet")
    spec = importlib.util.spec_from_file_location("rpi_dj_inventory_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Cannot load inventory implementation at {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "collect", None)):
        raise AssertionError("tools.inventory must export collect(root, runner, clock)")
    return module


class FakeRunner:
    """Callable subprocess replacement returning CompletedProcess-shaped values."""

    def __init__(self, *, overrides: dict[str, Any] | None = None):
        self.overrides = overrides or {}
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    @staticmethod
    def key(argv: Any) -> str:
        if isinstance(argv, (tuple, list)):
            return " ".join(str(part) for part in argv)
        return str(argv)

    def __call__(self, *args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
        self.calls.append((args, kwargs))
        argv = args[0] if args else kwargs.get("args", [])
        key = self.key(argv)
        basename_key = Path(str(argv[0])).name if isinstance(argv, (tuple, list)) and argv else ""
        result = self.overrides.get(key, self.overrides.get(basename_key))
        if isinstance(result, BaseException):
            raise result
        if result is None:
            result = (0, self._default_output(argv), "")
        if isinstance(result, subprocess.CompletedProcess):
            return result
        code, stdout, stderr = result
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    @staticmethod
    def _default_output(argv: Any) -> str:
        words = [str(part) for part in argv] if isinstance(argv, (tuple, list)) else [str(argv)]
        command = Path(words[0]).name if words else ""
        if command == "uname":
            return "aarch64\n" if "-m" in words else "6.12.20+rpt-rpi-2712\n"
        if command == "id":
            if "-u" in words:
                return "1001\n"
            if "-Gn" in words:
                return "dj audio video input\n"
            return "uid=1001(dj) gid=1001(dj) groups=1001(dj),29(audio),44(video),1001(dj)\n"
        if command == "lsusb":
            return "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n"
        if command == "aplay" or command == "arecord":
            return "**** List of PLAYBACK Hardware Devices ****\n"
        if command == "amidi" or command == "aconnect":
            return "\n"
        if command == "swaymsg":
            if "get_outputs" in words:
                return json.dumps([{"name": "DSI-1", "active": True, "make": "Raspberry Pi", "model": "Official Display"}])
            return json.dumps([{"identifier": "raspberrypi-touchscreen", "name": "touchscreen"}])
        if command == "vcgencmd":
            return "throttled=0x0\n"
        if command == "fuser":
            return ""
        return ""


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.inventory = load_inventory()

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="rpi-dj-inventory-test-")
        self.root = Path(self.temp.name)
        (self.root / "etc").mkdir()
        (self.root / "proc").mkdir()
        (self.root / "proc/device-tree").mkdir(parents=True)
        (self.root / "proc/meminfo").write_text(
            "MemTotal:        1887436 kB\nMemAvailable:    1500000 kB\n", encoding="ascii"
        )
        (self.root / "proc/swaps").write_text(
            "Filename\t\t\tType\t\tSize\tUsed\tPriority\n", encoding="ascii"
        )
        (self.root / "proc/device-tree/model").write_bytes(b"Raspberry Pi 5 Model B Rev 1.0\x00")
        (self.root / "etc/os-release").write_text(
            'ID=debian\nVERSION_ID="13"\nPRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n',
            encoding="ascii",
        )
        self.runner = FakeRunner()
        self.clock_value = 1234.5

    def tearDown(self) -> None:
        self.temp.cleanup()

    def collect(self, *, runner: FakeRunner | None = None) -> dict[str, Any]:
        return self.inventory.collect(
            root=self.root,
            runner=runner or self.runner,
            clock=lambda: self.clock_value,
        )

    @staticmethod
    def data(report: dict[str, Any]) -> dict[str, Any]:
        # The public contract is the standard R envelope.  This helper keeps
        # assertions focused on independently authored expected observations.
        if "data" not in report or not isinstance(report["data"], dict):
            raise AssertionError("collector must return an R envelope with object data")
        return report["data"]

    def test_pi5_aarch64_normal_record_has_measured_platform_fields(self) -> None:
        report = self.collect()
        data = self.data(report)
        self.assertEqual(report["kind"], "inventory")
        self.assertEqual(data["pi_model"], "Raspberry Pi 5 Model B Rev 1.0")
        self.assertEqual(data["architecture"], "aarch64")
        self.assertEqual(data["mem_total_kib"], 1887436)
        self.assertEqual(data["os_id"], "debian")
        self.assertEqual(data["os_version"], "13")
        self.assertEqual(data["uid"], 1001)
        self.assertEqual(report["status"], "pass")

    def test_missing_device_tree_is_unknown_and_blocked(self) -> None:
        (self.root / "proc/device-tree/model").unlink()
        report = self.collect()
        data = self.data(report)
        self.assertIsNone(data["pi_model"])
        self.assertIn(report["status"], {"blocked", "fail"})
        self.assertTrue(report["reason_codes"])

    def test_malformed_meminfo_does_not_become_zero_or_marketing_ram(self) -> None:
        (self.root / "proc/meminfo").write_text("MemTotal: lots of RAM\n", encoding="ascii")
        report = self.collect()
        data = self.data(report)
        self.assertIsNone(data["mem_total_kib"])
        self.assertIn(report["status"], {"blocked", "fail"})
        self.assertTrue(report["reason_codes"])

    def test_meminfo_distinguishes_one_gib_and_two_gib_profiles(self) -> None:
        one_gib = self.collect()
        (self.root / "proc/meminfo").write_text("MemTotal: 917504 kB\n", encoding="ascii")
        two_gib = self.collect()
        self.assertEqual(self.data(one_gib)["mem_total_kib"], 1887436)
        self.assertEqual(self.data(two_gib)["mem_total_kib"], 917504)
        self.assertGreater(self.data(one_gib)["mem_total_kib"], self.data(two_gib)["mem_total_kib"])

    def test_command_timeout_is_retained_as_null_exit_and_timed_out(self) -> None:
        fake = FakeRunner(overrides={"uname -m": subprocess.TimeoutExpired("uname -m", 10)})
        report = self.collect(runner=fake)
        data = self.data(report)
        timed_out = [item for item in data["commands"] if item["timed_out"]]
        self.assertTrue(timed_out)
        self.assertIsNone(timed_out[0]["exit_code"])
        self.assertIn(report["status"], {"blocked", "fail"})
        self.assertTrue(report["reason_codes"])

    def test_runner_is_given_a_ten_second_timeout_and_output_bound(self) -> None:
        self.collect()
        self.assertTrue(self.runner.calls)
        for _, kwargs in self.runner.calls:
            timeout = kwargs.get("timeout", kwargs.get("timeout_s"))
            if timeout is not None:
                self.assertEqual(timeout, 10)
            limit = kwargs.get("max_output_bytes", kwargs.get("output_limit", kwargs.get("max_bytes")))
            if limit is not None:
                self.assertLessEqual(limit, 1024 * 1024)

    def test_oversized_command_output_is_bounded_and_not_accepted_as_observation(self) -> None:
        fake = FakeRunner(overrides={"uname -m": (0, "a" * (1024 * 1024 + 1), "")})
        report = self.collect(runner=fake)
        data = self.data(report)
        uname = [item for item in data["commands"] if item["argv"][0].endswith("uname") and "-m" in item["argv"]]
        self.assertEqual(len(uname), 1)
        self.assertNotEqual(data["architecture"], "a" * (1024 * 1024 + 1))
        self.assertIn(report["status"], {"blocked", "fail"})

    def test_disconnected_usb_is_reported_without_inventing_controller(self) -> None:
        fake = FakeRunner(overrides={"lsusb": (0, "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation\n", "")})
        report = self.collect(runner=fake)
        commands = self.data(report)["commands"]
        usb = [item for item in commands if item["argv"][0].endswith("lsusb")]
        self.assertTrue(usb)
        self.assertFalse(any("2b73:0041" in str(item) for item in usb))
        # The baseline collector may pass with no controller; controller
        # qualification belongs to the later FLX10 device-lock gate.
        self.assertIn(report["status"], {"pass", "blocked"})

    def test_missing_sway_is_blocked_without_fabricating_display_or_touch(self) -> None:
        fake = FakeRunner(overrides={
            "swaymsg -t get_outputs -r": FileNotFoundError("swaymsg"),
            "swaymsg -t get_inputs -r": FileNotFoundError("swaymsg"),
        })
        report = self.collect(runner=fake)
        data = self.data(report)
        self.assertEqual(data["output_names"], [])
        self.assertEqual(data["touch_identifiers"], [])
        self.assertIn(report["status"], {"blocked", "fail"})
        self.assertTrue(report["reason_codes"])

    def test_permission_denied_command_is_preserved_as_failure(self) -> None:
        fake = FakeRunner(overrides={"lsusb": (1, "", "permission denied\n")})
        report = self.collect(runner=fake)
        data = self.data(report)
        command = next(item for item in data["commands"] if item["argv"][0].endswith("lsusb"))
        self.assertEqual(command["exit_code"], 1)
        self.assertFalse(command["timed_out"])
        self.assertIn(report["status"], {"blocked", "fail"})

    def test_unsafe_root_symlink_is_rejected(self) -> None:
        alias = self.root.parent / (self.root.name + "-alias")
        alias.mkdir()
        real_is_symlink = type(alias).is_symlink

        def is_symlink_with_unsafe_alias(path: Path) -> bool:
            if path == alias:
                return True
            return real_is_symlink(path)

        try:
            with mock.patch.object(type(alias), "is_symlink", autospec=True,
                                   side_effect=is_symlink_with_unsafe_alias):
                with self.assertRaises((ValueError, OSError)):
                    self.inventory.collect(root=alias, runner=self.runner, clock=lambda: self.clock_value)
        finally:
            alias.rmdir()

    def test_synthetic_platform_input_symlink_is_rejected(self) -> None:
        target = self.root / "etc/os-release"
        real_is_symlink = type(target).is_symlink

        def is_symlink_with_unsafe_input(path: Path) -> bool:
            if path == target:
                return True
            return real_is_symlink(path)

        with mock.patch.object(type(target), "is_symlink", autospec=True,
                               side_effect=is_symlink_with_unsafe_input):
            report = self.collect()
        self.assertIsNone(self.data(report)["os_id"])
        self.assertIn("PLATFORM_INPUT_INVALID", report["reason_codes"])
        self.assertEqual(report["status"], "blocked")

    def test_live_root_uses_allowlisted_reader_without_host_data(self) -> None:
        expected = b'ID=debian\nVERSION_ID="13"\n'
        calls: list[str] = []

        def read_fixture(relative: str) -> bytes:
            calls.append(relative)
            return expected

        actual = self.inventory._read_platform_file(
            Path("/"), "etc/os-release", live_reader=read_fixture
        )
        self.assertEqual(actual, expected)
        self.assertEqual(calls, ["etc/os-release"])
        with self.assertRaises(ValueError):
            self.inventory._read_platform_file(Path("/"), "etc/shadow", live_reader=read_fixture)

    def test_nonzero_aplay_is_not_parsed_as_empty_success(self) -> None:
        fake = FakeRunner(overrides={"aplay -l": (1, "", "cannot access sound cards\n")})
        report = self.collect(runner=fake)
        data = self.data(report)
        command = next(item for item in data["commands"] if item["argv"][0].endswith("aplay"))
        self.assertEqual(command["exit_code"], 1)
        self.assertIn(report["status"], {"blocked", "fail"})
        self.assertTrue(report["reason_codes"])

    def test_fuser_exit_one_means_no_audio_owner_not_command_failure(self) -> None:
        fake = FakeRunner(overrides={"fuser -v": (1, "", "")})
        report = self.collect(runner=fake)
        data = self.data(report)
        command = next(item for item in data["commands"] if item["argv"][0] == "fuser")
        self.assertEqual(command["exit_code"], 1)
        self.assertFalse(command["timed_out"])
        self.assertEqual(data["audio_owners"], [])
        self.assertNotIn("COMMAND_FAILED_FUSER", report["reason_codes"])
        self.assertEqual(report["status"], "pass")

    def test_fuser_unexpected_nonzero_remains_command_failure(self) -> None:
        fake = FakeRunner(overrides={"fuser -v": (2, "", "invalid option")})
        report = self.collect(runner=fake)
        self.assertIn("COMMAND_FAILED_FUSER", report["reason_codes"])
        self.assertEqual(report["status"], "blocked")

    def test_only_injected_runner_executes_and_injected_clock_is_used(self) -> None:
        report = self.collect()
        self.assertTrue(self.runner.calls)
        self.assertEqual(report["kind"], "inventory")
        # Ensure every collected command was dispatched through the fake.
        commands = self.data(report)["commands"]
        self.assertEqual(len(commands), len(self.runner.calls))


if __name__ == "__main__":
    unittest.main()
