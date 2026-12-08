#!/usr/bin/env python3
"""Offline identity tests for resolve_device; all roots are synthetic."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import resolve_device


class FakeRunner:
    """Record read-only enumeration calls and optionally mutate fake sysfs."""

    def __init__(self, after_first: Any = None) -> None:
        self.calls: list[list[str]] = []
        self.after_first = after_first

    def __call__(self, argv: list[str], **_kwargs: Any) -> tuple[int, bytes, bytes]:
        self.calls.append(list(argv))
        if len(self.calls) == 1 and self.after_first:
            self.after_first()
        if argv == ["aplay", "-l"]:
            return 0, b"card 1: FLX10 [Pioneer DDJ-FLX10], device 0: USB Audio", b""
        if argv == ["amidi", "-l"]:
            return 0, b"Dir Device    Name", b""
        return 127, b"", b"unexpected command"


class ResolverFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="rpi-dj-resolve-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.links: dict[Path, Path] = {}
        self.sys = self.root / "sys"
        self.proc = self.root / "proc"
        self.usb = self.sys / "devices/platform/fe000000.pcie/usb1/1-1"
        # Avoid colon in fake path components so fixtures also run on Windows.
        self.interface = self.usb / "interface-0"
        self.card_index = 1
        self.card_id = "FLX10"
        self._create_usb(self.usb, "SERIAL-A", "1", "7")
        self._create_card(self.card_index, self.card_id, self.interface)
        self._create_pcm(self.card_index, 0, self.interface)
        self._create_midi(self.card_index, 0, self.interface)
        self.lock = self._lock(serial="SERIAL-A", path="/devices/platform/fe000000.pcie/usb1/1-1")
        self.runner = FakeRunner()

    def _mkdir(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _link(self, link: Path, target: Path) -> None:
        # Model sysfs links without requiring Windows Developer Mode or admin.
        self._mkdir(link)
        self.links[link] = target

    def _fake_resolve(self, path: Path, strict: bool = False) -> Path:
        path = Path(path)
        target = self.links.get(path, path)
        if strict and not target.exists():
            raise FileNotFoundError(target)
        return target.absolute()

    def _write(self, path: Path, value: str) -> None:
        self._mkdir(path.parent)
        path.write_text(value, encoding="ascii")

    def _create_usb(self, path: Path, serial: str | None, bus: str, dev: str) -> None:
        self._mkdir(path)
        self._write(path / "idVendor", "2b73\n")
        self._write(path / "idProduct", "0041\n")
        if serial is not None:
            self._write(path / "serial", serial + "\n")
        self._write(path / "busnum", bus + "\n")
        self._write(path / "devnum", dev + "\n")
        self._mkdir(path / "interface-0")
        bus_index = self.sys / "bus/usb/devices"
        self._mkdir(bus_index)
        alias = bus_index / path.name
        self._link(alias, path)

    def _create_card(self, index: int, card_id: str, interface: Path) -> None:
        card = self.sys / f"class/sound/card{index}"
        self._mkdir(card)
        self._link(card / "device", interface)
        proc_cards = self.proc / "asound/cards"
        self._mkdir(proc_cards.parent)
        with proc_cards.open("a", encoding="ascii") as handle:
            handle.write(f" {index} [{card_id:<16}]: USB-Audio - Pioneer DJ\n")

    def _create_pcm(self, card: int, device: int, interface: Path) -> None:
        entry = self.sys / f"class/sound/pcmC{card}D{device}p"
        self._mkdir(entry)
        self._link(entry / "device", interface)

    def _create_midi(self, card: int, device: int, interface: Path) -> None:
        entry = self.sys / f"class/sound/midiC{card}D{device}"
        self._mkdir(entry)
        self._link(entry / "device", interface)

    def _lock(self, *, serial: str | None, path: str, vid: str = "2b73",
              pid: str = "0041") -> dict[str, Any]:
        return {
            "schema_version": 1,
            "status": "pass",
            "reason_codes": [],
            "data": {"vid": vid, "pid": pid, "serial": serial,
                     "physical_usb_path": path, "firmware": "bench-observed",
                     "usb_port_selection": "direct-port-1", "descriptor_artifact": "/evidence/usb.json",
                     "descriptor_sha256": "a" * 64, "operator": "offline-fixture"},
        }

    def _resolve(self) -> dict[str, Any]:
        fake = lambda path, strict=False: self._fake_resolve(path, strict)
        with mock.patch.object(Path, "resolve", fake):
            return resolve_device.resolve(self.lock, self.root, self.runner)

    def _assert_envelope(self, report: dict[str, Any]) -> None:
        self.assertEqual(set(report), {"schema_version", "kind", "run_id", "status",
                                      "reason_codes", "identity_sha256", "artifacts", "data"})
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["kind"], "device")
        self.assertRegex(report["run_id"], r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        self.assertIn(report["status"], {"pass", "fail", "blocked"})
        self.assertIsInstance(report["reason_codes"], list)
        self.assertIsInstance(report["artifacts"], list)
        if report["status"] == "pass":
            self.assertEqual(report["reason_codes"], [])
            self.assertIsInstance(report["data"], dict)
            self.assertEqual(set(report["data"]), {"usb_sysfs", "usb_instance", "card_index",
                                                    "card_id", "pcm_device", "midi_ports",
                                                    "descriptor_sha256"})
        else:
            self.assertTrue(report["reason_codes"])
            self.assertIsNone(report["data"])

    def _assert_blocked(self, expected: str) -> None:
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["reason_codes"], [expected])

    def test_01_exact_locked_usb_identity_passes(self) -> None:
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["data"]["card_index"], 1)
        self.assertEqual(report["data"]["pcm_device"], 0)
        self.assertEqual(report["data"]["midi_ports"], ["/dev/snd/midiC1D0"])
        self.assertEqual(self.runner.calls, [["aplay", "-l"], ["amidi", "-l"]])

    def test_02_card_reorder_uses_locked_usb_not_card_zero(self) -> None:
        unrelated_usb = self.sys / "devices/platform/fe000000.pcie/usb1/1-2"
        self._create_usb(unrelated_usb, "OTHER", "1", "8")
        unrelated_if = unrelated_usb / "interface-0"
        self._create_card(0, "HDMI", unrelated_if)
        self._create_pcm(0, 0, unrelated_if)
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["data"]["card_index"], 1)
        self.assertEqual(report["data"]["card_id"], "FLX10")

    def test_03_hdmi_pcm_enumerated_first_is_not_selected(self) -> None:
        unrelated_usb = self.sys / "devices/platform/fe000000.pcie/usb1/1-3"
        self._create_usb(unrelated_usb, "HDMI-SERIAL", "1", "9")
        unrelated_if = unrelated_usb / "interface-0"
        self._create_card(0, "HDMI", unrelated_if)
        self._create_pcm(0, 0, unrelated_if)
        self._create_pcm(0, 1, unrelated_if)
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["data"]["card_index"], 1)
        self.assertEqual(report["data"]["pcm_device"], 0)

    def test_04_unrelated_pioneer_model_is_rejected(self) -> None:
        self.lock = self._lock(serial="SERIAL-A", path="/devices/platform/fe000000.pcie/usb1/1-1",
                               pid="0045")
        self._assert_blocked("DEVICE_NOT_FOUND")

    def test_05_duplicate_serial_is_ambiguous(self) -> None:
        duplicate = self.sys / "devices/platform/fe000000.pcie/usb1/1-2"
        self._create_usb(duplicate, "SERIAL-A", "1", "8")
        self._assert_blocked("DEVICE_AMBIGUOUS")

    def test_06_no_serial_correct_physical_port_passes(self) -> None:
        self.lock = self._lock(serial=None, path="/devices/platform/fe000000.pcie/usb1/1-1")
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["status"], "pass")

    def test_07_no_serial_wrong_physical_port_is_rejected(self) -> None:
        self.lock = self._lock(serial=None, path="/devices/platform/fe000000.pcie/usb1/1-9")
        self._assert_blocked("DEVICE_NOT_FOUND")

    def test_08_multiple_playback_pcms_are_ambiguous(self) -> None:
        self._create_pcm(1, 1, self.interface)
        self._assert_blocked("AMBIGUOUS_PCM")

    def test_09_no_playback_pcm_is_unavailable(self) -> None:
        (self.sys / "class/sound/pcmC1D0p/device").rmdir()
        (self.sys / "class/sound/pcmC1D0p").rmdir()
        self._assert_blocked("PCM_UNAVAILABLE")

    def test_10_midi_only_controller_does_not_pass(self) -> None:
        (self.sys / "class/sound/pcmC1D0p/device").rmdir()
        (self.sys / "class/sound/pcmC1D0p").rmdir()
        self._assert_blocked("PCM_UNAVAILABLE")

    def test_11_dangling_pcm_symlink_is_ignored_and_blocks(self) -> None:
        pcm_device = self.sys / "class/sound/pcmC1D0p/device"
        self.links[pcm_device] = self.sys / "devices/missing"
        self._assert_blocked("PCM_UNAVAILABLE")

    def test_12_disconnect_during_enumeration_reports_device_changed(self) -> None:
        def disconnect() -> None:
            (self.usb / "devnum").write_text("10\n", encoding="ascii")

        self.runner = FakeRunner(after_first=disconnect)
        self._assert_blocked("DEVICE_CHANGED")

    def test_13_same_path_replug_with_new_devnum_reports_device_changed(self) -> None:
        def replug() -> None:
            (self.usb / "devnum").write_text("11\n", encoding="ascii")

        self.runner = FakeRunner(after_first=replug)
        self._assert_blocked("DEVICE_CHANGED")

    def test_14_device_disappearance_reports_device_changed(self) -> None:
        def disappear() -> None:
            import shutil
            shutil.rmtree(self.usb)

        self.runner = FakeRunner(after_first=disappear)
        self._assert_blocked("DEVICE_CHANGED")

    def test_15_unexpected_shell_or_write_commands_are_never_used(self) -> None:
        self._resolve()
        self.assertEqual(self.runner.calls, [["aplay", "-l"], ["amidi", "-l"]])
        for argv in self.runner.calls:
            self.assertNotIn("sh", argv)
            self.assertFalse(any("send" in item.lower() or "usb" in item.lower() for item in argv))

    def test_16_report_identity_comes_from_selected_usb_not_last_candidate(self) -> None:
        matching_usb = self.sys / "devices/platform/fe000000.pcie/usb1/1-2"
        matching_interface = matching_usb / "interface-0"
        self._create_usb(matching_usb, "SELECTED", "2", "17")
        self._create_card(2, "FLX10_ALT", matching_interface)
        self._create_pcm(2, 3, matching_interface)
        self._create_midi(2, 4, matching_interface)

        unrelated_usb = self.sys / "devices/platform/fe000000.pcie/usb1/1-3"
        unrelated_interface = unrelated_usb / "interface-0"
        self._create_usb(unrelated_usb, "UNRELATED", "9", "99")
        self._create_card(0, "HDMI", unrelated_interface)
        self._create_pcm(0, 0, unrelated_interface)

        self.lock = self._lock(serial="SELECTED",
                               path="/devices/platform/fe000000.pcie/usb1/1-2")
        report = self._resolve()
        self._assert_envelope(report)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["data"]["usb_sysfs"],
                         "/devices/platform/fe000000.pcie/usb1/1-2")
        self.assertEqual(report["data"]["usb_instance"],
                         "/devices/platform/fe000000.pcie/usb1/1-2:2:17")
        self.assertEqual(report["data"]["card_index"], 2)
        self.assertEqual(report["data"]["card_id"], "FLX10_ALT")
        self.assertEqual(report["data"]["pcm_device"], 3)
        self.assertEqual(report["data"]["midi_ports"], ["/dev/snd/midiC2D4"])


if __name__ == "__main__":
    unittest.main()
