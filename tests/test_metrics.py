import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import metrics


RUN = "00000000-0000-0000-0000-000000000001"
BOOT = "00000000-0000-0000-0000-0000000000b0"
H = "a" * 64


class FakeAdapter:
    """A virtual clock and read-only fixture filesystem for collector tests."""
    def __init__(self):
        self.now = 0; self.start = 22; self.pid = 42; self.uid = 1001; self.instance = "3-1:1:4"
        self.dead = False; self.change_at = None; self.process_change_at = None; self.metrics_error = False; self.rotate = False
        self.gap = 2; self.calls = 0; self.pswpin = 0; self.pswpout = 0; self.log = b"audio-open\n"; self.log_emitted = False
        self.files = {
            "platform-lock.json": {"status":"pass", "data":{"mixxx_binary_sha256":H,
                "log_evidence":{"source_path":"/pinned/source", "source_sha256":H,
                "xrun_patterns":["XRUN!"], "audio_open_patterns":["audio-open"]}}},
            "device-lock.json": {"status":"pass", "data":{}},
            "route-lock.json": {"status":"pass", "data":{}},
            "profile.json": {"status":"pass", "data":{"device_sha256":None,"route_sha256":None}},
            "caps.json": {"status":"pass", "data":{}},
        }
        self.files["profile.json"]["data"]["device_sha256"] = metrics.contracts.canonical_sha256(self.files["device-lock.json"])
        self.files["profile.json"]["data"]["route_sha256"] = metrics.contracts.canonical_sha256(self.files["route-lock.json"])
    def monotonic_ns(self): return self.now * 1_000_000_000
    def sleep(self, seconds): self.now += self.gap
    def boot_id(self): return BOOT
    def process(self, pid):
        if self.dead or pid != self.pid: return None
        ticks = self.start + 1 if self.process_change_at is not None and self.now >= self.process_change_at else self.start
        return {"start_ticks":ticks, "uid":self.uid, "exe_sha256":H}
    def session(self): return {"state":"running", "child_pid":self.pid, "child_start_ticks":self.start}
    def read_json(self, path): return self.files[path.name]
    def sha256(self, path): return H
    def read_metrics(self, pid):
        if self.metrics_error: raise OSError("denied")
        self.calls += 1
        return {"rss_kib":100+self.calls,"mem_available_kib":2000-self.calls,"pswpin":self.pswpin,
                "pswpout":self.pswpout,"temperature_c":40.0,"throttled_hex":"0x0"}
    def controller(self):
        if self.dead: return None
        instance = self.instance + ":new" if self.change_at is not None and self.now >= self.change_at else self.instance
        return {"status":"pass", "identity_sha256":metrics.contracts.canonical_sha256(self.files["device-lock.json"]), "data":{"usb_instance":instance}}
    def log_path(self, pid): return Path("/virtual/mixxx.log")
    def read_log(self, path, offset):
        if self.rotate: return 0, b"", False
        if offset == 0: return len(self.log), b"", True
        if self.log_emitted: return offset, b"", True
        self.log_emitted = True; return offset + len(self.log), self.log, True


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.out = Path(self.tmp.name) / "out"; self.adapter = FakeAdapter()
        self.validation = mock.patch.object(metrics.contracts, "validate", lambda *args: None)
        self.validation.start()
    def tearDown(self): self.validation.stop(); self.tmp.cleanup()
    def collect(self, duration=6):
        return metrics.collect(pid=42, duration=duration, out_dir=self.out, schema=Path("schema.json"), run_id=RUN,
            config_dir=Path("/config"), adapter=self.adapter)
    def test_complete_virtual_run_uses_actual_duration_and_hashes(self):
        result = self.collect()
        self.assertEqual(result["status"], "pass"); self.assertEqual(result["data"]["samples"], 4)
        self.assertEqual(result["data"]["duration_s"], 6.0); self.assertTrue(result["data"]["audio_open_observed"])
        self.assertTrue(all(len(item["sha256"]) == 64 for item in result["artifacts"]))
    def test_six_second_gap_blocks(self):
        self.adapter.gap = 6; result = self.collect()
        self.assertEqual(result["status"], "blocked"); self.assertIn("SAMPLE_GAP", result["reason_codes"])
    def test_process_disappearance_fails_immediately(self):
        self.adapter.dead = True; result = self.collect()
        self.assertEqual(result["status"], "blocked")  # cannot bind an absent process
        self.assertIn("PROCESS_OR_SESSION_UNAVAILABLE", result["reason_codes"])
    def test_usb_replug_fails_after_binding(self):
        self.adapter.change_at = 2; result = self.collect()
        self.assertEqual(result["status"], "fail"); self.assertTrue(result["data"]["process_changed"])
    def test_pid_reuse_fails_after_binding(self):
        self.adapter.process_change_at = 2; result = self.collect()
        self.assertEqual(result["status"], "fail"); self.assertTrue(result["data"]["process_changed"])
    def test_permission_error_never_zero_fills(self):
        self.adapter.metrics_error = True; result = self.collect()
        self.assertEqual(result["status"], "blocked"); self.assertIn("INSTRUMENTATION_UNAVAILABLE", result["reason_codes"])
    def test_missing_power_instrumentation_blocks(self):
        original = self.adapter.read_metrics
        self.adapter.read_metrics = lambda pid: {**original(pid), "throttled_hex":None}
        self.assertEqual(self.collect()["status"], "blocked")
    def test_temperature_parse_failure_stays_null_and_blocks(self):
        original = self.adapter.read_metrics
        self.adapter.read_metrics = lambda pid: {**original(pid), "temperature_c":None}
        result = self.collect(); self.assertIsNone(result["data"]["max_temperature_c"])
        self.assertEqual(result["status"], "blocked")
    def test_swap_counter_reset_blocks(self):
        def values(pid):
            data = {"rss_kib":10,"mem_available_kib":100,"pswpin":10 if self.adapter.now == 0 else 1,
                    "pswpout":0,"temperature_c":40.0,"throttled_hex":"0x0"}; return data
        self.adapter.read_metrics = values; result = self.collect()
        self.assertIsNone(result["data"]["swap_in_delta"]); self.assertIn("SWAP_COUNTER_INVALID", result["reason_codes"])
    def test_log_rotation_blocks_and_xruns_unknown(self):
        self.adapter.rotate = True; result = self.collect()
        self.assertEqual(result["status"], "blocked"); self.assertIsNone(result["data"]["xruns"])
    def test_literal_xrun_count_ignores_similar_words(self):
        self.adapter.log = b"XRUN marker is documentation\nXRUN!\nno XRUN! typo?\naudio-open\n"
        result = self.collect(); self.assertEqual(result["data"]["xruns"], 2)
        self.assertEqual(result["status"], "fail")
    def test_nonzero_throttle_is_preserved_as_failed_evidence(self):
        original = self.adapter.read_metrics
        self.adapter.read_metrics = lambda pid: {**original(pid), "throttled_hex":"0x50000"}
        result = self.collect(); self.assertTrue(result["data"]["throttled_nonzero"])
        self.assertEqual(result["status"], "fail")
    def test_nonzero_swap_delta_is_reported_not_hidden(self):
        def values(pid):
            return {"rss_kib":10,"mem_available_kib":100,"pswpin":self.adapter.now,
                    "pswpout":self.adapter.now,"temperature_c":40.0,"throttled_hex":"0x0"}
        self.adapter.read_metrics = values; result = self.collect()
        self.assertEqual(result["data"]["swap_in_delta"], 6)
    def test_evidence_quota_blocks_before_overflow(self):
        self.adapter.log = b"x" * 512
        with mock.patch.object(metrics, "EVIDENCE_LIMIT", 300): result = self.collect(duration=2)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("EVIDENCE_QUOTA", result["reason_codes"])


if __name__ == "__main__": unittest.main()
