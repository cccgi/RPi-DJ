"""Tests for the RPi-DJ display profile contract and resolver.

Covers the current taxonomy only (single15_waveform7, dual15_waveform7,
single15_only, Auto, no_large_display). The superseded solo15/dual15/
touch10_portrait15 taxonomy is retired and intentionally not referenced here.
"""
from __future__ import annotations

import unittest

from tools.display_profile import (
    AUXILIARY_MODE_WAVEFORM,
    PROFILE_AUTO,
    PROFILE_DUAL15_WAVEFORM7,
    PROFILE_NO_LARGE_DISPLAY,
    PROFILE_SINGLE15_ONLY,
    PROFILE_SINGLE15_WAVEFORM7,
    DisplayProfileError,
    resolve_profile,
)


def _output(
    name: str,
    *,
    make: str = "AOC",
    model: str = "Q27G3XMN",
    serial: str | None = "0x00000001",
    active: bool = True,
    transform: str = "normal",
    width: int = 1920,
    height: int = 1080,
) -> dict:
    out = {
        "name": name,
        "make": make,
        "model": model,
        "active": active,
        "transform": transform,
        "current_mode": {"width": width, "height": height, "refresh": 60000},
        "modes": [{"width": width, "height": height, "refresh": 60000}],
        "focused": False,
    }
    if serial is not None:
        out["serial"] = serial
    return out


def _dsi_output(
    name: str = "DSI-2",
    *,
    active: bool = True,
) -> dict:
    return _output(
        name,
        make="Raspberry Pi",
        model="7inch-DSI",
        serial=None,
        active=active,
        width=800,
        height=480,
    )


def _touch_input(identifier: str, name: str = "touch device") -> dict:
    return {"identifier": identifier, "name": name, "type": "touch"}


def _dsi_touch() -> dict:
    return _touch_input("11-0038 generic ft5x06 (00)", name="Generic FT5X06 (00)")


class TestSingle15Waveform7(unittest.TestCase):
    def test_single_hdmi_resolves_as_main_no_dsi(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1")]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, [])
        self.assertEqual(result["desired"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["browser_output"])
        self.assertIsNone(result["auxiliary_output"])
        self.assertIsNone(result["auxiliary_mode"])
        self.assertEqual(result["main_transform"], "normal")
        self.assertIsNone(result["browser_transform"])
        self.assertIsNone(result["touch_identifier"])
        self.assertTrue(result["reason"])

    def test_dsi_present_becomes_waveform_auxiliary(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1"), _dsi_output()]
        inputs = [_dsi_touch()]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, inputs)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["auxiliary_output"], "DSI-2")
        self.assertEqual(result["auxiliary_mode"], AUXILIARY_MODE_WAVEFORM)
        self.assertEqual(result["touch_identifier"], "11-0038 generic ft5x06 (00)")
        self.assertIsNone(result["browser_output"])

    def test_picks_first_usable_hdmi_when_several_present(self) -> None:
        outputs = [
            _output("HDMI-A-2", serial="0x2"),
            _output("HDMI-A-1", serial="0x1"),
        ]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, [])
        self.assertEqual(result["main_output"], "HDMI-A-1")

    def test_dsi2_never_eligible_as_main(self) -> None:
        outputs = [_dsi_output()]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, [])
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])

    def test_portrait_only_hdmi_is_not_promoted_to_main(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1", transform="270")]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, [])
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])

    def test_no_usable_output_resolves_no_large_display(self) -> None:
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, [], [])
        self.assertEqual(result["desired"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])
        self.assertIsNone(result["browser_output"])
        self.assertIsNone(result["auxiliary_output"])
        self.assertIn("NO_USABLE_OUTPUT", result["reason"])

    def test_missing_cable_falls_back_to_no_large_display(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1", active=False)]
        result = resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, [])
        self.assertIsNone(result["main_output"])
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIn("NO_USABLE_OUTPUT", result["reason"])


