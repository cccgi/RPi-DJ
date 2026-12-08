import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).parents[1] / "tools" / "install.py"
SPEC = importlib.util.spec_from_file_location("rpi_dj_install", MODULE_PATH)
installer = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = installer
SPEC.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        self.root = self.base / "stage"
        self.source.mkdir()
        self.root.mkdir()
        for entry in installer.PHASE1:
            path = self.source / entry.source
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"status":"pass"}' if entry.require_passing_lock else entry.source, encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_dry_run_leaves_tree_byte_for_byte_unchanged(self):
        sentinel = self.root / "unmanaged" / "keep.txt"
        sentinel.parent.mkdir(parents=True)
        sentinel.write_bytes(b"unchanged")
        before = sentinel.read_bytes()
        result, code = installer.run(1, self.root, self.source)
        self.assertEqual(code, 0)
        self.assertTrue(result["changes"])
        self.assertEqual(sentinel.read_bytes(), before)
        self.assertFalse((self.root / "etc").exists())

    def test_first_install_is_exact_allowlist_and_second_is_idempotent(self):
        result, code = installer.run(1, self.root, self.source, True)
        self.assertEqual(code, 0)
        self.assertEqual(len(result["changes"]), len(installer.PHASE1))
        self.assertFalse((self.root / "unmanaged").exists())
        for entry in installer.PHASE1:
            dest = self.root.joinpath(*Path(entry.destination).parts[1:])
            self.assertEqual(dest.read_text(encoding="utf-8"), (self.source / entry.source).read_text(encoding="utf-8"))
            if os.name != "nt":
                self.assertEqual(dest.stat().st_mode & 0o777, entry.mode)
        repeat, repeat_code = installer.run(1, self.root, self.source, True)
        self.assertEqual(repeat_code, 0)
        self.assertEqual(repeat["changes"], [])

    def test_mid_copy_failure_rolls_back_existing_managed_file(self):
        first = installer.PHASE1[0]
        destination = self.root.joinpath(*Path(first.destination).parts[1:])
        destination.parent.mkdir(parents=True)
        destination.write_text("old bytes", encoding="utf-8")
        original_copy = installer.atomic_copy
        calls = {"count": 0}

        def fail_second(source, target, mode):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated copy failure")
            return original_copy(source, target, mode)

        with mock.patch.object(installer, "atomic_copy", side_effect=fail_second):
            result, code = installer.run(1, self.root, self.source, True)
        self.assertEqual(code, installer.EXIT_INTERNAL)
        self.assertEqual(result["status"], "fail")
        self.assertEqual(destination.read_text(encoding="utf-8"), "old bytes")
        self.assertFalse((self.root / "etc" / "rpi-dj" / "appliance.env").exists())

    def test_phase2_missing_artifact_blocks_without_mutation(self):
        before = sorted(path.relative_to(self.root) for path in self.root.rglob("*"))
        result, code = installer.run(2, self.root, self.source, True)
        self.assertEqual(code, installer.EXIT_BLOCKED)
        self.assertEqual(result["reason_codes"], ["MISSING_ARTIFACT"])
        self.assertEqual(sorted(path.relative_to(self.root) for path in self.root.rglob("*")), before)

    def test_source_symlink_is_rejected(self):
        target = self.source / installer.PHASE1[0].source
        target.unlink()
        outside = self.base / "outside"
        outside.write_text("outside", encoding="utf-8")
        try:
            target.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"symlink unavailable: {error}")
        result, code = installer.run(1, self.root, self.source)
        self.assertEqual(code, installer.EXIT_BLOCKED)
        self.assertEqual(result["reason_codes"], ["SYMLINK_PATH"])

    def test_destination_symlink_is_rejected(self):
        entry = installer.PHASE1[0]
        dest = self.root.joinpath(*Path(entry.destination).parts[1:])
        dest.parent.mkdir(parents=True)
        outside = self.base / "outside"
        outside.write_text("outside", encoding="utf-8")
        try:
            dest.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"symlink unavailable: {error}")
        result, code = installer.run(1, self.root, self.source)
        self.assertEqual(code, installer.EXIT_BLOCKED)
        self.assertEqual(result["reason_codes"], ["SYMLINK_PATH"])
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside")

    def test_nonempty_profile_is_preserved(self):
        profile = self.root / "var/lib/rpi-dj/profiles/2gb/mixxx/database.sqlite"
        profile.parent.mkdir(parents=True)
        profile.write_bytes(b"user library")
        result, code = installer.run(1, self.root, self.source, True)
        self.assertEqual(code, 0)
        self.assertEqual(profile.read_bytes(), b"user library")

    def test_existing_account_with_wrong_home_blocks_without_mutation(self):
        passwd = self.root / "etc/passwd"
        passwd.parent.mkdir(parents=True)
        passwd.write_text("dj:x:998:998::/wrong:/bin/bash\n", encoding="utf-8")
        result, code = installer.run(1, self.root, self.source, True)
        self.assertEqual(code, installer.EXIT_BLOCKED)
        self.assertEqual(result["reason_codes"], ["ACCOUNT_CONFLICT"])
        self.assertFalse((self.root / "usr").exists())

    def test_nonroot_real_root_is_refused_without_writing(self):
        with mock.patch.object(installer.os, "geteuid", return_value=1000, create=True):
            result, code = installer.run(1, Path("/"), self.source, True)
        self.assertEqual(code, installer.EXIT_BLOCKED)
        self.assertEqual(result["reason_codes"], ["REAL_ROOT_REQUIRES_UID0"])

    def test_no_system_commands_are_available_or_called(self):
        self.assertFalse(hasattr(installer, "subprocess"))
        with mock.patch("os.system", side_effect=AssertionError("unexpected shell")):
            result, code = installer.run(1, self.root, self.source, True)
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "pass")

    def test_getty_dropin_is_installed_exactly(self):
        entry = next(item for item in installer.PHASE1 if item.destination.endswith("10-rpi-dj.conf"))
        source = self.source / entry.source
        payload = "[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin dj --noclear %I $TERM\n"
        source.write_text(payload, encoding="utf-8")
        _, code = installer.run(1, self.root, self.source, True)
        destination = self.root.joinpath(*Path(entry.destination).parts[1:])
        self.assertEqual(code, 0)
        self.assertEqual(destination.read_text(encoding="utf-8"), payload)


    def test_phase3_install_creates_music_dirs_and_installs_entries(self):
        for entry in installer.PHASE2_EXTRA + installer.PHASE3_EXTRA:
            path = self.source / entry.source
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"status":"pass"}' if entry.require_passing_lock else entry.source, encoding="utf-8")

        result, code = installer.run(3, self.root, self.source, True)
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["enabled_units"], ["rpi-dj-media-ingest.path", "smbd"])
        self.assertTrue(len(result["changed_paths"]) > len(installer.PHASE1))

        music_root = self.root / "srv" / "rpi-dj-music"
        self.assertTrue((music_root / "Internal").is_dir())
        self.assertTrue((music_root / "USB").is_dir())
        self.assertTrue((music_root / ".incoming").is_dir())

        repeat, repeat_code = installer.run(3, self.root, self.source, True)
        self.assertEqual(repeat_code, 0)
        self.assertEqual(repeat["changes"], [])


if __name__ == "__main__":
    unittest.main()
