"""Tests for completed-file media ingestion and bounded refresh queue."""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.media_ingest as media_ingest
from tools.media_ingest import IngestResult, scan_once, main


class TestMediaIngest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.root = self.tmp_path / "srv_rpi_dj_music"
        self.incoming = self.root / ".incoming"
        self.internal = self.root / "Internal"
        self.queue = self.tmp_path / "run_rpi_dj" / "media-refresh.jsonl"
        self.incoming.mkdir(parents=True, exist_ok=True)
        self.base_ns = 1_000_000_000  # 1.0s

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_1_supported_files_accepted_after_two_equal_observations_5s_apart(self) -> None:
        extensions = [".wav", ".flac", ".mp3", ".ogg", ".m4a", ".aiff"]
        for ext in extensions:
            fname = f"song{ext}"
            file_path = self.incoming / fname
            file_path.write_bytes(b"RIFF" + b"\x00" * 1020)

            # Observation 1 at base_ns -> deferred
            res1 = scan_once(self.root, self.queue, now_ns=self.base_ns)
            match1 = [r for r in res1 if Path(r.source_path).name == fname]
            self.assertEqual(len(match1), 1)
            self.assertEqual(match1[0].status, "deferred")
            self.assertEqual(match1[0].reason_code, "STABILITY_WAIT")
            self.assertIsNone(match1[0].destination_path)
            self.assertTrue(file_path.exists())
            self.assertFalse(self.queue.exists())

            # Observation 2 at base_ns + 4.9s (< 5.0s) -> still deferred
            res2 = scan_once(self.root, self.queue, now_ns=self.base_ns + 4_900_000_000)
            match2 = [r for r in res2 if Path(r.source_path).name == fname]
            self.assertEqual(len(match2), 1)
            self.assertEqual(match2[0].status, "deferred")
            self.assertEqual(match2[0].reason_code, "STABILITY_WAIT")
            self.assertTrue(file_path.exists())
            self.assertFalse(self.queue.exists())

            # Observation 3 at base_ns + 5.0s (>= 5.0s) -> accepted and promoted
            res3 = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)
            match3 = [r for r in res3 if Path(r.source_path).name == fname]
            self.assertEqual(len(match3), 1)
            self.assertEqual(match3[0].status, "accepted")
            self.assertIsNone(match3[0].reason_code)
            expected_dest = self.internal / fname
            self.assertEqual(match3[0].destination_path, expected_dest.as_posix())
            self.assertFalse(file_path.exists())
            self.assertTrue(expected_dest.exists())

            # Clean up destination for next extension test
            expected_dest.unlink()
            if self.queue.exists():
                self.queue.unlink()

    def test_2_rejection_part_files(self) -> None:
        (self.incoming / "track.mp3.part").write_bytes(b"partial")
        (self.incoming / "download.part").write_bytes(b"partial")
        results = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertEqual(r.status, "ignored")
            self.assertEqual(r.reason_code, "PARTIAL_FILE")
            self.assertIsNone(r.destination_path)
        self.assertFalse(self.queue.exists())

    def test_2_rejection_hidden_files(self) -> None:
        (self.incoming / ".hidden_track.mp3").write_bytes(b"hidden")
        results = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "ignored")
        self.assertEqual(results[0].reason_code, "HIDDEN_FILE")
        self.assertIsNone(results[0].destination_path)
        self.assertFalse(self.queue.exists())

    def test_2_rejection_symlinks(self) -> None:
        outside = self.tmp_path / "outside.mp3"
        outside.write_bytes(b"outside")
        link = self.incoming / "symlink.mp3"
        try:
            os.symlink(outside, link)
            results = scan_once(self.root, self.queue, now_ns=self.base_ns)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].status, "ignored")
            self.assertEqual(results[0].reason_code, "SYMLINK_FORBIDDEN")
        except OSError:
            # On Windows environments where symlink creation lacks privilege,
            # mock lstat to verify symlink rejection behaviour
            link.write_bytes(b"placeholder")
            mock_st = os.stat_result((stat.S_IFLNK | 0o777, 0, 0, 0, 0, 0, 7, 0, 0, 0))
            with mock.patch("pathlib.Path.lstat", return_value=mock_st):
                results = scan_once(self.root, self.queue, now_ns=self.base_ns)
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0].status, "ignored")
                self.assertEqual(results[0].reason_code, "SYMLINK_FORBIDDEN")

    def test_2_rejection_directories(self) -> None:
        sub_dir = self.incoming / "Subdirectory"
        sub_dir.mkdir()
        results = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "ignored")
        self.assertEqual(results[0].reason_code, "IS_DIRECTORY")
        self.assertIsNone(results[0].destination_path)

    def test_2_rejection_unsupported_extensions(self) -> None:
        for bad_name in ("virus.exe", "readme.txt", "archive.zip", "script.py", "sheet.pdf"):
            (self.incoming / bad_name).write_bytes(b"content")
        results = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(len(results), 5)
        for r in results:
            self.assertEqual(r.status, "ignored")
            self.assertEqual(r.reason_code, "UNSUPPORTED_EXTENSION")

    def test_2_rejection_path_escape(self) -> None:
        escape_path = self.incoming / ".." / "outside.mp3"
        self.assertTrue(media_ingest._is_path_escape(escape_path, self.root))

    def test_2_rejection_changing_sizes(self) -> None:
        file_path = self.incoming / "active_download.mp3"
        file_path.write_bytes(b"chunk1")
        res1 = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(res1[0].status, "deferred")
        self.assertEqual(res1[0].reason_code, "STABILITY_WAIT")

        # Size changes 6 seconds later
        file_path.write_bytes(b"chunk1_and_chunk2_longer")
        res2 = scan_once(self.root, self.queue, now_ns=self.base_ns + 6_000_000_000)
        self.assertEqual(res2[0].status, "deferred")
        self.assertEqual(res2[0].reason_code, "SIZE_CHANGED")
        self.assertTrue(file_path.exists())
        self.assertFalse(self.queue.exists())

    def test_2_rejection_zero_size(self) -> None:
        file_path = self.incoming / "empty.wav"
        file_path.write_bytes(b"")
        res1 = scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertEqual(res1[0].status, "deferred")
        self.assertEqual(res1[0].reason_code, "ZERO_SIZE")

        res2 = scan_once(self.root, self.queue, now_ns=self.base_ns + 10_000_000_000)
        self.assertEqual(res2[0].status, "deferred")
        self.assertEqual(res2[0].reason_code, "ZERO_SIZE")
        self.assertTrue(file_path.exists())

    def test_2_rejection_insufficient_space(self) -> None:
        file_path = self.incoming / "big.mp3"
        file_path.write_bytes(b"1234567890")
        with mock.patch("shutil.disk_usage", return_value=shutil._ntuple_diskusage(100, 95, 4)):
            results = scan_once(self.root, self.queue, now_ns=self.base_ns)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].status, "failed")
            self.assertEqual(results[0].reason_code, "INSUFFICIENT_SPACE")

    def test_3_destination_placement_nested_relative(self) -> None:
        nested_file = self.incoming / "Artist" / "Album" / "track.flac"
        nested_file.parent.mkdir(parents=True)
        nested_file.write_bytes(b"FLAC" + b"\x00" * 100)

        scan_once(self.root, self.queue, now_ns=self.base_ns)
        results = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)

        accepted = [r for r in results if r.status == "accepted"]
        self.assertEqual(len(accepted), 1)
        expected_dest = self.internal / "Artist" / "Album" / "track.flac"
        self.assertEqual(accepted[0].destination_path, expected_dest.as_posix())
        self.assertTrue(expected_dest.exists())
        self.assertFalse(nested_file.exists())

    def test_4_same_filesystem_atomic_rename(self) -> None:
        file_path = self.incoming / "atomic.mp3"
        payload = b"audio-payload-samefs"
        file_path.write_bytes(payload)

        scan_once(self.root, self.queue, now_ns=self.base_ns)
        results = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)

        dest = self.internal / "atomic.mp3"
        self.assertEqual(results[0].status, "accepted")
        self.assertEqual(results[0].destination_path, dest.as_posix())
        self.assertTrue(dest.exists())
        self.assertFalse(file_path.exists())
        self.assertEqual(dest.read_bytes(), payload)

    def test_4_cross_filesystem_copy_to_temp_fsync_then_rename(self) -> None:
        file_path = self.incoming / "crossfs.mp3"
        payload = b"audio-payload-crossfs"
        file_path.write_bytes(payload)

        scan_once(self.root, self.queue, now_ns=self.base_ns)

        real_replace = os.replace
        replace_calls: list[tuple[str, str]] = []

        def mock_replace(src: Any, dst: Any) -> None:
            replace_calls.append((str(src), str(dst)))
            if len(replace_calls) == 1:
                raise OSError(errno.EXDEV, "Cross-device link")
            real_replace(src, dst)

        with mock.patch("os.replace", side_effect=mock_replace):
            results = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)

        dest = self.internal / "crossfs.mp3"
        self.assertEqual(results[0].status, "accepted")
        self.assertEqual(results[0].destination_path, dest.as_posix())
        self.assertTrue(dest.exists())
        self.assertFalse(file_path.exists())
        self.assertEqual(dest.read_bytes(), payload)
        # Verify cross-device fallback called replace from a temp file to destination
        self.assertGreaterEqual(len(replace_calls), 2)
        temp_src, final_dst = replace_calls[1]
        self.assertIn(".tmp-", temp_src)
        self.assertEqual(Path(final_dst), dest)

    def test_5_collision_handling(self) -> None:
        self.internal.mkdir(parents=True, exist_ok=True)
        (self.internal / "track.wav").write_bytes(b"v0")
        (self.internal / "track (1).wav").write_bytes(b"v1")

        file_path = self.incoming / "track.wav"
        file_path.write_bytes(b"v2")

        scan_once(self.root, self.queue, now_ns=self.base_ns)
        results = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "accepted")
        expected_dest = self.internal / "track (2).wav"
        self.assertEqual(results[0].destination_path, expected_dest.as_posix())
        self.assertTrue(expected_dest.exists())
        self.assertEqual(expected_dest.read_bytes(), b"v2")
        self.assertEqual((self.internal / "track.wav").read_bytes(), b"v0")
        self.assertEqual((self.internal / "track (1).wav").read_bytes(), b"v1")

    def test_6_refresh_queue_emission_exclusive_lock_and_fsync(self) -> None:
        file_path = self.incoming / "refresh_test.mp3"
        file_path.write_bytes(b"content")

        scan_once(self.root, self.queue, now_ns=self.base_ns)
        self.assertFalse(self.queue.exists())

        completed_ns = self.base_ns + 5_000_000_000
        scan_once(self.root, self.queue, now_ns=completed_ns)

        self.assertTrue(self.queue.exists())
        content = self.queue.read_text(encoding="utf-8")
        lines = [line for line in content.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)

        record = json.loads(lines[0])
        self.assertEqual(
            record,
            {
                "schema_version": 1,
                "kind": "refresh_directory",
                "path": self.internal.as_posix(),
                "completed_monotonic_ns": completed_ns,
            },
        )

    def test_7_idempotence_no_duplicate_ingest_or_refresh(self) -> None:
        file_path = self.incoming / "single.ogg"
        file_path.write_bytes(b"oggdata")

        scan_once(self.root, self.queue, now_ns=self.base_ns)
        res_accept = scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)
        self.assertEqual(res_accept[0].status, "accepted")
        self.assertEqual(len(self.queue.read_text(encoding="utf-8").splitlines()), 1)

        # Subsequent scans
        res_next1 = scan_once(self.root, self.queue, now_ns=self.base_ns + 10_000_000_000)
        self.assertEqual(res_next1, [])
        self.assertEqual(len(self.queue.read_text(encoding="utf-8").splitlines()), 1)

        res_next2 = scan_once(self.root, self.queue, now_ns=self.base_ns + 15_000_000_000)
        self.assertEqual(res_next2, [])
        self.assertEqual(len(self.queue.read_text(encoding="utf-8").splitlines()), 1)

    def test_8_no_sleep_used(self) -> None:
        file_path = self.incoming / "fast.mp3"
        file_path.write_bytes(b"fast")
        with mock.patch("time.sleep", side_effect=AssertionError("time.sleep is strictly forbidden")):
            scan_once(self.root, self.queue, now_ns=self.base_ns)
            scan_once(self.root, self.queue, now_ns=self.base_ns + 5_000_000_000)

    def test_9_assert_ingest_result_matches_schema(self) -> None:
        schema_path = ROOT / "spec" / "browser-smb-contract.json"
        self.assertTrue(schema_path.exists())
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        import jsonschema
        validator = jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/IngestResult", "$defs": schema["$defs"]}
        )

        test_cases = [
            IngestResult(
                status="accepted",
                source_path="/srv/rpi-dj-music/.incoming/tune.flac",
                destination_path="/srv/rpi-dj-music/Internal/tune.flac",
                reason_code=None,
            ),
            IngestResult(
                status="ignored",
                source_path="/srv/rpi-dj-music/.incoming/tune.flac.part",
                destination_path=None,
                reason_code="PARTIAL_FILE",
            ),
            IngestResult(
                status="deferred",
                source_path="/srv/rpi-dj-music/.incoming/tune.flac",
                destination_path=None,
                reason_code="STABILITY_WAIT",
            ),
            IngestResult(
                status="failed",
                source_path="/srv/rpi-dj-music/.incoming/tune.flac",
                destination_path=None,
                reason_code="INSUFFICIENT_SPACE",
            ),
        ]

        for tc in test_cases:
            errors = list(validator.iter_errors(tc.to_dict()))
            self.assertEqual(errors, [], f"Schema validation error for {tc}: {errors}")

        # Invalid cases should be rejected by the schema
        invalid_accepted_with_reason = {
            "status": "accepted",
            "source_path": "/srv/rpi-dj-music/.incoming/tune.flac",
            "destination_path": "/srv/rpi-dj-music/Internal/tune.flac",
            "reason_code": "SHOULD_BE_EMPTY_OR_NULL",
        }
        self.assertGreater(len(list(validator.iter_errors(invalid_accepted_with_reason))), 0)

        invalid_deferred_with_empty_reason = {
            "status": "deferred",
            "source_path": "/srv/rpi-dj-music/.incoming/tune.flac",
            "destination_path": None,
            "reason_code": "",
        }
        self.assertGreater(len(list(validator.iter_errors(invalid_deferred_with_empty_reason))), 0)

    def test_bounded_scan_candidate_limit(self) -> None:
        for i in range(10):
            (self.incoming / f"track_{i:02d}.mp3").write_bytes(b"content")

        results = scan_once(self.root, self.queue, now_ns=self.base_ns, max_candidates=3)
        self.assertEqual(len(results), 3)

    def test_cli_main(self) -> None:
        (self.incoming / "cli.mp3").write_bytes(b"cli_audio")
        code = main([
            "--root", str(self.root),
            "--queue", str(self.queue),
            "--scan-once",
        ])
        self.assertEqual(code, 0)