"""Tests for the controlled standby/shutdown backend (ticket P1)."""
from __future__ import annotations

import json
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import tools.power_action as power_action
from tools.power_action import (
    ActionPlan,
    LocalPowerAdapter,
    PowerActionError,
    build_action_plan,
    execute,
    handle_connection,
    handle_request,
    serve_forever,
    _check_peer_allowed,
)


class FakeAdapter:
    """In-memory PowerRuntimeAdapter for tests -- never touches disk or subprocess."""

    def __init__(self) -> None:
        self.states: list[dict] = []
        self.privileged_calls: list[list[str]] = []
        self._clock = 0

    def run_privileged(self, argv: list[str]) -> None:
        self.privileged_calls.append(list(argv))

    def write_state(self, state: dict) -> None:
        self.states.append(dict(state))

    def monotonic_ns(self) -> int:
        self._clock += 1
        return self._clock


class TestBuildActionPlan(unittest.TestCase):
    def test_standby_minimal_request(self) -> None:
        plan = build_action_plan({"action": "standby"})
        self.assertEqual(plan.action, "standby")
        self.assertIsNone(plan.argv)
        self.assertEqual(plan.state_after, "standby")
        self.assertFalse(plan.confirmed)

    def test_wake_minimal_request(self) -> None:
        plan = build_action_plan({"action": "wake"})
        self.assertEqual(plan.action, "wake")
        self.assertIsNone(plan.argv)
        self.assertEqual(plan.state_after, "awake")

    def test_shutdown_without_confirmed_is_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "shutdown"})
        self.assertEqual(ctx.exception.code, "SHUTDOWN_NOT_CONFIRMED")

    def test_shutdown_with_confirmed_false_is_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "shutdown", "confirmed": False})
        self.assertEqual(ctx.exception.code, "SHUTDOWN_NOT_CONFIRMED")

    def test_shutdown_with_confirmed_true_is_accepted(self) -> None:
        plan = build_action_plan({"action": "shutdown", "confirmed": True})
        self.assertEqual(plan.action, "shutdown")
        self.assertEqual(plan.argv, ("systemctl", "poweroff"))
        self.assertTrue(plan.confirmed)

    def test_shutdown_confirmed_as_truthy_string_is_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "shutdown", "confirmed": "true"})
        self.assertEqual(ctx.exception.code, "INVALID_CONFIRMED_TYPE")

    def test_shutdown_confirmed_as_int_one_is_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "shutdown", "confirmed": 1})
        self.assertEqual(ctx.exception.code, "INVALID_CONFIRMED_TYPE")

    def test_invalid_action_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "reboot"})
        self.assertEqual(ctx.exception.code, "INVALID_ACTION")

    def test_shell_injection_attempt_rejected_as_invalid_action(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "standby; rm -rf /"})
        self.assertEqual(ctx.exception.code, "INVALID_ACTION")

    def test_non_dict_request_rejected(self) -> None:
        for bad in ("standby", None, ["standby"], 42, 3.14):
            with self.assertRaises(PowerActionError) as ctx:
                build_action_plan(bad)
            self.assertEqual(ctx.exception.code, "MALFORMED_REQUEST")

    def test_unknown_field_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"action": "standby", "command": "rm -rf /"})
        self.assertEqual(ctx.exception.code, "UNKNOWN_FIELD")

    def test_missing_action_rejected(self) -> None:
        with self.assertRaises(PowerActionError) as ctx:
            build_action_plan({"confirmed": True})
        self.assertEqual(ctx.exception.code, "INVALID_ACTION")

    def test_pure_function_has_no_side_effects(self) -> None:
        """build_action_plan must never call subprocess -- patch it and assert never touched."""
        with mock.patch("subprocess.run", side_effect=AssertionError("must not call subprocess")):
            build_action_plan({"action": "shutdown", "confirmed": True})


