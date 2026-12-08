"""Tests for RPi-DJ media ingestion systemd unit definitions."""
from __future__ import annotations

import configparser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVICE_PATH = ROOT / "rootfs" / "etc" / "systemd" / "system" / "rpi-dj-media-ingest.service"
PATH_PATH = ROOT / "rootfs" / "etc" / "systemd" / "system" / "rpi-dj-media-ingest.path"


def _parse_unit_file(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment]
    parser.read(path, encoding="utf-8")
    return parser


class TestMediaIngestUnits(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(SERVICE_PATH.exists(), f"Service file not found at {SERVICE_PATH}")
        self.assertTrue(PATH_PATH.exists(), f"Path file not found at {PATH_PATH}")
        self.service_config = _parse_unit_file(SERVICE_PATH)
        self.path_config = _parse_unit_file(PATH_PATH)
        self.service_text = SERVICE_PATH.read_text(encoding="utf-8")
        self.path_text = PATH_PATH.read_text(encoding="utf-8")

    def test_service_unit_section(self) -> None:
        self.assertIn("Unit", self.service_config.sections())
        unit = self.service_config["Unit"]
        self.assertEqual(unit.get("Description"), "RPi-DJ Media Ingestion Service")
        self.assertEqual(unit.get("After"), "local-fs.target")
        self.assertNotIn("RequiredBy", unit)
        self.assertNotIn("Before", unit)
        self.assertNotIn("mixxx", self.service_text.lower())

    def test_service_service_section_hardening_and_execution(self) -> None:
        self.assertIn("Service", self.service_config.sections())
        service = self.service_config["Service"]
        self.assertEqual(service.get("Type"), "oneshot")
        self.assertEqual(service.get("User"), "dj")
        self.assertNotEqual(service.get("User"), "root")
        self.assertEqual(service.get("Group"), "dj")
        self.assertEqual(service.get("UMask"), "0002")
        self.assertEqual(
            service.get("ExecStart"),
            "/usr/bin/python3 /usr/local/libexec/rpi-dj/media_ingest.py --root /srv/rpi-dj-music --queue /run/rpi-dj/media-refresh.jsonl --scan-once",
        )
        self.assertEqual(service.get("NoNewPrivileges"), "yes")
        self.assertEqual(service.get("PrivateTmp"), "yes")
        self.assertEqual(service.get("ProtectSystem"), "strict")
        self.assertEqual(service.get("ReadWritePaths"), "/srv/rpi-dj-music /run/rpi-dj")
        self.assertEqual(service.get("ProtectHome"), "yes")
        self.assertEqual(service.get("TimeoutStartSec"), "30")

    def test_service_no_restart_loop_or_privilege_escalation(self) -> None:
        service = self.service_config["Service"]
        self.assertNotIn("Restart", service)
        self.assertNotEqual(service.get("User"), "root")
        self.assertNotEqual(service.get("Group"), "root")

    def test_path_unit_section(self) -> None:
        self.assertIn("Unit", self.path_config.sections())
        unit = self.path_config["Unit"]
        self.assertEqual(unit.get("Description"), "RPi-DJ Media Ingestion Watcher")
        self.assertEqual(unit.get("After"), "local-fs.target")

    def test_path_path_section(self) -> None:
        self.assertIn("Path", self.path_config.sections())
        path_sec = self.path_config["Path"]
        self.assertEqual(path_sec.get("PathChanged"), "/srv/rpi-dj-music/.incoming")
        self.assertNotEqual(path_sec.get("PathChanged"), "/srv/rpi-dj-music")
        self.assertNotIn("PathModified", path_sec)

    def test_path_install_section(self) -> None:
        self.assertIn("Install", self.path_config.sections())
        install = self.path_config["Install"]
        self.assertEqual(install.get("WantedBy"), "multi-user.target")

    def test_no_usb_dependency_or_mixxx_coupling(self) -> None:
        for text in (self.service_text, self.path_text):
            self.assertNotIn("usb", text.lower())
            self.assertNotIn("mixxx", text.lower())