class TestDual15Waveform7(unittest.TestCase):
    def test_main_landscape_and_browser_portrait_resolve(self) -> None:
        outputs = [
            _output("HDMI-A-1", serial="0x1", transform="normal"),
            _output("HDMI-A-2", serial="0x2", transform="270"),
        ]
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [])
        self.assertEqual(result["desired"], PROFILE_DUAL15_WAVEFORM7)
        self.assertEqual(result["effective"], PROFILE_DUAL15_WAVEFORM7)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["browser_output"], "HDMI-A-2")
        self.assertEqual(result["main_transform"], "normal")
        self.assertEqual(result["browser_transform"], "270")
        self.assertNotEqual(result["main_output"], result["browser_output"])

    def test_dsi_still_available_as_waveform_auxiliary_in_dual_mode(self) -> None:
        outputs = [
            _output("HDMI-A-1", serial="0x1", transform="normal"),
            _output("HDMI-A-2", serial="0x2", transform="270"),
            _dsi_output(),
        ]
        inputs = [_dsi_touch()]
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, inputs)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["browser_output"], "HDMI-A-2")
        self.assertEqual(result["auxiliary_output"], "DSI-2")
        self.assertEqual(result["auxiliary_mode"], AUXILIARY_MODE_WAVEFORM)
        self.assertEqual(result["touch_identifier"], "11-0038 generic ft5x06 (00)")

    def test_missing_second_hdmi_falls_back_to_single15_waveform7_but_keeps_desired(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1", transform="normal")]
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [])
        self.assertEqual(result["desired"], PROFILE_DUAL15_WAVEFORM7, "desired preference must survive a missing cable")
        self.assertEqual(result["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["browser_output"])
        self.assertIsNone(result["browser_transform"])
        self.assertIn("single15_waveform7", result["reason"])

    def test_hotplug_of_second_hdmi_between_calls(self) -> None:
        base_main = _output("HDMI-A-1", serial="0x1", transform="normal")
        second = _output("HDMI-A-2", serial="0x2", transform="270")

        before = resolve_profile(PROFILE_DUAL15_WAVEFORM7, [base_main], [])
        self.assertEqual(before["effective"], PROFILE_SINGLE15_WAVEFORM7)

        after = resolve_profile(PROFILE_DUAL15_WAVEFORM7, [base_main, second], [])
        self.assertEqual(after["effective"], PROFILE_DUAL15_WAVEFORM7)
        self.assertEqual(after["browser_output"], "HDMI-A-2")

        unplugged_again = resolve_profile(PROFILE_DUAL15_WAVEFORM7, [base_main], [])
        self.assertEqual(unplugged_again["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(unplugged_again["desired"], PROFILE_DUAL15_WAVEFORM7)

    def test_never_maps_one_output_to_two_roles(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1")]
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [])
        self.assertIsNone(result["browser_output"])
        self.assertNotEqual(result["main_output"], result["browser_output"])

    def test_identical_model_monitors_without_serial_disambiguated_by_port(self) -> None:
        outputs = [
            _output("HDMI-A-1", model="SAME-MODEL", serial="Unknown", transform="normal"),
            _output("HDMI-A-2", model="SAME-MODEL", serial="Unknown", transform="normal"),
        ]
        state = {"role_by_connector": {"HDMI-A-1": "main", "HDMI-A-2": "browser"}}
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [], state)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["browser_output"], "HDMI-A-2")

    def test_swapped_ports_still_resolved_by_persisted_serial_identity(self) -> None:
        state = {
            "role_by_serial": {
                "AOC|Q27G3XMN|SER-MAIN": "main",
                "AOC|Q27G3XMN|SER-BROWSER": "browser",
            }
        }
        outputs = [
            _output("HDMI-A-1", serial="SER-BROWSER", transform="270"),
            _output("HDMI-A-2", serial="SER-MAIN", transform="normal"),
        ]
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [], state)
        self.assertEqual(result["main_output"], "HDMI-A-2")
        self.assertEqual(result["browser_output"], "HDMI-A-1")

    def test_invalid_or_missing_edid_fields_do_not_crash(self) -> None:
        broken = {
            "name": "HDMI-A-1",
            "active": True,
            "current_mode": {"width": 1920, "height": 1080, "refresh": 60000},
            # make/model/serial entirely absent
        }
        second = _output("HDMI-A-2", serial=None, transform="270")
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, [broken, second], [])
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["browser_output"], "HDMI-A-2")

    def test_persisted_main_role_on_portrait_output_is_not_honored(self) -> None:
        # A persisted "main" role pointing at a portrait-transformed output
        # must not win: main is always landscape.
        outputs = [
            _output("HDMI-A-1", serial="0x1", transform="270"),
            _output("HDMI-A-2", serial="0x2", transform="normal"),
        ]
        state = {"role_by_connector": {"HDMI-A-1": "main", "HDMI-A-2": "browser"}}
        result = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [], state)
        self.assertEqual(result["main_output"], "HDMI-A-2")