class TestExecute(unittest.TestCase):
    def test_execute_standby_writes_state_and_never_runs_privileged(self) -> None:
        adapter = FakeAdapter()
        plan = build_action_plan({"action": "standby"})
        result = execute(plan, adapter)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(adapter.privileged_calls, [])
        self.assertEqual(len(adapter.states), 1)
        self.assertEqual(adapter.states[0]["power_state"], "standby")

    def test_execute_wake_writes_state_and_never_runs_privileged(self) -> None:
        adapter = FakeAdapter()
        plan = build_action_plan({"action": "wake"})
        execute(plan, adapter)
        self.assertEqual(adapter.privileged_calls, [])
        self.assertEqual(adapter.states[0]["power_state"], "awake")

    def test_execute_shutdown_calls_privileged_with_fixed_argv_only(self) -> None:
        adapter = FakeAdapter()
        plan = build_action_plan({"action": "shutdown", "confirmed": True})
        execute(plan, adapter)
        self.assertEqual(adapter.privileged_calls, [["systemctl", "poweroff"]])
        self.assertEqual(adapter.states[0]["power_state"], "shutting_down")

    def test_local_adapter_dry_run_never_calls_real_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "power-state.json"
            adapter = LocalPowerAdapter(state_file=state_file, dry_run=True)
            plan = build_action_plan({"action": "shutdown", "confirmed": True})
            with mock.patch("subprocess.run", side_effect=AssertionError("dry_run must not call subprocess.run")):
                result = execute(plan, adapter)
            self.assertEqual(result["executed"], True)
            self.assertEqual(adapter.privileged_calls, [["systemctl", "poweroff"]])
            self.assertTrue(state_file.exists())
            written = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(written["power_state"], "shutting_down")

    def test_local_adapter_real_mode_calls_subprocess_run_with_fixed_argv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "power-state.json"
            adapter = LocalPowerAdapter(state_file=state_file, dry_run=False)
            plan = build_action_plan({"action": "shutdown", "confirmed": True})
            with mock.patch("subprocess.run") as mock_run:
                execute(plan, adapter)
                mock_run.assert_called_once_with(["systemctl", "poweroff"], check=True)

    def test_local_adapter_refuses_non_allowlisted_argv_defense_in_depth(self) -> None:
        """Even if a bug fed execute() a bad plan, the adapter itself refuses it."""
        with tempfile.TemporaryDirectory() as tmp:
            adapter = LocalPowerAdapter(state_file=Path(tmp) / "state.json", dry_run=True)
            bogus_plan = ActionPlan(
                action="shutdown", argv=("rm", "-rf", "/"), state_after=None, confirmed=True
            )
            with self.assertRaises(PowerActionError) as ctx:
                execute(bogus_plan, adapter)
            self.assertEqual(ctx.exception.code, "INTERNAL_ARGV_MISMATCH")

    def test_standby_never_calls_sway_or_subprocess(self) -> None:
        adapter = FakeAdapter()
        plan = build_action_plan({"action": "standby"})
        with mock.patch("subprocess.run", side_effect=AssertionError("standby must not call subprocess")):
            execute(plan, adapter)


class TestHandleRequest(unittest.TestCase):
    def test_handle_request_malformed_returns_error_dict(self) -> None:
        adapter = FakeAdapter()
        response = handle_request("not-a-dict", adapter)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["code"], "MALFORMED_REQUEST")
        self.assertEqual(adapter.privileged_calls, [])

    def test_handle_request_shutdown_confirmed_executes(self) -> None:
        adapter = FakeAdapter()
        response = handle_request({"action": "shutdown", "confirmed": True}, adapter)
        self.assertEqual(response["status"], "ok")
        self.assertEqual(adapter.privileged_calls, [["systemctl", "poweroff"]])

    def test_handle_request_shutdown_unconfirmed_never_executes(self) -> None:
        adapter = FakeAdapter()
        response = handle_request({"action": "shutdown"}, adapter)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["code"], "SHUTDOWN_NOT_CONFIRMED")
        self.assertEqual(adapter.privileged_calls, [])


class FakeConn:
    """Stand-in for a socket connection; does not require a real socket."""

    def __init__(self, peer_uid: int | None) -> None:
        self._peer_uid = peer_uid
        self.sent: list[bytes] = []
        self.closed = False

    def getsockopt(self, level, optname, buflen):
        if self._peer_uid is None:
            raise OSError("no creds available")
        return struct.pack("3i", 1234, self._peer_uid, 1001)

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def close(self) -> None:
        self.closed = True


