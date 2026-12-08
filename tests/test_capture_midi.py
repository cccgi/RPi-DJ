"""Offline tests for the bounded, one-way MIDI capture adapter."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import capture_midi


RUN_ID = "123e4567-e89b-12d3-a456-426614174000"


class CaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lock: dict[str, Any] = {"status": "pass", "data": {}}
        self.identity = "a" * 64
        self.ports = ["/dev/snd/midiC2D0"]
        self.calls: list[list[str]] = []

    def resolver(self, _lock: Any, _root: Any, _runner: Any) -> dict[str, Any]:
        return {"status": "pass", "identity_sha256": self.identity,
                "data": {"midi_ports": list(self.ports)}}

    def capture(self, data: list[bytes], code: int = 0, diagnostic: bytes = b""):
        def fake(argv: list[str], timeout: int, sink: Any) -> tuple[int, bytes]:
            self.calls.append(argv)
            self.assertEqual(timeout, 62)
            for chunk in data:
                sink(chunk)
            return code, diagnostic
        return fake

    def collect(self, data: list[bytes], **kwargs: Any):
        return capture_midi.capture(self.lock, "/synthetic", run_id=RUN_ID,
                                    resolve_runner=lambda *_a, **_k: (0, b"", b""),
                                    capture_runner=self.capture(data, **kwargs),
                                    monotonic_ns=lambda: 42)

    def test_valid_capture_keeps_byte_order_and_only_uses_dump(self) -> None:
        # Includes incomplete SysEx fragments: capture must not reconstruct them.
        chunks = [b"\x90\x10\x7f\xf0\x01", b"\x02\xf7\x80\x10\x00"]
        with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
            report, raw, _ = self.collect(chunks)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(raw, b"".join(chunks))
        self.assertEqual(report["data"]["event_count"], 2)
        self.assertEqual(self.calls, [["amidi", "--dump", "-p", "/dev/snd/midiC2D0"]])

    def test_multiple_or_unrelated_ports_block_before_child(self) -> None:
        self.ports = ["/dev/snd/midiC2D0", "/dev/snd/midiC2D1"]
        with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
            report, raw, _ = self.collect([b"x"])
        self.assertEqual((report["reason_codes"], raw, self.calls), (["MIDI_PORT_AMBIGUOUS"], b"", []))
        self.ports = ["/dev/snd/not-midi"]
        with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
            report, _, _ = self.collect([b"x"])
        self.assertEqual(report["reason_codes"], ["MIDI_PORT_UNAVAILABLE"])

    def test_empty_busy_timeout_and_overflow_are_blocked(self) -> None:
        cases = [([], 0, b"", "NO_MIDI_EVENTS"), ([b"x"], 1, b"resource busy", "MIDI_PORT_BUSY"),
                 ([b"x"], 124, b"", "MIDI_CAPTURE_TIMEOUT"),
                 ([b"x" * (capture_midi.MAX_CAPTURE_BYTES + 1)], 0, b"", "MIDI_CAPTURE_TOO_LARGE")]
        for data, code, diagnostic, expected in cases:
            self.calls.clear()
            with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
                report, raw, _ = self.collect(data, code=code, diagnostic=diagnostic)
            self.assertEqual(report["reason_codes"], [expected])
            if expected == "MIDI_CAPTURE_TOO_LARGE":
                self.assertEqual(raw, b"")

    def test_changed_identity_preserves_partial_evidence(self) -> None:
        calls = 0
        def changing(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {"status": "pass", "identity_sha256": self.identity if calls == 1 else "b" * 64,
                    "data": {"midi_ports": self.ports}}
        with mock.patch.object(capture_midi, "_safe_resolve", changing):
            report, raw, _ = self.collect([b"partial"])
        self.assertEqual(report["reason_codes"], ["DEVICE_CHANGED"])
        self.assertEqual(raw, b"partial")

    def test_action_log_validation_and_hash_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            action = Path(directory) / "actions.json"
            action.write_text('{"operator":"bench","actions":[{"monotonic_ns":1,"control":"play","action":"press"}]}')
            with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
                report, _, action_bytes = capture_midi.capture(self.lock, "/synthetic", run_id=RUN_ID,
                    resolve_runner=lambda *_a, **_k: (0, b"", b""), capture_runner=self.capture([b"x"]), action_log=action)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(action_bytes, action.read_bytes())
            action.write_text("not-json")
            with mock.patch.object(capture_midi, "_safe_resolve", self.resolver):
                report, _, _ = capture_midi.capture(self.lock, "/synthetic", run_id=RUN_ID,
                    resolve_runner=lambda *_a, **_k: (0, b"", b""), capture_runner=self.capture([b"x"]), action_log=action)
            self.assertEqual(report["reason_codes"], ["INPUT_INVALID"])


if __name__ == "__main__":
    unittest.main()