class TestSingle15Only(unittest.TestCase):
    def test_resolves_main_with_no_browser_and_no_auxiliary(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1")]
        result = resolve_profile(PROFILE_SINGLE15_ONLY, outputs, [])
        self.assertEqual(result["desired"], PROFILE_SINGLE15_ONLY)
        self.assertEqual(result["effective"], PROFILE_SINGLE15_ONLY)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["browser_output"])
        self.assertIsNone(result["auxiliary_output"])
        self.assertIsNone(result["auxiliary_mode"])
        self.assertIsNone(result["touch_identifier"])

    def test_dsi_present_is_explicitly_not_assigned(self) -> None:
        # single15_only is the explicit operator choice to opt out of the
        # DSI auxiliary even when the panel is physically present.
        outputs = [_output("HDMI-A-1", serial="0x1"), _dsi_output()]
        inputs = [_dsi_touch()]
        result = resolve_profile(PROFILE_SINGLE15_ONLY, outputs, inputs)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["auxiliary_output"])
        self.assertIsNone(result["auxiliary_mode"])
        self.assertIsNone(result["touch_identifier"])

    def test_second_hdmi_present_is_ignored_as_browser(self) -> None:
        outputs = [
            _output("HDMI-A-1", serial="0x1"),
            _output("HDMI-A-2", serial="0x2", transform="270"),
        ]
        result = resolve_profile(PROFILE_SINGLE15_ONLY, outputs, [])
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["browser_output"])

    def test_no_usable_output_resolves_no_large_display(self) -> None:
        result = resolve_profile(PROFILE_SINGLE15_ONLY, [], [])
        self.assertEqual(result["desired"], PROFILE_SINGLE15_ONLY)
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])
        self.assertIn("NO_USABLE_OUTPUT", result["reason"])


