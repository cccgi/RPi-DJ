"""Offline contract and preflight boundary tests.

The tests use temporary evidence trees and patched subprocess/exec boundaries.
They never inspect the developer host as an oracle and never start Mixxx.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock
import uuid
from contextlib import ExitStack
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_PATH = ROOT / "tools" / "contracts.py"
PREFLIGHT_PATH = ROOT / "tools" / "preflight.py"
SCHEMA_PATH = ROOT / "spec" / "contracts.json"
ENV_PATH = ROOT / "config" / "appliance.env"
CHECK_IDS = (
    "architecture", "model", "os", "kernel", "packages", "mixxx_binary",
    "mixxx_cli", "user", "ram", "storage", "swap", "audio_ownership",
    "graphics", "touch", "power", "environment",
)


def load_module(name: str, path: Path):
    if not path.is_file():
        raise AssertionError(f"required implementation is missing: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ContractBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contracts = load_module("rpi_dj_contracts_under_test", CONTRACTS_PATH)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="rpi-dj-preflight-test-")
        self.root = Path(self.temp.name)
        self.schema = SCHEMA_PATH

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_duplicate_json_keys_are_rejected(self) -> None:
        path = self.root / "duplicate.json"
        path.write_text('{"a":1,"a":2}', encoding="utf-8")
        with self.assertRaises(self.contracts.ContractError):
            self.contracts.read_json(path)

    def test_nonfinite_json_number_is_rejected(self) -> None:
        path = self.root / "nan.json"
        path.write_text('{"a":NaN}', encoding="ascii")
        with self.assertRaises(self.contracts.ContractError):
            self.contracts.read_json(path)

    def test_boolean_is_not_accepted_as_integer_channel_index(self) -> None:
        with self.assertRaises(self.contracts.ContractError):
            self.contracts.validate("caps", {
                "schema_version": 1, "kind": "caps", "run_id": str(uuid.uuid4()),
                "status": "pass", "reason_codes": [], "identity_sha256": "a" * 64,
                "artifacts": [], "data": {
                    "pcm": "hw:0,0", "rate": 48000, "format": "S32_LE",
                    "channels": True, "period_frames": 256, "buffer_frames": 1024,
                    "verified_open": True, "stream_artifact": "/tmp/stream.raw",
                },
            }, self.schema)

    def test_extra_contract_properties_are_rejected(self) -> None:
        obj = {
            "schema_version": 1, "kind": "preflight", "run_id": str(uuid.uuid4()),
            "status": "blocked", "reason_codes": ["NO_EVIDENCE"],
            "identity_sha256": None, "artifacts": [], "data": None,
            "surprise": True,
        }
        with self.assertRaises(self.contracts.ContractError):
            self.contracts.validate("preflight", obj, self.schema)

    def test_valid_blocked_preflight_contract_record_is_accepted(self) -> None:
        obj = {
            "schema_version": 1, "kind": "preflight", "run_id": str(uuid.uuid4()),
            "status": "blocked", "reason_codes": ["BASELINE_ONLY"],
            "identity_sha256": None, "artifacts": [], "data": None,
        }
        self.contracts.validate("preflight", obj, self.schema)

    def test_symlink_json_input_is_rejected(self) -> None:
        target = self.root / "target.json"
        target.write_text("{}", encoding="ascii")
        alias = self.root / "alias.json"
        alias.write_text("{}", encoding="ascii")
        real_lstat = Path.lstat

        def lstat_with_symlink(path: Path):
            if path == alias:
                return os.stat_result((stat.S_IFLNK, 0, 0, 0, 0, 0, 0, 0, 0, 0))
            return real_lstat(path)

        # Windows CI commonly denies creating real symlinks. Simulate the
        # no-follow metadata boundary without weakening or skipping the case.
        with mock.patch.object(Path, "lstat", autospec=True, side_effect=lstat_with_symlink):
            with self.assertRaises(self.contracts.ContractError):
                self.contracts.read_json(alias)

    def test_atomic_write_interruption_preserves_existing_destination(self) -> None:
        path = self.root / "report.json"
        path.write_text('{"old":true}\n', encoding="ascii")
        with mock.patch.object(self.contracts.os, "replace", side_effect=OSError("injected replace failure")):
            with self.assertRaises(self.contracts.ContractError):
                self.contracts.write_json_atomic(path, {"new": True})
        self.assertEqual(path.read_text(encoding="ascii"), '{"old":true}\n')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["report.json"])

    def test_file_hash_mismatch_is_rejected(self) -> None:
        artifact = self.root / "capture.raw"
        artifact.write_bytes(b"actual")
        report = {"artifacts": [{"path": str(artifact), "sha256": "0" * 64, "bytes": 6}]}
        with self.assertRaises(self.contracts.ContractError):
            self.contracts.verify_artifact_files(report, self.root)


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.preflight = load_module("rpi_dj_preflight_under_test", PREFLIGHT_PATH)
        cls.contracts = load_module("rpi_dj_contracts_for_preflight", CONTRACTS_PATH)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="rpi-dj-preflight-cli-")
        self.root = Path(self.temp.name)
        self.inventory = self.root / "inventory.json"
        self.lock = self.root / "platform-lock.json"
        self.env = self.root / "appliance.env"
        self.output = self.root / "preflight.json"
        self.schema = SCHEMA_PATH
        self.env.write_bytes(ENV_PATH.read_bytes())
        self._write_baseline_inputs()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write_baseline_inputs(self) -> None:
        """A structurally valid inventory and deliberately blocked provenance lock."""
        inv = {
            "schema_version": 1, "kind": "inventory", "run_id": str(uuid.uuid4()),
            "status": "pass", "reason_codes": [], "identity_sha256": None,
            "artifacts": [], "data": {
                "commands": [], "pi_model": "Raspberry Pi 5 Model B Rev 1.0",
                "mem_total_kib": 1887436, "architecture": "aarch64",
                "kernel_release": "6.12.20+rpt-rpi-2712", "os_id": "debian",
                "os_version": "13", "uid": 1001, "groups": ["dj", "audio", "video"],
                "swap_active": False, "output_names": ["DSI-1"],
                "touch_identifiers": ["official-touch"], "audio_owners": [],
                "throttled_hex": "0x0",
            },
        }
        lock = {"schema_version": 1, "run_id": str(uuid.uuid4()), "status": "blocked",
                "reason_codes": ["LOCK_NOT_CAPTURED"], "data": None}
        self.inventory.write_text(json.dumps(inv), encoding="utf-8")
        self.lock.write_text(json.dumps(lock), encoding="utf-8")

    def _argv(self, *, console: bool = False) -> list[str]:
        argv = [
            "--inventory", str(self.inventory), "--lock", str(self.lock),
            "--env", str(self.env), "--out", str(self.output), "--schema", str(self.schema),
        ]
        if console:
            argv.append("--console")
        return argv

    def _run(self, *, console: bool = False) -> int:
        # Atomic replacement and directory fsync have their own direct contract
        # test above. Windows cannot fsync an opened directory handle, so this
        # integration wrapper keeps report serialization observable in temp while
        # leaving the implementation's validator and CLI status path untouched.
        def write_temp_report(path, obj):
            Path(path).write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")

        with mock.patch.object(self.preflight, "_load_contracts", return_value=self.contracts), \
             mock.patch.object(self.contracts, "write_json_atomic", side_effect=write_temp_report):
            return self.preflight.main(self._argv(console=console))

    def _read_report(self) -> dict:
        self.assertTrue(self.output.is_file(), "preflight must persist its contract report")
        report = self.contracts.read_json(self.output)
        self.contracts.validate("preflight", report, self.schema)
        return report

    def _passing_lock(self) -> dict:
        return {"schema_version": 1, "run_id": str(uuid.uuid4()), "status": "pass",
                "reason_codes": [], "data": {
                    "os_id": "debian", "os_version": "13", "image_url": "https://image.invalid/pi.img",
                    "image_sha256": "b" * 64, "kernel_release": "6.12.20+rpt-rpi-2712",
                    "architecture": "aarch64", "mixxx_version": "2.5.0", "mixxx_commit": "c" * 40,
                    "mixxx_binary_sha256": "a" * 64, "mixxx_app_id": "org.mixxx.Mixxx",
                    "packages": [{"name": "mixxx", "version": "2.5.0+dfsg-3+b1", "architecture": "arm64",
                                  "deb_path": "/tmp/mixxx.deb", "sha256": "d" * 64}],
                    "source_artifacts": [], "primary_output": "DSI-1", "touch_identifier": "official-touch",
                    "output_transform": "normal", "primary_mode": "800x480",
                    "baseline_cli": ["--full-screen", "--settings-path"],
                    "log_evidence": {"source_path": "/tmp/mixxx.log", "source_sha256": "e" * 64,
                                     "xrun_patterns": ["xrun"], "audio_open_patterns": ["audio open"]},
                    "operator": "offline-fixture",
                }}

    def _evaluate(self, inventory: dict, *, gate_override: str | None = None) -> dict:
        lock = self._passing_lock()
        runtime = {"USER": "dj", "XDG_RUNTIME_DIR": str(self.root),
                   "WAYLAND_DISPLAY": "wayland-0", "SWAYSOCK": str(self.root / "sway.sock")}
        account = SimpleNamespace(pw_uid=1001, pw_dir="/home/dj", pw_shell="/bin/bash")
        with ExitStack() as stack:
            stack.enter_context(mock.patch.dict("sys.modules", {"pwd": SimpleNamespace(getpwnam=lambda _: account)}))
            stack.enter_context(mock.patch.object(self.preflight, "_package_check", return_value=("pass", "fixture packages match")))
            stack.enter_context(mock.patch.object(self.preflight, "_sha", return_value="a" * 64))
            stack.enter_context(mock.patch.object(self.preflight, "_command", side_effect=[(0, "Mixxx 2.5.0"), (0, "--full-screen --settings-path")]))
            stack.enter_context(mock.patch.object(self.preflight.shutil, "disk_usage", return_value=SimpleNamespace(free=2 * 1024**3)))
            stack.enter_context(mock.patch.object(Path, "is_dir", return_value=True))
            stack.enter_context(mock.patch.object(Path, "exists", return_value=True))
            real_stat = Path.stat
            def stat_with_runtime_owner(path: Path, *args, **kwargs):
                observed = real_stat(path, *args, **kwargs)
                if path == self.root:
                    fields = list(observed)
                    fields[4] = 1001
                    return os.stat_result(fields)
                return observed
            stack.enter_context(mock.patch.object(Path, "stat", autospec=True, side_effect=stat_with_runtime_owner))
            stack.enter_context(mock.patch.object(self.preflight.os, "access", return_value=True))
            if gate_override == "packages":
                stack.enter_context(mock.patch.object(self.preflight, "_package_check", return_value=("fail", "fixture package mismatch")))
            elif gate_override == "mixxx_binary":
                stack.enter_context(mock.patch.object(self.preflight, "_sha", return_value=None))
            elif gate_override == "mixxx_cli":
                stack.enter_context(mock.patch.object(self.preflight, "_command", return_value=(1, "wrong CLI")))
            elif gate_override == "storage":
                stack.enter_context(mock.patch.object(self.preflight.shutil, "disk_usage", return_value=SimpleNamespace(free=1)))
            return self.preflight.evaluate(inventory, lock, self.env, environ=runtime)

    def _inventory_object(self) -> dict:
        return json.loads(self.inventory.read_text(encoding="utf-8"))

    def test_duplicate_environment_key_is_rejected_without_shell_execution(self) -> None:
        self.env.write_text("RPI_DJ_PROFILE=2gb\nRPI_DJ_PROFILE=1gb\n", encoding="ascii")
        with mock.patch("subprocess.run") as run, mock.patch("os.execve") as execve:
            code = self._run()
        self.assertNotEqual(code, 0)
        run.assert_not_called()
        execve.assert_not_called()

    def test_malicious_environment_value_is_data_and_rejected(self) -> None:
        self.env.write_text("RPI_DJ_PROFILE=$(touch /tmp/rpi-dj-preflight-pwned)\n", encoding="ascii")
        pwned = Path("/tmp/rpi-dj-preflight-pwned")
        pwned.unlink(missing_ok=True)
        with mock.patch("subprocess.run") as run, mock.patch("os.execve") as execve:
            code = self._run()
        self.assertNotEqual(code, 0)
        self.assertFalse(pwned.exists())
        run.assert_not_called()
        execve.assert_not_called()

    def test_blocked_platform_lock_propagates_exit_three(self) -> None:
        with mock.patch("subprocess.run") as run, mock.patch("os.execve") as execve:
            code = self._run()
        self.assertEqual(code, 3)
        report = self._read_report()
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(report["reason_codes"])
        run.assert_not_called()
        execve.assert_not_called()

    def test_all_sixteen_preflight_gates_are_emitted_once(self) -> None:
        report = self._evaluate(self._inventory_object())
        self.assertIsInstance(report.get("data"), dict)
        checks = report["data"]["checks"]
        ids = [item["id"] for item in checks]
        self.assertEqual(set(ids), set(CHECK_IDS))
        self.assertEqual(len(ids), len(CHECK_IDS))
        self.assertEqual(report["status"], "pass")

    def test_each_gate_has_a_named_test_case_for_negative_observation(self) -> None:
        # Each mutation is independently named and evaluated against a complete
        # passing lock plus mocked host services, so only the targeted gate fails.
        for gate in CHECK_IDS:
            with self.subTest(gate=gate):
                obj = self._inventory_object()
                data = obj["data"]
                if gate == "architecture": data["architecture"] = "x86_64"
                elif gate == "model": data["pi_model"] = "Raspberry Pi 4 Model B"
                elif gate == "os": data["os_version"] = "12"
                elif gate == "kernel": data["kernel_release"] = "wrong-kernel"
                elif gate == "user": data["uid"] = 0
                elif gate == "ram": data["mem_total_kib"] = 1200000
                elif gate == "swap": data["swap_active"] = True
                elif gate == "audio_ownership": data["audio_owners"] = ["9999"]
                elif gate == "graphics": data["output_names"] = []
                elif gate == "touch": data["touch_identifiers"] = []
                elif gate == "power": data["throttled_hex"] = None
                if gate == "environment": self.env.write_text("RPI_DJ_PROFILE=$(touch /tmp/pwned)\n", encoding="ascii")
                report = self._evaluate(obj, gate_override=gate)
                checks = {check["id"]: check for check in report["data"]["checks"]}
                self.assertIn(gate, checks)
                self.assertIn(checks[gate]["status"], {"fail", "blocked"})
                dependent_gates = {
                    "user": {"graphics"},  # Graphics validates socket ownership against the observed uid.
                    "environment": {"ram"},  # RAM profile bounds depend on the validated profile value.
                }
                allowed_nonpass = {gate} | dependent_gates.get(gate, set())
                for other in CHECK_IDS:
                    if other not in allowed_nonpass:
                        self.assertEqual(checks[other]["status"], "pass", f"unrelated gate {other} changed")
                self.env.write_bytes(ENV_PATH.read_bytes())

    def test_console_never_executes_session_for_nonpass_results(self) -> None:
        inventory = self._inventory_object()
        blocked_lock = {"schema_version": 1, "run_id": str(uuid.uuid4()), "status": "blocked",
                        "reason_codes": ["LOCK_NOT_CAPTURED"], "data": None}
        with mock.patch.object(Path, "mkdir"), mock.patch.object(Path, "is_file", return_value=True), \
             mock.patch.object(self.preflight.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=b"inventory captured")) as run, \
             mock.patch.object(self.preflight, "_load_input", side_effect=[inventory, blocked_lock]), \
             mock.patch.object(self.preflight, "_emit_report", return_value=3) as emit, \
             mock.patch.object(self.preflight.os, "execv") as execv:
            code = self.preflight.main(["--console", "--schema", str(self.schema)])
        self.assertEqual(code, 3)
        run.assert_called_once()
        emit.assert_called_once()
        execv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
