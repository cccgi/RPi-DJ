#!/usr/bin/env python3
"""Tests for Ticket [2.17] and [2.18]: preliminary audio acceptance gate."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

# Ensure tools and .testdeps are in path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".testdeps"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import contracts
import acceptance


class AcceptanceBundleHelper:
    """Helper to build consistent passing synthetic bundles on disk."""

    @staticmethod
    def create(base_dir: Path, profile: str = "2gb") -> dict[str, Any]:
        inputs_dir = base_dir / "inputs"
        evidence_dir = base_dir / "evidence" / "current"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        evidence_dir.mkdir(parents=True, exist_ok=True)

        env_path = base_dir / "appliance.env"
        env_content = (
            f"RPI_DJ_SPEC_VERSION=1\n"
            f"RPI_DJ_PROFILE={profile}\n"
            f"RPI_DJ_USER=dj\n"
            f"RPI_DJ_MIXxx_VERSION=2.5.0\n"
            f"RPI_DJ_AUDIO_BACKEND=ALSA\n"
            f"RPI_DJ_DECKS=2\n"
            f"RPI_DJ_SOAK_SECONDS=1800\n"
        )
        env_path.write_bytes(env_content.encode("utf-8"))

        run_id = "00000000-0000-0000-0000-000000000001"
        boot_id = "00000000-0000-0000-0000-0000000000b0"
        trial1_id = "00000000-0000-0000-0000-000000000002"
        trial2_id = "00000000-0000-0000-0000-000000000003"
        trial3_id = "00000000-0000-0000-0000-000000000004"

        # Raw artifact files
        bin_file = base_dir / "mixxx_bin"
        bin_file.write_bytes(b"\x7fELFfake_mixxx_binary_content")
        bin_sha = contracts.sha256_file(bin_file)

        src_file = base_dir / "mixxx_src.cpp"
        src_file.write_bytes(b"// mixxx source code stub\n")
        src_sha = contracts.sha256_file(src_file)

        desc_file = evidence_dir / "descriptor.txt"
        desc_file.write_bytes(b"FLX10 USB Audio Descriptor\n")
        desc_sha = contracts.sha256_file(desc_file)

        obs_file = evidence_dir / "observation.txt"
        obs_file.write_bytes(b"physical main cue isolation confirmed, 0 dropouts\n")
        obs_sha = contracts.sha256_file(obs_file)

        ev1_events = evidence_dir / "trial1_events.log"
        ev1_events.write_bytes(b"events trial 1\n")
        ev1_events_sha = contracts.sha256_file(ev1_events)

        ev2_events = evidence_dir / "trial2_events.log"
        ev2_events.write_bytes(b"events trial 2\n")
        ev2_events_sha = contracts.sha256_file(ev2_events)

        ev3_events = evidence_dir / "trial3_events.log"
        ev3_events.write_bytes(b"events trial 3\n")
        ev3_events_sha = contracts.sha256_file(ev3_events)

        metrics_log = evidence_dir / "metrics.jsonl"
        metrics_log.write_bytes(b'{"sample":1}\n')
        metrics_log_sha = contracts.sha256_file(metrics_log)

        # 1. Device Lock
        dev_lock_path = inputs_dir / "device-lock.json"
        dev_lock = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "data": {
                "vid": "2b73",
                "pid": "0041",
                "serial": "TEST-FLX10",
                "physical_usb_path": "1-1.2",
                "firmware": "1.00",
                "usb_port_selection": "direct-rear",
                "descriptor_artifact": "/srv/rpi-dj/evidence/current/descriptor.txt",
                "descriptor_sha256": desc_sha,
                "operator": "test-operator",
            },
        }
        dev_lock_path.write_text(json.dumps(dev_lock, indent=2), encoding="utf-8")
        dev_sha = contracts.canonical_sha256(dev_lock)

        # 2. Caps evidence
        caps_path = evidence_dir / "caps.json"
        caps_raw = base_dir / "stream.raw"
        caps_raw.write_bytes(b"audio stream\n")
        caps_obj = {
            "schema_version": 1,
            "kind": "caps",
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "identity_sha256": dev_sha,
            "artifacts": [],
            "data": {
                "pcm": "hw:0,0",
                "rate": 48000,
                "format": "S32_LE",
                "channels": 4,
                "period_frames": 256,
                "buffer_frames": 1024,
                "verified_open": True,
                "stream_artifact": "/srv/rpi-dj/stream.raw",
            },
        }
        caps_path.write_text(json.dumps(caps_obj, indent=2), encoding="utf-8")
        caps_sha = contracts.sha256_file(caps_path)

        # 3. Route Lock
        route_lock_path = inputs_dir / "route-lock.json"
        route_lock = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "data": {
                "device_sha256": dev_sha,
                "caps_sha256": caps_sha,
                "main": [0, 1],
                "cue": [2, 3],
                "mixing": "internal",
                "physical_controls": "verified",
                "probes": [{"report": "/srv/rpi-dj/probe.json", "sha256": desc_sha}],
                "observation_artifact": "/srv/rpi-dj/route-obs.txt",
                "observation_sha256": obs_sha,
                "operator": "test-operator",
                "main_cue_isolation_confirmed": True,
            },
        }
        route_lock_path.write_text(json.dumps(route_lock, indent=2), encoding="utf-8")
        route_sha = contracts.sha256_file(route_lock_path)

        # 4. Profile evidence & Lock
        prof_evidence_path = evidence_dir / "profile.json"
        prof_obj = {
            "schema_version": 1,
            "kind": "profile",
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "identity_sha256": dev_sha,
            "artifacts": [],
            "data": {
                "settings_path": "/var/lib/rpi-dj/profiles/2gb/mixxx",
                "cfg_sha256": desc_sha,
                "sound_sha256": obs_sha,
                "device_sha256": dev_sha,
                "route_sha256": route_sha,
            },
        }
        prof_evidence_path.write_text(json.dumps(prof_obj, indent=2), encoding="utf-8")
        prof_sha = contracts.sha256_file(prof_evidence_path)

        prof_lock_path = inputs_dir / "profile-lock.json"
        prof_lock = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "data": {
                "device_sha256": dev_sha,
                "route_sha256": route_sha,
                "mixxx_binary_sha256": bin_sha,
                "cfg_sha256": desc_sha,
                "sound_sha256": obs_sha,
                "seed_dir": "/srv/rpi-dj/inputs/profile-seed",
                "sound_fields": [{"xpath": "Sound/Master", "attribute": "device", "value": "hw:0,0"}],
                "cfg_fields": [{"section": "Sound", "key": "Master", "value": "hw:0,0"}],
                "alsa_device_xpath": "Sound/Master",
                "alsa_device_attribute": "device",
                "alsa_device_template": "hw:{card_index}",
                "source_artifacts": [{"path": "/srv/rpi-dj/src.cpp", "sha256": src_sha}],
                "operator": "test-operator",
                "autoplay_disabled_confirmed": True,
                "load_protection_confirmed": True,
                "engine_buffer_frames": 1024,
            },
        }
        prof_lock_path.write_text(json.dumps(prof_lock, indent=2), encoding="utf-8")

        # 5. Platform Lock
        plat_lock_path = inputs_dir / "platform-lock.json"
        plat_lock = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "data": {
                "os_id": "debian",
                "os_version": "13",
                "image_url": "https://example.com/image.iso",
                "image_sha256": desc_sha,
                "kernel_release": "6.12.20+rpt-rpi-2712",
                "architecture": "aarch64",
                "mixxx_version": "2.5.0",
                "mixxx_commit": "a" * 40,
                "mixxx_binary_sha256": bin_sha,
                "mixxx_app_id": "org.mixxx.Mixxx",
                "packages": [],
                "source_artifacts": [{"path": "/srv/rpi-dj/src.cpp", "sha256": src_sha}],
                "primary_output": "DSI-1",
                "touch_identifier": "official-touch",
                "output_transform": "normal",
                "primary_mode": "1920x1080",
                "baseline_cli": ["--full-screen", "--settings-path"],
                "log_evidence": {
                    "source_path": "/srv/rpi-dj/mixxx_src.cpp",
                    "source_sha256": src_sha,
                    "xrun_patterns": ["XRUN!"],
                    "audio_open_patterns": ["audio-open"],
                },
                "operator": "test-operator",
            },
        }
        plat_lock_path.write_text(json.dumps(plat_lock, indent=2), encoding="utf-8")
        plat_sha = contracts.sha256_file(plat_lock_path)

        # 6. Metrics Summary
        metrics_summary_path = evidence_dir / "metrics-summary.json"
        mem_avail = 250000 if profile == "2gb" else 150000
        metrics_summary = {
            "schema_version": 1,
            "kind": "metrics-summary",
            "run_id": run_id,
            "status": "pass",
            "reason_codes": [],
            "identity_sha256": dev_sha,
            "artifacts": [
                {
                    "path": "/srv/rpi-dj/evidence/current/metrics.jsonl",
                    "sha256": metrics_log_sha,
                    "bytes": metrics_log.stat().st_size,
                }
            ],
            "data": {
                "boot_id": boot_id,
                "start_monotonic_ns": 1_000_000_000,
                "end_monotonic_ns": 1801_000_000_000,
                "platform_sha256": plat_sha,
                "device_sha256": dev_sha,
                "caps_sha256": caps_sha,
                "route_sha256": route_sha,
                "profile_sha256": prof_sha,
                "mixxx_binary_sha256": bin_sha,
                "context_unchanged": True,
                "duration_s": 1800.5,
                "samples": 905,
                "max_gap_s": 2.1,
                "min_available_kib": mem_avail,
                "max_rss_kib": 120000,
                "swap_in_delta": 0,
                "swap_out_delta": 0,
                "max_temperature_c": 52.5,
                "throttled_nonzero": False,
                "device_lost": False,
                "process_changed": False,
                "log_complete": True,
                "xruns": 0,
                "audio_open_observed": True,
            },
        }
        metrics_summary_path.write_text(json.dumps(metrics_summary, indent=2), encoding="utf-8")
        metrics_summary_sha = contracts.sha256_file(metrics_summary_path)

        # 7. Reconnect trial artifacts
        def make_trial_artifact(t_run: str, t_num: int, events_sha: str) -> Path:
            p = evidence_dir / f"rearm-{t_num}.json"
            ev = {
                "schema_version": 1,
                "trial_run_id": t_run,
                "boot_id": boot_id,
                "device_sha256": dev_sha,
                "profile_sha256": prof_sha,
                "events_artifact": f"/srv/rpi-dj/evidence/current/trial{t_num}_events.log",
                "events_sha256": events_sha,
                "observed_unplug_monotonic_ns": (1805 + t_num * 10) * 1_000_000_000,
                "observed_replug_monotonic_ns": (1805 + t_num * 10 + 4) * 1_000_000_000,
                "child_stopped_monotonic_ns": (1805 + t_num * 10 + 2) * 1_000_000_000,
                "explicit_rearm_monotonic_ns": (1805 + t_num * 10 + 5) * 1_000_000_000,
                "rearmed_profile_artifact": "/srv/rpi-dj/evidence/current/profile.json",
                "rearmed_profile_sha256": prof_sha,
                "rearmed_successfully": True,
            }
            p.write_text(json.dumps(ev, indent=2), encoding="utf-8")
            return p

        t1_file = make_trial_artifact(trial1_id, 1, ev1_events_sha)
        t2_file = make_trial_artifact(trial2_id, 2, ev2_events_sha)
        t3_file = make_trial_artifact(trial3_id, 3, ev3_events_sha)

        t1_sha = contracts.sha256_file(t1_file)
        t2_sha = contracts.sha256_file(t2_file)
        t3_sha = contracts.sha256_file(t3_file)

        # 8. Bench Attestation
        att_path = inputs_dir / "bench-attestation.json"
        att = {
            "schema_version": 1,
            "status": "pass",
            "reason_codes": [],
            "data": {
                "run_id": run_id,
                "boot_id": boot_id,
                "metrics_sha256": metrics_summary_sha,
                "device_sha256": dev_sha,
                "route_sha256": route_sha,
                "profile_sha256": prof_sha,
                "operator": "test-operator",
                "two_decks_active_seconds": 1805,
                "main_cue_isolation_confirmed": True,
                "dropouts_observed": 0,
                "observation_artifact": "/srv/rpi-dj/evidence/current/observation.txt",
                "observation_sha256": obs_sha,
                "reconnect_trials": [
                    {
                        "run_id": trial1_id,
                        "boot_id": boot_id,
                        "start_monotonic_ns": 1810_000_000_000,
                        "end_monotonic_ns": 1825_000_000_000,
                        "unplug_time_s": 1815.0,
                        "replug_time_s": 1819.0,
                        "stopped_within_s": 2.0,
                        "auto_resume": False,
                        "rearmed_successfully": True,
                        "artifact": f"/srv/rpi-dj/evidence/current/{t1_file.name}",
                        "sha256": t1_sha,
                    },
                    {
                        "run_id": trial2_id,
                        "boot_id": boot_id,
                        "start_monotonic_ns": 1826_000_000_000,
                        "end_monotonic_ns": 1840_000_000_000,
                        "unplug_time_s": 1825.0,
                        "replug_time_s": 1829.0,
                        "stopped_within_s": 2.0,
                        "auto_resume": False,
                        "rearmed_successfully": True,
                        "artifact": f"/srv/rpi-dj/evidence/current/{t2_file.name}",
                        "sha256": t2_sha,
                    },
                    {
                        "run_id": trial3_id,
                        "boot_id": boot_id,
                        "start_monotonic_ns": 1841_000_000_000,
                        "end_monotonic_ns": 1860_000_000_000,
                        "unplug_time_s": 1835.0,
                        "replug_time_s": 1839.0,
                        "stopped_within_s": 2.0,
                        "auto_resume": False,
                        "rearmed_successfully": True,
                        "artifact": f"/srv/rpi-dj/evidence/current/{t3_file.name}",
                        "sha256": t3_sha,
                    },
                ],
            },
        }
        att_path.write_text(json.dumps(att, indent=2), encoding="utf-8")

        # 9. Device report
        dev_json_path = evidence_dir / "device.json"
        dev_obj = {
            "schema_version": 1,
            "kind": "device",
            "run_id": str(uuid.uuid4()),
            "status": "pass",
            "reason_codes": [],
            "identity_sha256": dev_sha,
            "artifacts": [],
            "data": {
                "usb_sysfs": "/sys/devices/platform/soc/usb1",
                "usb_instance": "1-1.2:1.0",
                "card_index": 0,
                "card_id": "FLX10",
                "pcm_device": 0,
                "midi_ports": ["hw:0,0,0"],
                "descriptor_sha256": desc_sha,
            },
        }
        dev_json_path.write_text(json.dumps(dev_obj, indent=2), encoding="utf-8")

        return {
            "base_dir": base_dir,
            "inputs_dir": inputs_dir,
            "evidence_dir": evidence_dir,
            "env_path": env_path,
            "metrics_summary_path": metrics_summary_path,
            "attestation_path": att_path,
            "obs_file": obs_file,
            "dev_lock_path": dev_lock_path,
            "route_lock_path": route_lock_path,
            "prof_lock_path": prof_lock_path,
            "plat_lock_path": plat_lock_path,
            "caps_path": caps_path,
            "prof_evidence_path": prof_evidence_path,
            "dev_sha": dev_sha,
            "route_sha": route_sha,
            "prof_sha": prof_sha,
            "plat_sha": plat_sha,
            "bin_sha": bin_sha,
            "desc_sha": desc_sha,
            "run_id": run_id,
            "boot_id": boot_id,
            "t1_file": t1_file,
        }


class AcceptanceGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="rpi-dj-acceptance-test-")
        self.root = Path(self.temp_dir.name)
        self.schema = ROOT / "spec" / "contracts.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _eval(self, bundle: dict[str, Any]) -> dict[str, Any]:
        return acceptance.evaluate(
            evidence_dir=bundle["evidence_dir"],
            inputs_dir=bundle["inputs_dir"],
            env_path=bundle["env_path"],
            schema_path=self.schema,
        )

    def _run_cli(self, bundle: dict[str, Any], out_name: str = "acceptance.json") -> tuple[int, dict[str, Any]]:
        out_path = bundle["evidence_dir"] / out_name
        argv = [
            "--evidence-dir", str(bundle["evidence_dir"]),
            "--inputs-dir", str(bundle["inputs_dir"]),
            "--env", str(bundle["env_path"]),
            "--schema", str(self.schema),
            "--out", str(out_path),
        ]
        ret = acceptance.main(argv)
        report = contracts.read_json(out_path)
        contracts.validate("acceptance", report, self.schema)
        return ret, report

    # 1. Baseline passing bundles
    def test_passing_bundle_2gb(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "b_2gb", profile="2gb")
        ret, report = self._run_cli(b)
        self.assertEqual(ret, 0)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["reason_codes"], [])
        self.assertEqual(report["data"]["scope"], "phase2-preliminary")
        self.assertEqual(report["data"]["profile"], "2gb")
        self.assertFalse(report["data"]["production_qualified"])
        self.assertEqual(len(report["data"]["checks"]), len(acceptance.CHECK_IDS))
        self.assertTrue(all(c["status"] == "pass" for c in report["data"]["checks"]))
        check_ids = [c["id"] for c in report["data"]["checks"]]
        self.assertEqual(check_ids, list(acceptance.CHECK_IDS))

    def test_passing_bundle_1gb(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "b_1gb", profile="1gb")
        ret, report = self._run_cli(b)
        self.assertEqual(ret, 0)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["data"]["profile"], "1gb")
        self.assertFalse(report["data"]["production_qualified"])
        mem_check = next(c for c in report["data"]["checks"] if c["id"] == "memory")
        self.assertEqual(mem_check["status"], "pass")

    # 2. Evaluator never writes input files
    def test_evaluator_never_writes_input_files(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "b_immutable", profile="2gb")
        inputs_dir = b["inputs_dir"]
        before_hashes = {f.name: contracts.sha256_file(f) for f in inputs_dir.iterdir() if f.is_file()}

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 0)

        after_hashes = {f.name: contracts.sha256_file(f) for f in inputs_dir.iterdir() if f.is_file()}
        self.assertEqual(before_hashes, after_hashes, "Evaluator modified or created input files!")

    # 3. Mutation: missing attestation
    def test_mutation_missing_attestation(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_no_att", profile="2gb")
        b["attestation_path"].unlink()
        ret, report = self._run_cli(b)
        self.assertEqual(ret, 3)
        self.assertEqual(report["status"], "blocked")
        self.assertIn("ATTESTATION_MISSING", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["physical_audio"]["status"], "blocked")
        self.assertEqual(checks["two_decks"]["status"], "blocked")
        self.assertEqual(checks["reconnect"]["status"], "blocked")

    # 4. Mutation: null dropouts
    def test_mutation_null_dropouts(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_null_drop", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["dropouts_observed"] = None
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 3)
        self.assertEqual(report["status"], "blocked")
        self.assertIn("DROPOUTS_UNKNOWN", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["physical_audio"]["status"], "blocked")

    # 5. Mutation: xrun1
    def test_mutation_xrun1(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_xrun1", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["xruns"] = 1
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        # update attestation metrics_sha256
        new_m_sha = contracts.sha256_file(b["metrics_summary_path"])
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = new_m_sha
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("XRUN_OBSERVED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["xruns"]["status"], "fail")

    # 6. Mutation: duration1799
    def test_mutation_duration1799(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_dur1799", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["duration_s"] = 1799.0
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("DURATION_INSUFFICIENT", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["duration"]["status"], "fail")

    # 7. Mutation: sample900
    def test_mutation_sample900(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_samp900", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["samples"] = 900
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("INSUFFICIENT_SAMPLES", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["samples"]["status"], "fail")

    # 8. Mutation: gap5.1
    def test_mutation_gap5_1(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_gap51", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["max_gap_s"] = 5.1
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("SAMPLE_GAP", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["gaps"]["status"], "fail")

    # 9. Mutation: swapped run_id
    def test_mutation_swapped_run_id(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_swap_run", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["run_id"] = "ffffffff-ffff-ffff-ffff-ffffffffffff"
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])

    # 10. Mutation: mismatched device hash
    def test_mutation_mismatched_device_hash(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_dev_hash", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["device_sha256"] = "f" * 64
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["identity"]["status"], "fail")

    # 11. Mutation: mismatched caps hash
    def test_mutation_mismatched_caps_hash(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_caps_hash", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["caps_sha256"] = "c" * 64
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["route"]["status"], "fail")

    # 12. Mutation: mismatched route hash
    def test_mutation_mismatched_route_hash(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_route_hash", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["route_sha256"] = "e" * 64
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["route"]["status"], "fail")

    # 13. Mutation: mismatched profile hash
    def test_mutation_mismatched_profile_hash(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_prof_hash", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["profile_sha256"] = "d" * 64
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["profile"]["status"], "fail")

    # 14. Mutation: altered raw artifact
    def test_mutation_altered_raw_artifact(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_altered_art", profile="2gb")
        # Tamper with observation file content so actual sha differs from observation_sha256
        b["obs_file"].write_bytes(b"tampered content\n")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("EVIDENCE_MISMATCH", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["physical_audio"]["status"], "fail")

    # 15. Mutation: unknown thermal
    def test_mutation_unknown_thermal(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_unk_therm", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["max_temperature_c"] = None
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 3)
        self.assertEqual(report["status"], "blocked")
        self.assertIn("THERMAL_UNKNOWN", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["thermal"]["status"], "blocked")

    # 16. Mutation: throttle bit
    def test_mutation_throttle_bit(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_throttle", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["throttled_nonzero"] = True
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("THROTTLING_OBSERVED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["thermal"]["status"], "fail")

    # 17. Mutation: memory below threshold (2gb)
    def test_mutation_memory_below_threshold_2gb(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_mem_2gb", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["min_available_kib"] = 199999
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("MEMORY_BELOW_THRESHOLD", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["memory"]["status"], "fail")

    # 18. Mutation: memory below threshold (1gb)
    def test_mutation_memory_below_threshold_1gb(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_mem_1gb", profile="1gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["min_available_kib"] = 99999
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("MEMORY_BELOW_THRESHOLD", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["memory"]["status"], "fail")

    # 19. Separate 1gb qualification: never inherits 2gb pass
    def test_independent_1gb_threshold_never_inherits_2gb_pass(self) -> None:
        # 150000 KiB passes 1gb threshold (>= 100000), but fails 2gb threshold (>= 200000)
        b_1gb = AcceptanceBundleHelper.create(self.root / "indep_1gb", profile="1gb")
        m = contracts.read_json(b_1gb["metrics_summary_path"])
        m["data"]["min_available_kib"] = 150000
        b_1gb["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b_1gb["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b_1gb["metrics_summary_path"])
        b_1gb["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret1, rep1 = self._run_cli(b_1gb)
        self.assertEqual(ret1, 0)
        self.assertEqual(rep1["status"], "pass")

        # Now test exact same telemetry under 2gb profile
        b_2gb = AcceptanceBundleHelper.create(self.root / "indep_2gb", profile="2gb")
        m2 = contracts.read_json(b_2gb["metrics_summary_path"])
        m2["data"]["min_available_kib"] = 150000
        b_2gb["metrics_summary_path"].write_text(json.dumps(m2, indent=2), encoding="utf-8")
        att2 = contracts.read_json(b_2gb["attestation_path"])
        att2["data"]["metrics_sha256"] = contracts.sha256_file(b_2gb["metrics_summary_path"])
        b_2gb["attestation_path"].write_text(json.dumps(att2, indent=2), encoding="utf-8")

        ret2, rep2 = self._run_cli(b_2gb)
        self.assertEqual(ret2, 4)
        self.assertEqual(rep2["status"], "fail")
        self.assertIn("MEMORY_BELOW_THRESHOLD", rep2["reason_codes"])

    # 20. Mutation: swap delta
    def test_mutation_swap_delta(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_swap", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["swap_in_delta"] = 1
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("SWAP_ACTIVITY_OBSERVED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["swap"]["status"], "fail")

    # 21. Mutation: PID change
    def test_mutation_pid_change(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_pid", profile="2gb")
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["process_changed"] = True
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("PROCESS_CHANGED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["continuity"]["status"], "fail")

    # 22. Mutation: missing reconnect trials
    def test_mutation_missing_reconnect(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_miss_rec", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["reconnect_trials"] = att["data"]["reconnect_trials"][:2]
        # write invalid trial count (bypassing contracts.validate for attestation)
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["reconnect"]["status"], "fail")

    # 23. Mutation: auto-resume
    def test_mutation_auto_resume(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_autoresume", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["reconnect_trials"][0]["auto_resume"] = True
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("AUTO_RESUME_OBSERVED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["reconnect"]["status"], "fail")

    # 24. Mutation: stop > 6s
    def test_mutation_stop_exceeded(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_stop6s", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["reconnect_trials"][0]["stopped_within_s"] = 6.1
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("STOP_TIME_EXCEEDED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["reconnect"]["status"], "fail")

    # 25. Mutation: failed rearm
    def test_mutation_failed_rearm(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_fail_rearm", profile="2gb")
        att = contracts.read_json(b["attestation_path"])
        att["data"]["reconnect_trials"][0]["rearmed_successfully"] = False
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("REARM_FAILED", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["reconnect"]["status"], "fail")

    # 26. Combined fail + blocked precedence: fail MUST dominate blocked
    def test_combined_fail_and_blocked_precedence(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "m_fail_blocked", profile="2gb")
        # Cause a fail: xrun = 1
        m = contracts.read_json(b["metrics_summary_path"])
        m["data"]["xruns"] = 1
        b["metrics_summary_path"].write_text(json.dumps(m, indent=2), encoding="utf-8")
        # Cause a blocked: dropouts_observed = None
        att = contracts.read_json(b["attestation_path"])
        att["data"]["dropouts_observed"] = None
        att["data"]["metrics_sha256"] = contracts.sha256_file(b["metrics_summary_path"])
        b["attestation_path"].write_text(json.dumps(att, indent=2), encoding="utf-8")

        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4, "Precedence violation: fail must dominate blocked!")
        self.assertEqual(report["status"], "fail")
        # Must contain both reason codes
        self.assertIn("XRUN_OBSERVED", report["reason_codes"])
        self.assertIn("DROPOUTS_UNKNOWN", report["reason_codes"])
        checks = {c["id"]: c for c in report["data"]["checks"]}
        self.assertEqual(checks["xruns"]["status"], "fail")
        self.assertEqual(checks["physical_audio"]["status"], "blocked")

    # 27. CLI: Invalid arguments exit with code 2
    def test_invalid_cli_arguments_exit_2(self) -> None:
        argv = ["--evidence-dir", str(self.root / "nonexistent")]
        with self.assertRaises(SystemExit) as cm:
            acceptance.main(argv)
        self.assertEqual(cm.exception.code, 2)

        argv2 = [
            "--evidence-dir", str(self.root),
            "--inputs-dir", str(self.root),
            "--env", str(self.root / "appliance.env"),
            "--schema", str(self.root / "nonexistent_schema.json"),
            "--out", str(self.root / "out.json"),
        ]
        ret = acceptance.main(argv2)
        self.assertEqual(ret, 2)

    # 28. Browser SMB: Check passes in standard bundle
    def test_browser_smb_check_passes_in_bundle(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "b_browser_smb", profile="2gb")
        ret, report = self._run_cli(b)
        self.assertEqual(ret, 0)
        browser_check = next(c for c in report["data"]["checks"] if c["id"] == "browser_smb")
        self.assertEqual(browser_check["status"], "pass")

    # 29. Browser SMB: Staged WAV promotes, emits refresh, and updates visibility seam
    def test_browser_smb_media_ingest_and_visibility_seam(self) -> None:
        from tools import media_ingest
        from tools.browser_navigation import BrowserNavigator, BrowserNode, BrowserState

        music_root = self.root / "music"
        incoming = music_root / ".incoming"
        internal = music_root / "Internal"
        incoming.mkdir(parents=True, exist_ok=True)
        internal.mkdir(parents=True, exist_ok=True)
        queue_file = self.root / "queue.jsonl"

        # Stage WAV file
        wav = incoming / "test_track.wav"
        wav.write_bytes(b"RIFF" + b"\x00" * 40)

        # First observation
        t0 = 1_000_000_000
        res0 = media_ingest.scan_once(music_root, queue_file, t0)
        self.assertEqual(len(res0), 1)
        self.assertEqual(res0[0].status, "deferred")

        # Stable observation after 6 seconds (> 5s contract)
        t1 = t0 + 6_000_000_000
        res1 = media_ingest.scan_once(music_root, queue_file, t1)
        self.assertEqual(len(res1), 1)
        self.assertEqual(res1[0].status, "accepted")
        promoted = internal / "test_track.wav"
        self.assertTrue(promoted.is_file())

        # Verify queue record
        lines = queue_file.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["kind"], "refresh_directory")
        self.assertEqual(record["path"], str(internal).replace("\\", "/"))

        # Verify browser visibility seam preserves state
        nav = BrowserNavigator()
        root_node = BrowserNode("Internal", "Internal", "source", (), ("test_track.wav",), None)
        state = BrowserState("tree", "Internal", None, (), "")
        next_state, cmds = nav.transition(state, "VIEW", root_node)
        self.assertEqual(next_state.focus, "tracks")
        self.assertEqual(next_state.selected_track_id, "test_track.wav")

    # 30. Browser SMB: Fails when evidence reports failure
    def test_browser_smb_fails_when_evidence_reports_fail(self) -> None:
        b = AcceptanceBundleHelper.create(self.root / "b_browser_fail", profile="2gb")
        ev_dir = Path(b["evidence_dir"])
        (ev_dir / "browser_smb.json").write_text(
            json.dumps({"status": "fail", "reason_codes": ["BROWSER_SEAM_TIMEOUT"]}),
            encoding="utf-8"
        )
        ret, report = self._run_cli(b)
        self.assertEqual(ret, 4)
        self.assertEqual(report["status"], "fail")
        self.assertIn("BROWSER_SMB_FAILED", report["reason_codes"])


if __name__ == "__main__":
    unittest.main()