class TestAuto(unittest.TestCase):
    def test_auto_resolves_dual_when_two_hdmi_present(self) -> None:
        outputs = [
            _output("HDMI-A-1", serial="0x1", transform="normal"),
            _output("HDMI-A-2", serial="0x2", transform="270"),
        ]
        result = resolve_profile(PROFILE_AUTO, outputs, [])
        self.assertEqual(result["desired"], PROFILE_AUTO)
        self.assertEqual(result["effective"], PROFILE_DUAL15_WAVEFORM7)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertEqual(result["browser_output"], "HDMI-A-2")
        self.assertIn("AUTO_RESOLVED", result["reason"])

    def test_auto_resolves_single_when_one_hdmi_present(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1")]
        result = resolve_profile(PROFILE_AUTO, outputs, [])
        self.assertEqual(result["desired"], PROFILE_AUTO)
        self.assertEqual(result["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["main_output"], "HDMI-A-1")
        self.assertIsNone(result["browser_output"])
        self.assertIn("AUTO_RESOLVED", result["reason"])

    def test_auto_resolves_no_large_display_when_no_hdmi_present(self) -> None:
        result = resolve_profile(PROFILE_AUTO, [], [])
        self.assertEqual(result["desired"], PROFILE_AUTO)
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])
        self.assertIn("AUTO_RESOLVED", result["reason"])

    def test_auto_includes_dsi_auxiliary_when_present(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1"), _dsi_output()]
        inputs = [_dsi_touch()]
        result = resolve_profile(PROFILE_AUTO, outputs, inputs)
        self.assertEqual(result["effective"], PROFILE_SINGLE15_WAVEFORM7)
        self.assertEqual(result["auxiliary_output"], "DSI-2")
        self.assertEqual(result["auxiliary_mode"], AUXILIARY_MODE_WAVEFORM)


class TestNoLargeDisplay(unittest.TestCase):
    def test_explicit_no_large_display_desired_stays_no_large_display(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1"), _dsi_output()]
        result = resolve_profile(PROFILE_NO_LARGE_DISPLAY, outputs, [])
        self.assertEqual(result["desired"], PROFILE_NO_LARGE_DISPLAY)
        self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
        self.assertIsNone(result["main_output"])
        self.assertIsNone(result["browser_output"])
        self.assertIsNone(result["auxiliary_output"])
        self.assertTrue(result["reason"])

    def test_never_maps_full_mixxx_or_library_to_dsi(self) -> None:
        # Only a DSI panel is present; no_large_display must not promote it
        # to main or browser under any desired profile.
        for desired in (PROFILE_SINGLE15_WAVEFORM7, PROFILE_DUAL15_WAVEFORM7, PROFILE_SINGLE15_ONLY, PROFILE_AUTO):
            with self.subTest(desired=desired):
                outputs = [_dsi_output()]
                result = resolve_profile(desired, outputs, [])
                self.assertEqual(result["effective"], PROFILE_NO_LARGE_DISPLAY)
                self.assertIsNone(result["main_output"])
                self.assertIsNone(result["browser_output"])


class TestContractErrors(unittest.TestCase):
    def test_unknown_profile_raises(self) -> None:
        with self.assertRaises(DisplayProfileError) as ctx:
            resolve_profile("quad15", [], [])
        self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")

    def test_retired_profile_ids_are_rejected(self) -> None:
        for retired in ("solo15", "dual15", "touch10_portrait15"):
            with self.subTest(retired=retired):
                with self.assertRaises(DisplayProfileError) as ctx:
                    resolve_profile(retired, [], [])
                self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")

    def test_non_list_outputs_raises(self) -> None:
        with self.assertRaises(DisplayProfileError) as ctx:
            resolve_profile(PROFILE_SINGLE15_WAVEFORM7, {"not": "a list"}, [])
        self.assertEqual(ctx.exception.code, "INVALID_OUTPUTS")

    def test_non_list_inputs_raises(self) -> None:
        with self.assertRaises(DisplayProfileError) as ctx:
            resolve_profile(PROFILE_SINGLE15_WAVEFORM7, [], "not a list")
        self.assertEqual(ctx.exception.code, "INVALID_INPUTS")


class TestIdempotency(unittest.TestCase):
    def test_repeated_calls_with_identical_input_are_identical(self) -> None:
        outputs = [
            _output("HDMI-A-1", serial="0x1", transform="normal"),
            _output("HDMI-A-2", serial="0x2", transform="270"),
        ]
        first = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [])
        second = resolve_profile(PROFILE_DUAL15_WAVEFORM7, outputs, [])
        self.assertEqual(first, second)

    def test_resolver_does_not_mutate_inputs(self) -> None:
        outputs = [_output("HDMI-A-1", serial="0x1")]
        inputs: list[dict] = []
        snapshot_outputs = [dict(o) for o in outputs]
        resolve_profile(PROFILE_SINGLE15_WAVEFORM7, outputs, inputs)
        self.assertEqual(outputs, snapshot_outputs)
        self.assertEqual(inputs, [])


if __name__ == "__main__":
    unittest.main()