class TestCheckPeerAllowed(unittest.TestCase):
    def test_fails_closed_when_so_peercred_unsupported(self) -> None:
        conn = FakeConn(peer_uid=1001)

        class NoPeerCredSocketModule:
            SOL_SOCKET = socket.SOL_SOCKET

        with mock.patch.object(power_action, "socket", NoPeerCredSocketModule):
            self.assertFalse(_check_peer_allowed(conn, frozenset({1001})))

    def test_matches_allowed_uid_when_supported(self) -> None:
        conn = FakeConn(peer_uid=1001)
        with mock.patch.object(power_action.socket, "SO_PEERCRED", 17, create=True):
            self.assertTrue(_check_peer_allowed(conn, frozenset({1001})))

    def test_rejects_mismatched_uid_when_supported(self) -> None:
        conn = FakeConn(peer_uid=0)  # root, not the dj UI user
        with mock.patch.object(power_action.socket, "SO_PEERCRED", 17, create=True):
            self.assertFalse(_check_peer_allowed(conn, frozenset({1001})))

    def test_fails_closed_on_getsockopt_error(self) -> None:
        conn = FakeConn(peer_uid=None)
        with mock.patch.object(power_action.socket, "SO_PEERCRED", 17, create=True):
            self.assertFalse(_check_peer_allowed(conn, frozenset({1001})))


class TestHandleConnection(unittest.TestCase):
    def test_rejects_non_appliance_caller(self) -> None:
        conn = FakeConn(peer_uid=0)
        adapter = FakeAdapter()
        with mock.patch.object(power_action.socket, "SO_PEERCRED", 17, create=True):
            handle_connection(conn, adapter, frozenset({1001}))
        self.assertTrue(conn.closed)
        self.assertEqual(len(conn.sent), 1)
        response = json.loads(conn.sent[0].decode("utf-8"))
        self.assertEqual(response["code"], "CALLER_NOT_ALLOWED")
        self.assertEqual(adapter.privileged_calls, [])


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "AF_UNIX sockets unavailable on this platform")
class TestServeForeverEndToEnd(unittest.TestCase):
    def _client_request(self, socket_path: Path, payload: dict) -> dict:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.connect(str(socket_path))
            client.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            data = b""
            while b"\n" not in data:
                chunk = client.recv(256)
                if not chunk:
                    break
                data += chunk
            return json.loads(data.split(b"\n", 1)[0].decode("utf-8"))

    def test_socket_permissions_are_restrictive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            socket_path = Path(tmp) / "power-action.sock"
            adapter = FakeAdapter()
            stop = threading.Event()
            thread = threading.Thread(
                target=serve_forever,
                args=(socket_path, adapter, frozenset({0}), stop.is_set),
                daemon=True,
            )
            thread.start()
            try:
                for _ in range(50):
                    if socket_path.exists():
                        break
                    threading.Event().wait(0.05)
                self.assertTrue(socket_path.exists())
                mode = socket_path.stat().st_mode & 0o777
                self.assertEqual(mode, 0o660)
            finally:
                stop.set()
                thread.join(timeout=5)

    def test_end_to_end_standby_request_accepted_from_allowed_uid(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            socket_path = Path(tmp) / "power-action.sock"
            adapter = FakeAdapter()
            stop = threading.Event()
            thread = threading.Thread(
                target=serve_forever,
                args=(socket_path, adapter, frozenset({os.getuid() if hasattr(os, "getuid") else 0}), stop.is_set),
                daemon=True,
            )
            thread.start()
            try:
                for _ in range(50):
                    if socket_path.exists():
                        break
                    threading.Event().wait(0.05)
                response = self._client_request(socket_path, {"action": "standby"})
                self.assertEqual(response["status"], "ok")
                self.assertEqual(adapter.states[-1]["power_state"], "standby")
            finally:
                stop.set()
                thread.join(timeout=5)

    def test_end_to_end_malformed_request_rejected(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            socket_path = Path(tmp) / "power-action.sock"
            adapter = FakeAdapter()
            stop = threading.Event()
            thread = threading.Thread(
                target=serve_forever,
                args=(socket_path, adapter, frozenset({os.getuid() if hasattr(os, "getuid") else 0}), stop.is_set),
                daemon=True,
            )
            thread.start()
            try:
                for _ in range(50):
                    if socket_path.exists():
                        break
                    threading.Event().wait(0.05)
                response = self._client_request(socket_path, {"action": "launch_nukes"})
                self.assertEqual(response["status"], "error")
                self.assertEqual(response["code"], "INVALID_ACTION")
                self.assertEqual(adapter.privileged_calls, [])
            finally:
                stop.set()
                thread.join(timeout=5)


class TestMainCli(unittest.TestCase):
    def test_main_serve_without_af_unix_returns_error(self) -> None:
        with mock.patch.object(power_action, "hasattr", wraps=hasattr, create=True) as fake_hasattr:
            def side_effect(obj, name):
                if obj is power_action.socket and name == "AF_UNIX":
                    return False
                return hasattr(obj, name)

            fake_hasattr.side_effect = side_effect
            code = power_action.main(["serve"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
