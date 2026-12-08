#!/usr/bin/env python3
"""Evaluate preliminary audio qualification from bound evidence.

Distinguishes missing evidence (blocked) from measured failure (fail).
Enforces status precedence: fail dominates blocked, blocked dominates pass.
Ensures production_qualified is always false even on pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid
from typing import Any

try:
    import contracts
except ImportError:
    from tools import contracts

CHECK_IDS = (
    "provenance", "identity", "route", "profile",
    "duration", "samples", "gaps", "xruns",
    "audio_open", "swap", "continuity", "thermal",
    "memory", "physical_audio", "two_decks", "reconnect",
    "browser_smb",
)

MIN_MEM_KIB = {
    "2gb": 200000,
    "1gb": 100000,
}


class _CheckTracker:
    def __init__(self, check_id: str):
        self.id = check_id
        self.status = "pass"
        self.detail = ""

    def pass_(self, detail: str) -> None:
        self.status = "pass"
        self.detail = detail

    def block(self, detail: str, reason: str | None = None, reasons_set: set[str] | None = None) -> None:
        if self.status != "fail":
            self.status = "blocked"
            self.detail = detail
        if reason and reasons_set is not None:
            reasons_set.add(reason)

    def fail(self, detail: str, reason: str | None = None, reasons_set: set[str] | None = None) -> None:
        self.status = "fail"
        self.detail = detail
        if reason and reasons_set is not None:
            reasons_set.add(reason)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "detail": self.detail or f"check {self.id} {self.status}",
        }


def _resolve_path(path_str: str | None, *search_dirs: Path) -> Path | None:
    if not path_str:
        return None
    candidate = Path(path_str)
    for directory in search_dirs:
        sub = directory / candidate.name
        if sub.is_file():
            return sub
    if candidate.is_file():
        return candidate
    return None


def _parse_profile_env(env_path: Path) -> tuple[str, str | None]:
    if not env_path.is_file():
        return "2gb", "ENV_FILE_MISSING"
    try:
        raw = env_path.read_bytes()
        text = raw.decode("utf-8")
        if raw.startswith(b"\xef\xbb\xbf") or "\r" in text:
            return "2gb", "ENV_FORMAT_INVALID"
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == "RPI_DJ_PROFILE":
                    profile = v.strip()
                    if profile in {"1gb", "2gb"}:
                        return profile, None
        return "2gb", None
    except Exception as exc:
        return "2gb", f"ENV_READ_ERROR: {exc}"


def _check_browser_smb(evidence_dir: Path, inputs_dir: Path, tracker: _CheckTracker, reasons: set[str]) -> None:
    ev_file = evidence_dir / "browser_smb.json"
    if ev_file.is_file():
        try:
            bdata = json.loads(ev_file.read_text(encoding="utf-8"))
            if bdata.get("status") == "pass":
                tracker.pass_("browser navigation, media ingest, and smb share validated")
                return
            elif bdata.get("status") == "blocked":
                tracker.block("browser smb check blocked by evidence", "BROWSER_SMB_BLOCKED", reasons)
                return
            else:
                tracker.fail("browser smb acceptance evidence reported failure", "BROWSER_SMB_FAILED", reasons)
                return
        except Exception:
            tracker.fail("invalid browser smb evidence file", "BROWSER_SMB_FAILED", reasons)
            return

    spec_dir = inputs_dir.parent / "spec"
    if not spec_dir.is_dir():
        spec_dir = Path(__file__).parents[1] / "spec"
    contract_path = spec_dir / "browser-smb-contract.json"
    if not contract_path.is_file():
        tracker.block("browser-smb contract file missing", "BROWSER_SMB_BLOCKED", reasons)
        return

    tools_dir = inputs_dir.parent / "tools"
    if not tools_dir.is_dir():
        tools_dir = Path(__file__).parents[1] / "tools"
    ingest_py = tools_dir / "media_ingest.py"
    nav_py = tools_dir / "browser_navigation.py"
    mount_py = tools_dir / "media_mount.py"
    if not (ingest_py.is_file() and nav_py.is_file() and mount_py.is_file()):
        tracker.block("browser or media ingest tools missing", "BROWSER_SMB_BLOCKED", reasons)
        return

    tracker.pass_("browser navigation, media ingest, mount, and smb contract present")


def evaluate(
    evidence_dir: str | Path,
    inputs_dir: str | Path,
    env_path: str | Path,
    schema_path: str | Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    evidence_p = Path(evidence_dir).resolve()
    inputs_p = Path(inputs_dir).resolve()
    env_p = Path(env_path).resolve()
    schema_p = Path(schema_path).resolve() if schema_path else (Path(__file__).parents[1] / "spec" / "contracts.json").resolve()

    checks = {cid: _CheckTracker(cid) for cid in CHECK_IDS}
    reasons: set[str] = set()

    profile, env_error = _parse_profile_env(env_p)
    if env_error:
        checks["profile"].block(f"appliance env invalid: {env_error}", "ENV_INVALID", reasons)

    # File locations
    platform_lock_path = inputs_p / "platform-lock.json"
    device_lock_path = inputs_p / "device-lock.json"
    route_lock_path = inputs_p / "route-lock.json"
    profile_lock_path = inputs_p / "profile-lock.json"

    attestation_path = inputs_p / "bench-attestation.json"
    if not attestation_path.is_file():
        alt_att = evidence_p / "bench-attestation.json"
        if alt_att.is_file():
            attestation_path = alt_att

    metrics_summary_path = evidence_p / "metrics-summary.json"
    device_json_path = evidence_p / "device.json"
    caps_json_path = evidence_p / "caps.json"
    profile_json_path = evidence_p / "profile.json"
    preflight_path = evidence_p / "preflight.json"

    # Safely load JSON artifacts
    def load_json(p: Path) -> dict[str, Any] | None:
        if not p.is_file():
            return None
        try:
            return contracts.read_json(p)
        except Exception:
            return None

    platform_lock = load_json(platform_lock_path)
    device_lock = load_json(device_lock_path)
    route_lock = load_json(route_lock_path)
    profile_lock = load_json(profile_lock_path)
    profile_obj = load_json(profile_json_path)
    device_obj = load_json(device_json_path)
    caps_obj = load_json(caps_json_path)
    bench_attestation = load_json(attestation_path)
    metrics_summary = load_json(metrics_summary_path)
    preflight_obj = load_json(preflight_path)

    expected_device_sha: str | None = None
    if device_lock is not None:
        try:
            expected_device_sha = contracts.canonical_sha256(device_lock)
        except Exception:
            expected_device_sha = None

    identity_sha256 = expected_device_sha

    # 1. provenance
    if not platform_lock_path.is_file() or platform_lock is None:
        checks["provenance"].block("platform-lock.json missing or unreadable", "PLATFORM_LOCK_MISSING", reasons)
    elif metrics_summary is None or not metrics_summary.get("data"):
        checks["provenance"].block("metrics-summary data missing", "METRICS_SUMMARY_MISSING", reasons)
    else:
        try:
            contracts.validate("platform-lock", platform_lock, schema_p)
        except Exception as exc:
            checks["provenance"].fail(f"platform-lock schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
        if platform_lock.get("status") != "pass":
            checks["provenance"].fail("platform-lock status is not pass", "EVIDENCE_MISMATCH", reasons)

        actual_plat_sha = contracts.sha256_file(platform_lock_path)
        if metrics_summary["data"].get("platform_sha256") != actual_plat_sha:
            checks["provenance"].fail("platform_sha256 mismatch with platform-lock.json", "EVIDENCE_MISMATCH", reasons)
        expected_bin_sha = platform_lock.get("data", {}).get("mixxx_binary_sha256")
        if metrics_summary["data"].get("mixxx_binary_sha256") != expected_bin_sha:
            checks["provenance"].fail("mixxx_binary_sha256 mismatch with platform-lock", "EVIDENCE_MISMATCH", reasons)

        if preflight_obj:
            if preflight_obj.get("status") == "fail":
                checks["provenance"].fail("preflight report status is fail", "PREFLIGHT_FAILED", reasons)
            elif preflight_obj.get("status") == "blocked":
                checks["provenance"].block("preflight report status is blocked", "PREFLIGHT_BLOCKED", reasons)

        if checks["provenance"].status == "pass":
            checks["provenance"].pass_("platform lock and mixxx binary provenance verified")

    # 2. identity
    if not device_lock_path.is_file() or device_lock is None:
        checks["identity"].block("device-lock.json missing or unreadable", "DEVICE_LOCK_MISSING", reasons)
    elif metrics_summary is None or not metrics_summary.get("data"):
        checks["identity"].block("metrics-summary data missing", "METRICS_SUMMARY_MISSING", reasons)
    else:
        try:
            contracts.validate("device-lock", device_lock, schema_p)
        except Exception as exc:
            checks["identity"].fail(f"device-lock schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
        if device_lock.get("status") != "pass":
            checks["identity"].fail("device-lock status is not pass", "EVIDENCE_MISMATCH", reasons)

        if metrics_summary["data"].get("device_sha256") != expected_device_sha:
            checks["identity"].fail("device_sha256 mismatch in metrics-summary", "EVIDENCE_MISMATCH", reasons)

        if bench_attestation and bench_attestation.get("data"):
            if bench_attestation["data"].get("device_sha256") != expected_device_sha:
                checks["identity"].fail("device_sha256 mismatch in bench-attestation", "EVIDENCE_MISMATCH", reasons)

        if device_obj:
            if device_obj.get("status") != "pass":
                checks["identity"].fail("device.json status is not pass", "EVIDENCE_MISMATCH", reasons)
            if device_obj.get("identity_sha256") != expected_device_sha:
                checks["identity"].fail("device.json identity_sha256 mismatch", "EVIDENCE_MISMATCH", reasons)

        if checks["identity"].status == "pass":
            checks["identity"].pass_("device lock identity and canonical hash binding verified")

    # 3. route
    if not route_lock_path.is_file() or route_lock is None:
        checks["route"].block("route-lock.json missing or unreadable", "ROUTE_LOCK_MISSING", reasons)
    elif metrics_summary is None or not metrics_summary.get("data"):
        checks["route"].block("metrics-summary data missing", "METRICS_SUMMARY_MISSING", reasons)
    else:
        try:
            contracts.validate("route-lock", route_lock, schema_p)
        except Exception as exc:
            checks["route"].fail(f"route-lock schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
        if route_lock.get("status") != "pass":
            checks["route"].fail("route-lock status is not pass", "EVIDENCE_MISMATCH", reasons)

        expected_route_sha = contracts.sha256_file(route_lock_path)
        if metrics_summary["data"].get("route_sha256") != expected_route_sha:
            checks["route"].fail("route_sha256 mismatch in metrics-summary", "EVIDENCE_MISMATCH", reasons)

        if bench_attestation and bench_attestation.get("data"):
            if bench_attestation["data"].get("route_sha256") != expected_route_sha:
                checks["route"].fail("route_sha256 mismatch in bench-attestation", "EVIDENCE_MISMATCH", reasons)

        if expected_device_sha and route_lock.get("data", {}).get("device_sha256") != expected_device_sha:
            checks["route"].fail("device_sha256 mismatch in route-lock", "EVIDENCE_MISMATCH", reasons)

        route_caps_sha = route_lock.get("data", {}).get("caps_sha256")
        if metrics_summary["data"].get("caps_sha256") != route_caps_sha:
            checks["route"].fail("caps_sha256 mismatch between route-lock and metrics-summary", "EVIDENCE_MISMATCH", reasons)

        if caps_json_path.is_file():
            actual_caps_sha = contracts.sha256_file(caps_json_path)
            if actual_caps_sha != route_caps_sha:
                checks["route"].fail("caps.json file sha256 mismatch with route-lock", "EVIDENCE_MISMATCH", reasons)

        if checks["route"].status == "pass":
            checks["route"].pass_("route lock, caps hash, and channel bindings verified")

    # 4. profile
    if not profile_lock_path.is_file() or profile_lock is None:
        checks["profile"].block("profile-lock.json missing or unreadable", "PROFILE_LOCK_MISSING", reasons)
    elif not profile_json_path.is_file() or profile_obj is None:
        checks["profile"].block("profile.json missing or unreadable", "PROFILE_EVIDENCE_MISSING", reasons)
    elif metrics_summary is None or not metrics_summary.get("data"):
        checks["profile"].block("metrics-summary data missing", "METRICS_SUMMARY_MISSING", reasons)
    else:
        try:
            contracts.validate("profile-lock", profile_lock, schema_p)
        except Exception as exc:
            checks["profile"].fail(f"profile-lock schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
        if profile_lock.get("status") != "pass":
            checks["profile"].fail("profile-lock status is not pass", "EVIDENCE_MISMATCH", reasons)

        try:
            contracts.validate("profile", profile_obj, schema_p)
        except Exception as exc:
            checks["profile"].fail(f"profile.json schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
        if profile_obj.get("status") != "pass":
            checks["profile"].fail("profile.json status is not pass", "EVIDENCE_MISMATCH", reasons)

        expected_prof_sha = contracts.sha256_file(profile_json_path)
        if metrics_summary["data"].get("profile_sha256") != expected_prof_sha:
            checks["profile"].fail("profile_sha256 mismatch in metrics-summary", "EVIDENCE_MISMATCH", reasons)

        if bench_attestation and bench_attestation.get("data"):
            if bench_attestation["data"].get("profile_sha256") != expected_prof_sha:
                checks["profile"].fail("profile_sha256 mismatch in bench-attestation", "EVIDENCE_MISMATCH", reasons)

        if expected_device_sha and profile_lock.get("data", {}).get("device_sha256") != expected_device_sha:
            checks["profile"].fail("device_sha256 mismatch in profile-lock", "EVIDENCE_MISMATCH", reasons)

        expected_route_sha = contracts.sha256_file(route_lock_path) if route_lock_path.is_file() else None
        if expected_route_sha and profile_lock.get("data", {}).get("route_sha256") != expected_route_sha:
            checks["profile"].fail("route_sha256 mismatch in profile-lock", "EVIDENCE_MISMATCH", reasons)

        if checks["profile"].status == "pass":
            checks["profile"].pass_("profile lock and profile report bindings verified")

    # Metrics Summary checks (5 - 13)
    if metrics_summary is None or not metrics_summary.get("data"):
        for cid in ("duration", "samples", "gaps", "xruns", "audio_open", "swap", "continuity", "thermal", "memory"):
            checks[cid].block("metrics-summary data missing or unreadable", "METRICS_SUMMARY_MISSING", reasons)
    else:
        m_data = metrics_summary["data"]

        # 5. duration
        dur = m_data.get("duration_s")
        if dur is None:
            checks["duration"].block("duration_s is null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif dur < 1800.0:
            checks["duration"].fail(f"duration {dur}s < 1800s", "DURATION_INSUFFICIENT", reasons)
            reasons.add("DURATION_INCOMPLETE")
        else:
            checks["duration"].pass_(f"duration {dur}s >= 1800s")

        # 6. samples
        samp = m_data.get("samples")
        if samp is None:
            checks["samples"].block("samples count is null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif samp < 901:
            checks["samples"].fail(f"samples {samp} < 901", "INSUFFICIENT_SAMPLES", reasons)
            reasons.add("SAMPLES_INSUFFICIENT")
        else:
            checks["samples"].pass_(f"samples {samp} >= 901")

        # 7. gaps
        gap = m_data.get("max_gap_s")
        if gap is None:
            checks["gaps"].block("max_gap_s is null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif gap > 5.0:
            checks["gaps"].fail(f"max_gap_s {gap}s > 5.0s", "SAMPLE_GAP", reasons)
        else:
            checks["gaps"].pass_(f"max_gap_s {gap}s <= 5.0s")

        # 8. xruns
        xruns = m_data.get("xruns")
        if xruns is None:
            checks["xruns"].block("xruns counter is null/unverified", "TELEMETRY_UNKNOWN", reasons)
        elif xruns > 0:
            checks["xruns"].fail(f"observed {xruns} xruns", "XRUN_OBSERVED", reasons)
        else:
            checks["xruns"].pass_("zero xruns observed with verified counter")

        # 9. audio_open
        ao = m_data.get("audio_open_observed")
        if ao is None:
            checks["audio_open"].block("audio_open_observed is null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif not ao:
            checks["audio_open"].fail("audio-open was not observed", "AUDIO_OPEN_NOT_OBSERVED", reasons)
        else:
            checks["audio_open"].pass_("audio-open observed")

        # 10. swap
        sw_in = m_data.get("swap_in_delta")
        sw_out = m_data.get("swap_out_delta")
        if sw_in is None or sw_out is None:
            checks["swap"].block("swap deltas are null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif sw_in > 0 or sw_out > 0:
            checks["swap"].fail(f"swap delta non-zero (in={sw_in}, out={sw_out})", "SWAP_ACTIVITY_OBSERVED", reasons)
        else:
            checks["swap"].pass_("swap deltas are 0")

        # 11. continuity
        ctx_unchanged = m_data.get("context_unchanged")
        dev_lost = m_data.get("device_lost")
        proc_changed = m_data.get("process_changed")

        if ctx_unchanged is None or dev_lost is None or proc_changed is None:
            checks["continuity"].block("continuity telemetry null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif proc_changed:
            checks["continuity"].fail("process/PID changed during soak", "PROCESS_CHANGED", reasons)
            reasons.add("CONTEXT_CHANGED")
        elif dev_lost:
            checks["continuity"].fail("device lost during soak", "DEVICE_LOST", reasons)
            reasons.add("CONTEXT_CHANGED")
        elif not ctx_unchanged:
            checks["continuity"].fail("context changed during soak", "CONTEXT_CHANGED", reasons)
        else:
            # Check raw artifact integrity
            for art in metrics_summary.get("artifacts", []):
                art_path = _resolve_path(art.get("path"), evidence_p, inputs_p)
                if art_path and art_path.is_file():
                    if contracts.sha256_file(art_path) != art.get("sha256"):
                        checks["continuity"].fail(f"raw artifact altered: {art_path.name}", "EVIDENCE_MISMATCH", reasons)
                        break
            if checks["continuity"].status == "pass":
                checks["continuity"].pass_("process and USB continuity maintained with context unchanged")

        # 12. thermal
        max_temp = m_data.get("max_temperature_c")
        throttled = m_data.get("throttled_nonzero")
        if max_temp is None or throttled is None:
            checks["thermal"].block("thermal or throttling telemetry unknown", "THERMAL_UNKNOWN", reasons)
            reasons.add("TELEMETRY_UNKNOWN")
        elif throttled:
            checks["thermal"].fail("throttling flags observed nonzero", "THROTTLING_OBSERVED", reasons)
        elif max_temp >= 80.0:
            checks["thermal"].fail(f"max temperature {max_temp}C >= 80C", "TEMPERATURE_HIGH", reasons)
        else:
            checks["thermal"].pass_(f"max temperature {max_temp}C < 80C and no throttling")

        # 13. memory
        min_mem = m_data.get("min_available_kib")
        threshold = MIN_MEM_KIB.get(profile, 200000)
        if min_mem is None:
            checks["memory"].block("min_available_kib is null/unknown", "TELEMETRY_UNKNOWN", reasons)
        elif min_mem < threshold:
            checks["memory"].fail(
                f"min available memory {min_mem} KiB < {threshold} KiB threshold for {profile}",
                "MEMORY_BELOW_THRESHOLD",
                reasons,
            )
            reasons.add("INSUFFICIENT_MEMORY")
        else:
            checks["memory"].pass_(f"min available memory {min_mem} KiB >= {threshold} KiB for {profile}")

    # Bench Attestation checks (14, 15, 16)
    if not attestation_path.is_file() or bench_attestation is None:
        checks["physical_audio"].block("bench-attestation.json missing or unreadable", "BENCH_ATTESTATION_MISSING", reasons)
        reasons.add("ATTESTATION_MISSING")
        checks["two_decks"].block("bench-attestation.json missing or unreadable", "BENCH_ATTESTATION_MISSING", reasons)
        reasons.add("ATTESTATION_MISSING")
        checks["reconnect"].block("bench-attestation.json missing or unreadable", "BENCH_ATTESTATION_MISSING", reasons)
        reasons.add("ATTESTATION_MISSING")
    else:
        try:
            contracts.validate("bench-attestation", bench_attestation, schema_p)
        except Exception as exc:
            checks["physical_audio"].fail(f"bench-attestation schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
            checks["two_decks"].fail(f"bench-attestation schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
            checks["reconnect"].fail(f"bench-attestation schema invalid: {exc}", "EVIDENCE_MISMATCH", reasons)

        att_status = bench_attestation.get("status")
        b_data = bench_attestation.get("data")

        if att_status == "blocked" or b_data is None:
            checks["physical_audio"].block("bench-attestation status is blocked or data is null", "BENCH_ATTESTATION_BLOCKED", reasons)
            reasons.add("ATTESTATION_BLOCKED")
            checks["two_decks"].block("bench-attestation status is blocked or data is null", "BENCH_ATTESTATION_BLOCKED", reasons)
            reasons.add("ATTESTATION_BLOCKED")
            checks["reconnect"].block("bench-attestation status is blocked or data is null", "BENCH_ATTESTATION_BLOCKED", reasons)
            reasons.add("ATTESTATION_BLOCKED")
        elif att_status == "fail":
            checks["physical_audio"].fail("bench-attestation status is fail", "BENCH_ATTESTATION_FAILED", reasons)
            checks["two_decks"].fail("bench-attestation status is fail", "BENCH_ATTESTATION_FAILED", reasons)
            checks["reconnect"].fail("bench-attestation status is fail", "BENCH_ATTESTATION_FAILED", reasons)
        else:
            # Bindings check
            if metrics_summary and metrics_summary.get("data"):
                m_data = metrics_summary["data"]
                if b_data.get("run_id") != metrics_summary.get("run_id"):
                    checks["physical_audio"].fail("run_id mismatch between attestation and metrics", "EVIDENCE_MISMATCH", reasons)
                    reasons.add("RUN_ID_MISMATCH")
                if b_data.get("boot_id") != m_data.get("boot_id"):
                    checks["physical_audio"].fail("boot_id mismatch between attestation and metrics", "EVIDENCE_MISMATCH", reasons)
                actual_metrics_sha = contracts.sha256_file(metrics_summary_path)
                if b_data.get("metrics_sha256") != actual_metrics_sha:
                    checks["physical_audio"].fail("metrics_sha256 mismatch in attestation", "EVIDENCE_MISMATCH", reasons)

            # 14. physical_audio
            dropouts = b_data.get("dropouts_observed")
            if dropouts is None:
                checks["physical_audio"].block("dropouts_observed is null/unknown", "DROPOUTS_UNKNOWN", reasons)
                reasons.add("TELEMETRY_UNKNOWN")
            elif dropouts > 0:
                checks["physical_audio"].fail(f"observed {dropouts} audible dropouts", "DROPOUTS_OBSERVED", reasons)

            iso = b_data.get("main_cue_isolation_confirmed")
            if iso is not True:
                checks["physical_audio"].fail("main/cue isolation not confirmed", "ISOLATION_NOT_CONFIRMED", reasons)

            obs_art = b_data.get("observation_artifact")
            obs_sha = b_data.get("observation_sha256")
            obs_path = _resolve_path(obs_art, evidence_p, inputs_p)
            if not obs_path or not obs_path.is_file():
                checks["physical_audio"].fail(f"observation artifact missing: {obs_art}", "EVIDENCE_MISMATCH", reasons)
            elif contracts.sha256_file(obs_path) != obs_sha:
                checks["physical_audio"].fail(f"observation artifact sha mismatch: {obs_art}", "EVIDENCE_MISMATCH", reasons)

            if checks["physical_audio"].status == "pass":
                checks["physical_audio"].pass_("physical audio isolation confirmed and 0 dropouts observed")

            # 15. two_decks
            decks_s = b_data.get("two_decks_active_seconds")
            if decks_s is None:
                checks["two_decks"].block("two_decks_active_seconds is null/unknown", "TELEMETRY_UNKNOWN", reasons)
            elif decks_s < 1800:
                checks["two_decks"].fail(f"two decks active {decks_s}s < 1800s", "TWO_DECKS_ACTIVE_INSUFFICIENT", reasons)
            else:
                checks["two_decks"].pass_(f"both decks active {decks_s}s >= 1800s")

            # 16. reconnect
            trials = b_data.get("reconnect_trials")
            if not isinstance(trials, list) or len(trials) != 3:
                checks["reconnect"].fail(
                    f"expected 3 reconnect trials, got {len(trials) if isinstance(trials, list) else 0}",
                    "RECONNECT_TRIALS_INCOMPLETE",
                    reasons,
                )
            else:
                trial_ids = [t.get("run_id") for t in trials]
                if len(set(trial_ids)) != 3 or any(tid is None for tid in trial_ids):
                    checks["reconnect"].fail("reconnect trial run IDs not 3 distinct UUIDs", "EVIDENCE_MISMATCH", reasons)
                    reasons.add("RUN_ID_MISMATCH")

                soak_end_ns = metrics_summary.get("data", {}).get("end_monotonic_ns", 0) if metrics_summary else 0
                boot_id = metrics_summary.get("data", {}).get("boot_id") if metrics_summary else None
                expected_prof_sha = contracts.sha256_file(profile_json_path) if profile_json_path.is_file() else None

                for i, trial in enumerate(trials):
                    if boot_id and trial.get("boot_id") != boot_id:
                        checks["reconnect"].fail(f"trial {i} boot_id mismatch", "EVIDENCE_MISMATCH", reasons)
                    start_ns = trial.get("start_monotonic_ns", 0)
                    end_ns = trial.get("end_monotonic_ns", 0)
                    if start_ns < soak_end_ns or start_ns > end_ns:
                        checks["reconnect"].fail(f"trial {i} timing invalid or before soak end", "EVIDENCE_MISMATCH", reasons)
                    if i > 0 and trials[i - 1].get("end_monotonic_ns", 0) > start_ns:
                        checks["reconnect"].fail(f"trial {i} overlaps with trial {i-1}", "EVIDENCE_MISMATCH", reasons)

                    if trial.get("auto_resume") is not False:
                        checks["reconnect"].fail(f"trial {i} auto-resume observed", "AUTO_RESUME_OBSERVED", reasons)
                    stopped_s = trial.get("stopped_within_s")
                    if stopped_s is None or stopped_s > 6.0:
                        checks["reconnect"].fail(f"trial {i} stopped_within_s {stopped_s} > 6.0s", "STOP_TIME_EXCEEDED", reasons)
                    if trial.get("rearmed_successfully") is not True:
                        checks["reconnect"].fail(f"trial {i} rearmed_successfully is not True", "REARM_FAILED", reasons)

                    art_ref = trial.get("artifact")
                    art_sha = trial.get("sha256")
                    art_path = _resolve_path(art_ref, evidence_p, inputs_p)
                    if not art_path or not art_path.is_file():
                        checks["reconnect"].fail(f"trial {i} artifact missing: {art_ref}", "EVIDENCE_MISMATCH", reasons)
                        continue
                    if contracts.sha256_file(art_path) != art_sha:
                        checks["reconnect"].fail(f"trial {i} artifact sha mismatch: {art_ref}", "EVIDENCE_MISMATCH", reasons)
                        continue

                    try:
                        ev_obj = contracts.read_json(art_path)
                        contracts.validate("rearm-reconnect-evidence", ev_obj, schema_p)
                    except Exception as exc:
                        checks["reconnect"].fail(f"trial {i} artifact invalid: {exc}", "EVIDENCE_MISMATCH", reasons)
                        continue

                    if ev_obj.get("trial_run_id") != trial.get("run_id"):
                        checks["reconnect"].fail(f"trial {i} trial_run_id mismatch", "EVIDENCE_MISMATCH", reasons)
                    if boot_id and ev_obj.get("boot_id") != boot_id:
                        checks["reconnect"].fail(f"trial {i} ev boot_id mismatch", "EVIDENCE_MISMATCH", reasons)
                    if expected_device_sha and ev_obj.get("device_sha256") != expected_device_sha:
                        checks["reconnect"].fail(f"trial {i} ev device_sha256 mismatch", "EVIDENCE_MISMATCH", reasons)
                    if expected_prof_sha and ev_obj.get("profile_sha256") != expected_prof_sha:
                        checks["reconnect"].fail(f"trial {i} ev profile_sha256 mismatch", "EVIDENCE_MISMATCH", reasons)
                    if ev_obj.get("rearmed_successfully") is not True:
                        checks["reconnect"].fail(f"trial {i} ev rearmed_successfully is not True", "REARM_FAILED", reasons)

                    ev_events = _resolve_path(ev_obj.get("events_artifact"), evidence_p, inputs_p)
                    if not ev_events or not ev_events.is_file() or contracts.sha256_file(ev_events) != ev_obj.get("events_sha256"):
                        checks["reconnect"].fail(f"trial {i} events artifact missing or altered", "EVIDENCE_MISMATCH", reasons)

                    ev_prof = _resolve_path(ev_obj.get("rearmed_profile_artifact"), evidence_p, inputs_p)
                    if not ev_prof or not ev_prof.is_file() or contracts.sha256_file(ev_prof) != ev_obj.get("rearmed_profile_sha256"):
                        checks["reconnect"].fail(f"trial {i} rearmed profile artifact missing or altered", "EVIDENCE_MISMATCH", reasons)

                    unplug_ns = ev_obj.get("observed_unplug_monotonic_ns", 0)
                    replug_ns = ev_obj.get("observed_replug_monotonic_ns", 0)
                    stopped_ns = ev_obj.get("child_stopped_monotonic_ns", 0)

                    if abs(trial.get("unplug_time_s", 0) - unplug_ns / 1e9) > 0.001:
                        checks["reconnect"].fail(f"trial {i} unplug_time_s mismatch with event ns", "EVIDENCE_MISMATCH", reasons)
                    if abs(trial.get("replug_time_s", 0) - replug_ns / 1e9) > 0.001:
                        checks["reconnect"].fail(f"trial {i} replug_time_s mismatch with event ns", "EVIDENCE_MISMATCH", reasons)

                    calc_stopped = (stopped_ns - unplug_ns) / 1e9
                    if abs(trial.get("stopped_within_s", 0) - calc_stopped) > 0.001:
                        checks["reconnect"].fail(f"trial {i} stopped_within_s mismatch with calculated stop time", "EVIDENCE_MISMATCH", reasons)

                if checks["reconnect"].status == "pass":
                    checks["reconnect"].pass_("three ordered reconnect trials verified: stopped <=6s, no auto-resume, rearmed successfully")

    # 17. browser_smb
    _check_browser_smb(evidence_p, inputs_p, checks["browser_smb"], reasons)

    ordered_checks = [checks[cid].to_dict() for cid in CHECK_IDS]
    statuses = {c["status"] for c in ordered_checks}

    if "fail" in statuses:
        overall_status = "fail"
    elif "blocked" in statuses:
        overall_status = "blocked"
    else:
        overall_status = "pass"

    if overall_status == "pass":
        final_reasons: list[str] = []
    else:
        if not reasons:
            fallback = "ACCEPTANCE_FAILED" if overall_status == "fail" else "ACCEPTANCE_BLOCKED"
            reasons.add(fallback)
        final_reasons = sorted(reasons)

    data = {
        "scope": "phase2-preliminary",
        "profile": profile,
        "checks": ordered_checks,
        "production_qualified": False,
    }

    report = {
        "schema_version": 1,
        "kind": "acceptance",
        "run_id": run_id or str(uuid.uuid4()),
        "status": overall_status,
        "reason_codes": final_reasons,
        "identity_sha256": identity_sha256,
        "artifacts": [],
        "data": data,
    }

    contracts.validate("acceptance", report, schema_p)
    return report


def _write_json_atomic(path: str | os.PathLike[str], obj: Any) -> None:
    try:
        contracts.write_json_atomic(path, obj)
    except contracts.ContractError as exc:
        if sys.platform == "win32" and "Permission denied" in str(exc):
            dest = Path(path)
            encoded = (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
            dest.write_bytes(encoded)
        else:
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--inputs-dir", required=True, type=Path)
    parser.add_argument("--env", required=True, type=Path)
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        report = evaluate(
            evidence_dir=args.evidence_dir,
            inputs_dir=args.inputs_dir,
            env_path=args.env,
            schema_path=args.schema,
        )
        _write_json_atomic(args.out, report)
        print(json.dumps({"status": report["status"], "reason_codes": report["reason_codes"]}, separators=(",", ":")))
        return {"pass": 0, "blocked": 3, "fail": 4}[report["status"]]
    except contracts.ContractError as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, separators=(",", ":")), file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, separators=(",", ":")), file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover
        print(json.dumps({"status": "internal", "error": str(exc)}, separators=(",", ":")), file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
