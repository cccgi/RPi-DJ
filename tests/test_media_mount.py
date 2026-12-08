"""Tests for RPi-DJ removable-media mount policy."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from tools.media_mount import (
    DEFAULT_DJ_GID,
    DEFAULT_ROOT,
    MAX_LABEL_LEN,
    SUPPORTED_FILESYSTEMS,
    MediaMountError,
    MountPlan,
    UnmountPlan,
    get_dj_gid,
    plan_add,
    plan_remove,
    sanitize_label,
)


class TestMediaMount(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name) / "srv" / "rpi-dj-music"
        self.usb_root = self.root / "USB"
        self.usb_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _make_lsblk(
        self,
        name: str = "sda",
        part_name: str = "sda1",
        fstype: str = "vfat",
        uuid: str = "1234-5678",
        label: str = "USB_MUSIC",
        rm: bool = True,
        children: list[dict] | None = None,
    ) -> dict:
        if children is None:
            children = [
                {
                    "name": part_name,
                    "path": f"/dev/{part_name}",
                    "type": "part",
                    "fstype": fstype,
                    "uuid": uuid,
                    "label": label,
                    "rm": rm,
                }
            ]
        return {
            "blockdevices": [
                {
                    "name": name,
                    "path": f"/dev/{name}",
                    "type": "disk",
                    "rm": rm,
                    "children": children,
                }
            ]
        }

    def _make_findmnt(self, mounts: list[dict] | None = None) -> dict:
        if mounts is None:
            mounts = [
                {
                    "target": "/",
                    "source": "/dev/mmcblk0p2",
                    "fstype": "ext4",
                    "options": "rw,noatime",
                }
            ]
        return {"filesystems": mounts}

    def test_valid_filesystems_mount_plans(self) -> None:
        """Test valid mounts for each supported filesystem: exfat, vfat, ext4, ntfs3."""
        for fstype in ("exfat", "vfat", "ext4", "ntfs3"):
            with self.subTest(fstype=fstype):
                lsblk = self._make_lsblk(fstype=fstype, uuid=f"UUID-{fstype.upper()}", label=f"Drive_{fstype}")
                findmnt = self._make_findmnt()

                plan = plan_add(lsblk, findmnt, root=self.root)

                self.assertIsInstance(plan, MountPlan)
                self.assertEqual(plan.fstype, fstype)
                self.assertEqual(plan.dev_path, "/dev/sda1")
                self.assertTrue(str(plan.target_path).startswith(str(self.usb_root)))
                self.assertEqual(plan.target_path.name, f"Drive_{fstype}-UUID-{fstype.upper()}")
                self.assertEqual(plan.mountpoint, str(plan.target_path))

                # Verify argv array structure
                self.assertIsInstance(plan.argv, list)
                self.assertTrue(all(isinstance(x, str) for x in plan.argv))
                self.assertGreater(len(plan.argv), 1)  # Never a shell string

                # Verify mount options
                self.assertIn("-o", plan.argv)
                opt_idx = plan.argv.index("-o") + 1
                options_str = plan.argv[opt_idx]
                options_list = options_str.split(",")

                self.assertIn("noexec", options_list)
                self.assertIn("nodev", options_list)
                self.assertIn("nosuid", options_list)
                self.assertTrue(any(opt.startswith("gid=") for opt in options_list))

                # Verify Mapping and to_dict behavior
                plan_dict = plan.to_dict()
                self.assertEqual(plan_dict["fstype"], fstype)
                self.assertEqual(plan["fstype"], fstype)
                self.assertEqual(plan["dev_path"], "/dev/sda1")

    def test_label_sanitization_and_truncation(self) -> None:
        """Test character replacement, 48-char cap, and empty label fallback."""
        cases = [
            ("DJ MIXES 2026!", "DJ_MIXES_2026_"),
            ("Valid-Label.1_2", "Valid-Label.1_2"),
            ("A" * 60, "A" * 48),
            ("", "USB"),
            (None, "USB"),
            ("   ", "___"),
            ("weird/path\\escape*question?", "weird_path_escape_question_"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(sanitize_label(raw), expected)
                self.assertLessEqual(len(sanitize_label(raw)), MAX_LABEL_LEN)

    def test_missing_uuid_rejected(self) -> None:
        """Reject devices with missing or blank UUID."""
        findmnt = self._make_findmnt()
        for blank_uuid in ("", "   ", None):
            with self.subTest(blank_uuid=blank_uuid):
                lsblk = self._make_lsblk(uuid=blank_uuid)
                with self.assertRaises(MediaMountError) as ctx:
                    plan_add(lsblk, findmnt, root=self.root)
                self.assertEqual(ctx.exception.code, "MISSING_UUID")

    def test_duplicate_uuid_rejected(self) -> None:
        """Reject duplicate UUIDs within lsblk or matching an already-mounted device."""
        findmnt = self._make_findmnt()

        # Duplicate UUID across two devices in lsblk
        lsblk_dup = {
            "blockdevices": [
                {
                    "name": "sda",
                    "path": "/dev/sda",
                    "type": "disk",
                    "rm": True,
                    "children": [
                        {"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "vfat", "uuid": "DUP-1234", "label": "STICK1"}
                    ],
                },
                {
                    "name": "sdb",
                    "path": "/dev/sdb",
                    "type": "disk",
                    "rm": True,
                    "children": [
                        {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "fstype": "vfat", "uuid": "DUP-1234", "label": "STICK2"}
                    ],
                },
            ]
        }
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk_dup, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "DUPLICATE_UUID")

        # UUID already mounted in findmnt
        findmnt_mounted = self._make_findmnt(
            [
                {
                    "target": f"/srv/rpi-dj-music/USB/PRIOR-DUP-1234",
                    "source": "/dev/sdb1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )
        lsblk_single = self._make_lsblk(uuid="DUP-1234")
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk_single, findmnt_mounted, root=self.root)
        self.assertEqual(ctx.exception.code, "DUPLICATE_UUID")

    def test_multi_partition_ambiguity_rejected(self) -> None:
        """Reject removable device with more than one partition."""
        children = [
            {"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "vfat", "uuid": "UUID-1", "label": "P1"},
            {"name": "sda2", "path": "/dev/sda2", "type": "part", "fstype": "ext4", "uuid": "UUID-2", "label": "P2"},
        ]
        lsblk = self._make_lsblk(children=children)
        findmnt = self._make_findmnt()

        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "AMBIGUOUS_MULTI_PARTITION")

    def test_unpartitioned_disk_rejected(self) -> None:
        """Reject whole removable disk with no partition table."""
        lsblk = self._make_lsblk(children=[])
        findmnt = self._make_findmnt()

        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "NO_PARTITIONS")

    def test_unsupported_filesystems_rejected(self) -> None:
        """Reject unsupported filesystems such as btrfs, apfs, zfs, ntfs (non-ntfs3), swap."""
        findmnt = self._make_findmnt()
        unsupported = ["btrfs", "apfs", "zfs", "hfsplus", "iso9660", "swap", "ntfs"]
        for fstype in unsupported:
            with self.subTest(fstype=fstype):
                lsblk = self._make_lsblk(fstype=fstype, uuid="U-1234")
                with self.assertRaises(MediaMountError) as ctx:
                    plan_add(lsblk, findmnt, root=self.root)
                self.assertEqual(ctx.exception.code, "UNSUPPORTED_FILESYSTEM")

    def test_encrypted_media_rejected(self) -> None:
        """Reject LUKS or encrypted partitions."""
        findmnt = self._make_findmnt()
        lsblk = self._make_lsblk(fstype="crypto_LUKS", uuid="U-CRYPT")
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "ENCRYPTED_MEDIA")

        # By type
        lsblk_type = self._make_lsblk(fstype="vfat", uuid="U-CRYPT")
        lsblk_type["blockdevices"][0]["children"][0]["type"] = "crypt"
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk_type, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "ENCRYPTED_MEDIA")

    def test_path_escape_rejected(self) -> None:
        """Reject attempts to escape /srv/rpi-dj-music/USB."""
        findmnt = self._make_findmnt()
        # Traversal in UUID
        lsblk = self._make_lsblk(uuid="../../etc/shadow", label="PWN")
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "PATH_ESCAPE")

    def test_existing_mount_outside_target_tree_rejected(self) -> None:
        """Reject device if it is already mounted outside the USB tree (e.g. /mnt or /media)."""
        findmnt = self._make_findmnt(
            [
                {
                    "target": "/media/usb",
                    "source": "/dev/sda1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )
        lsblk = self._make_lsblk()
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "MOUNT_OUTSIDE_TARGET_TREE")

    def test_already_mounted_in_tree_rejected(self) -> None:
        """Reject device if it is already mounted under /srv/rpi-dj-music/USB."""
        findmnt = self._make_findmnt(
            [
                {
                    "target": str(self.usb_root / "USB_MUSIC-1234-5678"),
                    "source": "/dev/sda1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )
        lsblk = self._make_lsblk()
        with self.assertRaises(MediaMountError) as ctx:
            plan_add(lsblk, findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "ALREADY_MOUNTED")

    def test_plan_remove_success(self) -> None:
        """Test unmount plan and refresh queue record generation."""
        target_dir = self.usb_root / "USB_MUSIC-1234-5678"
        findmnt = self._make_findmnt(
            [
                {
                    "target": str(target_dir),
                    "source": "/dev/sda1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )

        plan = plan_remove("/dev/sda1", findmnt, root=self.root)

        self.assertIsInstance(plan, UnmountPlan)
        self.assertEqual(plan.argv, ["umount", str(target_dir)])
        self.assertEqual(plan.target_path, target_dir)
        self.assertEqual(plan.mountpoint, str(target_dir))
        self.assertEqual(plan.dev_path, "/dev/sda1")

        # Verify refresh queue record
        expected_record = {
            "schema_version": 1,
            "kind": "refresh_directory",
            "path": str(self.usb_root.as_posix()),
        }
        self.assertEqual(plan.refresh_record, expected_record)

        # Verify Mapping and to_dict
        p_dict = plan.to_dict()
        self.assertEqual(p_dict["argv"], ["umount", str(target_dir)])
        self.assertEqual(p_dict["refresh_record"], expected_record)
        self.assertEqual(plan["dev_path"], "/dev/sda1")

    def test_plan_remove_errors(self) -> None:
        """Test unmount errors: device not mounted and mountpoint outside USB root."""
        findmnt = self._make_findmnt()
        with self.assertRaises(MediaMountError) as ctx:
            plan_remove("/dev/sdb1", findmnt, root=self.root)
        self.assertEqual(ctx.exception.code, "DEVICE_NOT_MOUNTED")

        # Mountpoint outside USB root
        findmnt_ext = self._make_findmnt(
            [
                {
                    "target": "/mnt/external",
                    "source": "/dev/sda1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )
        with self.assertRaises(MediaMountError) as ctx:
            plan_remove("/dev/sda1", findmnt_ext, root=self.root)
        self.assertEqual(ctx.exception.code, "ESCAPE_OR_OUTSIDE_ROOT")

    def test_no_side_effects_or_erased_directories(self) -> None:
        """Ensure planning does not create or delete files or directories."""
        # Pre-populate USB target directory
        dummy_mount = self.usb_root / "TEST_DIR-UUID-9999"
        dummy_mount.mkdir()
        dummy_file = dummy_mount / "track.mp3"
        dummy_file.write_text("audio data", encoding="utf-8")

        findmnt = self._make_findmnt(
            [
                {
                    "target": str(dummy_mount),
                    "source": "/dev/sda1",
                    "fstype": "vfat",
                    "options": "rw",
                }
            ]
        )

        uplan = plan_remove("/dev/sda1", findmnt, root=self.root)
        self.assertIsInstance(uplan, UnmountPlan)

        # Verify directory and file are untouched
        self.assertTrue(dummy_mount.exists())
        self.assertTrue(dummy_file.exists())
        self.assertEqual(dummy_file.read_text(encoding="utf-8"), "audio data")

    def test_json_string_fixtures(self) -> None:
        """Test plan_add and plan_remove with JSON string inputs."""
        lsblk_str = json.dumps(self._make_lsblk())
        findmnt_str = json.dumps(self._make_findmnt())

        plan = plan_add(lsblk_str, findmnt_str, root=self.root)
        self.assertIsInstance(plan, MountPlan)

        target_dir = self.usb_root / "USB_MUSIC-1234-5678"
        findmnt_mounted_str = json.dumps(
            self._make_findmnt(
                [{"target": str(target_dir), "source": "/dev/sda1", "fstype": "vfat", "options": "rw"}]
            )
        )
        uplan = plan_remove("/dev/sda1", findmnt_mounted_str, root=self.root)
        self.assertIsInstance(uplan, UnmountPlan)


if __name__ == "__main__":
    unittest.main()
