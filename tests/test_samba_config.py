"""Tests for RPi-DJ authenticated Samba configuration."""
from __future__ import annotations

import configparser
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONF_PATH = ROOT / "rootfs" / "etc" / "samba" / "smb.conf"


def _parse_smb_conf(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # Preserve casing of option keys
    parser.read(path, encoding="utf-8")
    return parser


class TestSambaConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(CONF_PATH.exists(), f"smb.conf not found at {CONF_PATH}")
        self.config = _parse_smb_conf(CONF_PATH)
        self.raw_text = CONF_PATH.read_text(encoding="utf-8")
        self.lines = [line.strip() for line in self.raw_text.splitlines() if line.strip() and not line.strip().startswith(("#", ";"))]

    def test_sections_present(self) -> None:
        sections = self.config.sections()
        self.assertIn("global", sections)
        self.assertIn("RPi-DJ Music", sections)
        # Exactly two sections: global and RPi-DJ Music
        self.assertEqual(set(sections), {"global", "RPi-DJ Music"})

    def test_global_parameters(self) -> None:
        glob = self.config["global"]
        self.assertEqual(glob.get("server min protocol"), "SMB2_10")
        self.assertEqual(glob.get("map to guest"), "Never")
        self.assertEqual(glob.get("disable netbios"), "yes")
        self.assertEqual(glob.get("smb ports"), "445")
        self.assertEqual(glob.get("ea support"), "yes")
        self.assertEqual(glob.get("vfs objects"), "catia fruit streams_xattr")

    def test_share_parameters(self) -> None:
        share = self.config["RPi-DJ Music"]
        self.assertEqual(share.get("path"), "/srv/rpi-dj-music")
        self.assertEqual(share.get("read only"), "no")
        self.assertEqual(share.get("browseable"), "yes")
        self.assertEqual(share.get("guest ok"), "no")
        self.assertEqual(share.get("valid users"), "rpi")
        self.assertEqual(share.get("force group"), "dj")
        self.assertEqual(share.get("create mask"), "0664")
        self.assertEqual(share.get("directory mask"), "0775")
        self.assertEqual(share.get("force create mode"), "0660")
        self.assertEqual(share.get("force directory mode"), "0770")
        self.assertEqual(share.get("inherit permissions"), "yes")
        self.assertEqual(share.get("hide dot files"), "yes")

    def test_forbidden_directives_absent(self) -> None:
        lowered = self.raw_text.lower()
        forbidden_substrings = [
            "force user",
            "wide links",
            "follow symlinks",
            "write list",
            "public = yes",
            "public = true",
            "guest ok = yes",
            "guest ok = true",
            "encrypt passwords = no",
            "encrypt passwords = false",
            "smb1",
            "nt1",
            "lanman",
        ]
        for forbidden in forbidden_substrings:
            self.assertNotIn(forbidden, lowered, f"Forbidden directive '{forbidden}' found in smb.conf")

        # Strict option name checks across all sections
        for section in self.config.sections():
            sec = self.config[section]
            for key in sec:
                key_norm = key.lower().strip()
                self.assertNotIn(key_norm, {"force user", "wide links", "follow symlinks", "write list", "public"})

    def test_no_credentials_stored(self) -> None:
        lowered = self.raw_text.lower()
        # Ensure no credential or password settings
        self.assertNotIn("password", lowered)
        self.assertNotIn("secret", lowered)
        self.assertNotIn("smbpasswd", lowered)

    def testparm_execution(self) -> None:
        testparm_bin = shutil.which("testparm")
        if not testparm_bin:
            self.skipTest("testparm binary not found in PATH; skipping subprocess test")

        result = subprocess.run(
            [testparm_bin, "-s", str(CONF_PATH)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"testparm failed with code {result.returncode}: {result.stderr}",
        )
        self.assertIn("/srv/rpi-dj-music", result.stdout)


if __name__ == "__main__":
    unittest.main()
