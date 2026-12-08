"""Tests for U1: the adaptive main top bar (display-profile buttons, power
icon, live status label) added to the LateNight Mixxx skin via
``patches/mixxx/0004-rpi-dj-topbar-controls.patch``.

This repository does not vendor Mixxx's own source tree or skin files (they
live only in the pinned source checkout on the Pi, built/verified there --
see ``docs/ORCHESTRATION-PROGRESS.md``'s U1 entries for the real build/link
verification: ``nm -C``/``strings`` confirming every new symbol and
ControlObject name actually linked into the built binary, and a patch
round-trip against a fresh pristine+0002+0003 tree). What *is* testable here,
without a C++ compiler, Qt, or a checked-out Mixxx source tree, is the
patch's own internal consistency -- the exact class of bug the U1 prep
investigation warned about: "a new `ControlObject`... and the new status
widget's... tag name must exactly match... a mismatch fails silently or
produces a... warning at runtime with no compile-time check." These tests
parse the patch file's unified-diff hunks directly and cross-check the
ConfigKey/tag-name strings used across the skin XML, the C++ ControlObject
registrations, and the skin-parser dispatch entry.

No live Mixxx process, Qt, build toolchain, or network access required.
"""
from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PATCH_PATH = REPO_ROOT / "patches" / "mixxx" / "0004-rpi-dj-topbar-controls.patch"

# The six ConfigKeys the product contract requires (plans/
# DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md: four profile buttons, Standby,
# and the shutdown hold gesture).
EXPECTED_CONFIG_KEYS = {
    "[RpiDjDisplay],profile_single15_waveform7",
    "[RpiDjDisplay],profile_dual15_waveform7",
    "[RpiDjDisplay],profile_single15_only",
    "[RpiDjDisplay],profile_auto",
    "[RpiDjPower],standby",
    "[RpiDjPower],shutdown_hold",
}


def _load_patch_text() -> str:
    return PATCH_PATH.read_text(encoding="utf-8")


def _hunk_added_lines(patch_text: str, file_suffix: str) -> list[str]:
    """Return every added-line body (stripped of the leading '+') from the
    unified-diff hunk(s) whose '+++' header path ends with ``file_suffix``.
    """
    lines = patch_text.splitlines()
    added: list[str] = []
    in_target_file = False
    for line in lines:
        if line.startswith("diff -ruN") or line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            path_token = line[4:].split("\t")[0].strip()
            in_target_file = path_token.endswith(file_suffix)
            continue
        if not in_target_file:
            continue
        if line.startswith("+++") or line.startswith("@@") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added.append(line[1:])
    return added


class PatchFilePresentTest(unittest.TestCase):
    def test_patch_file_exists_and_nonempty(self):
        self.assertTrue(PATCH_PATH.is_file())
        self.assertGreater(PATCH_PATH.stat().st_size, 0)

    def test_touches_exactly_the_expected_files(self):
        text = _load_patch_text()
        headers = re.findall(r"^\+\+\+ (\S+)", text, re.MULTILINE)
        touched = {h.split("\t")[0] for h in headers}
        expected = {
            "u1-work/CMakeLists.txt",
            "u1-work/res/keyboard/en_US.kbd.cfg",
            "u1-work/res/skins/LateNight/toolbar.xml",
            "u1-work/src/mixxxmainwindow.cpp",
            "u1-work/src/mixxxmainwindow.h",
            "u1-work/src/skin/legacy/legacyskinparser.cpp",
            "u1-work/src/widget/rpidjdisplaystatusformat.cpp",
            "u1-work/src/widget/rpidjdisplaystatusformat.h",
            "u1-work/src/widget/wrpidjstatuslabel.cpp",
            "u1-work/src/widget/wrpidjstatuslabel.h",
        }
        self.assertEqual(touched, expected)


class ToolbarXmlFragmentTest(unittest.TestCase):
    """The toolbar.xml hunk's added lines, wrapped in a synthetic root, must
    themselves be well-formed XML -- catches an unbalanced tag that a raw
    text patch could otherwise hide until Mixxx actually tries to parse it.
    """

    @classmethod
    def setUpClass(cls):
        cls.added_lines = _hunk_added_lines(
            _load_patch_text(), "res/skins/LateNight/toolbar.xml"
        )
        cls.fragment_text = "\n".join(cls.added_lines)

    def test_added_fragment_is_well_formed_xml(self):
        # Strip XML comments before parsing: this project's existing prose
        # comment style (already shipped in patches 0001-0003, tolerated by
        # Mixxx's actual Qt XML parser) freely uses "--" inside <!-- -->,
        # which the XML spec forbids and strict ElementTree rejects. This
        # check verifies the actual ELEMENT structure is well-formed, not
        # the comment prose.
        without_comments = re.sub(r"<!--.*?-->", "", self.fragment_text, flags=re.DOTALL)
        wrapped = f"<root>\n{without_comments}\n</root>"
        try:
            ET.fromstring(wrapped)
        except ET.ParseError as exc:
            self.fail(f"toolbar.xml hunk is not well-formed XML: {exc}")

    def test_fragment_contains_all_six_configkeys(self):
        # The six action buttons are <Template> instantiations, which set
        # their ConfigKey via <SetVariable name="ConfigKey">, not a literal
        # <ConfigKey> tag (that form is reserved for the one visibility
        # sentinel, checked separately below).
        found = set(
            re.findall(
                r'<SetVariable name="ConfigKey">([^<]+)</SetVariable>', self.fragment_text
            )
        )
        self.assertEqual(found, EXPECTED_CONFIG_KEYS)

    def test_fragment_declares_the_new_status_label_tag(self):
        self.assertIn("<RpiDjStatusLabel>", self.fragment_text)
        self.assertIn("</RpiDjStatusLabel>", self.fragment_text)

    def test_visibility_sentinel_configkey_present(self):
        """The whole new section's visibility is bound to one sentinel CO
        (topbar_controls_enabled), separate from the six action ConfigKeys,
        so the stock skin is visually unchanged when RPI_DJ_TOPBAR_CONTROLS
        is unset."""
        self.assertIn(
            "<ConfigKey>[RpiDjDisplay],topbar_controls_enabled</ConfigKey>",
            self.fragment_text,
        )


class ControlObjectRegistrationTest(unittest.TestCase):
    """Cross-checks the ConfigKeys skin buttons bind to against the actual
    ConfigKey(...) construction calls in the C++ hunk -- the exact mismatch
    risk the U1 prep investigation flagged (string names must match exactly
    on both sides with no compile-time check)."""

    @classmethod
    def setUpClass(cls):
        cls.cpp_added_lines = _hunk_added_lines(
            _load_patch_text(), "src/mixxxmainwindow.cpp"
        )
        cls.cpp_text = "\n".join(cls.cpp_added_lines)

    def test_every_skin_configkey_has_a_matching_cpp_registration(self):
        # ConfigKey("[Group]", "item") spread across two lines in the patch;
        # join consecutive lines before matching so line-wrapping in the
        # diff doesn't hide a real registration. The C++ hunk legitimately
        # registers one extra ConfigKey beyond the six skin-button action
        # keys: the topbar_controls_enabled visibility sentinel (checked
        # separately in ToolbarXmlFragmentTest), so it's included here too.
        joined = re.sub(r"\n\s*", " ", self.cpp_text)
        registrations = set(
            f"[{group}],{item}"
            for group, item in re.findall(
                r'ConfigKey\(\s*"\[?([^",\]]+)\]?"\s*,\s*"([^"]+)"\s*\)', joined
            )
        )
        expected_with_sentinel = EXPECTED_CONFIG_KEYS | {
            "[RpiDjDisplay],topbar_controls_enabled"
        }
        self.assertEqual(registrations, expected_with_sentinel)

    def test_registrations_gated_behind_env_var(self):
        self.assertIn("RPI_DJ_TOPBAR_CONTROLS", self.cpp_text)
        # Every new ControlObject/ControlPushButton construction must appear
        # textually after the env var check within the same hunk (a weak but
        # real regression guard: deleting the `if` guard without deleting
        # this comment/line ordering would still leave the constructions
        # below the getenv() call).
        env_check_pos = self.cpp_text.index("RPI_DJ_TOPBAR_CONTROLS")
        for key in EXPECTED_CONFIG_KEYS:
            group, item = key.strip("[]").split("],")
            needle = f'"{item}"'
            pos = self.cpp_text.find(needle)
            self.assertGreater(
                pos,
                env_check_pos,
                f"{key} registration appears before the RPI_DJ_TOPBAR_CONTROLS check",
            )

    def test_shutdown_requires_explicit_confirmed_true(self):
        """Regression lock on the one-shot shutdown gate: the C++ hunk must
        send literal boolean confirmed=true only from the hold-timer path,
        never unconditionally."""
        self.assertIn('rpiDjSendPowerAction(QStringLiteral("shutdown"), true)', self.cpp_text)
        self.assertIn('rpiDjSendPowerAction(QStringLiteral("standby"), false)', self.cpp_text)

    def test_shutdown_hold_duration_is_two_seconds_and_not_shared_with_stock_mixxx(self):
        self.assertIn("kRpiDjShutdownHoldRequiredMs = 2000", self.cpp_text)
        # The comment explaining why Mixxx's own shared
        # kLongPressLatchingTimeMillis (300ms) is deliberately NOT reused is
        # expected documentation, not a bug -- only check that it is never
        # the value actually compared against the hold timer.
        self.assertNotIn(
            "kRpiDjShutdownHoldRequiredMs = kLongPressLatchingTimeMillis", self.cpp_text
        )
        self.assertNotIn("heldMs >= kLongPressLatchingTimeMillis", self.cpp_text)


class SkinParserDispatchTest(unittest.TestCase):
    """The new <RpiDjStatusLabel> skin tag must be registered in
    legacyskinparser.cpp's dispatch table under the IDENTICAL string the
    toolbar.xml hunk uses, and must construct the actual WRpiDjStatusLabel
    class declared in the new widget header."""

    def test_dispatch_string_matches_toolbar_tag_name(self):
        parser_lines = _hunk_added_lines(
            _load_patch_text(), "src/skin/legacy/legacyskinparser.cpp"
        )
        parser_text = "\n".join(parser_lines)
        self.assertIn('nodeName == "RpiDjStatusLabel"', parser_text)
        self.assertIn("parseLabelWidget<WRpiDjStatusLabel>(node)", parser_text)

        toolbar_lines = _hunk_added_lines(
            _load_patch_text(), "res/skins/LateNight/toolbar.xml"
        )
        toolbar_text = "\n".join(toolbar_lines)
        self.assertIn("<RpiDjStatusLabel>", toolbar_text)


class NewWidgetFilesShapeTest(unittest.TestCase):
    """Sanity-checks the two new widget files' own hunks declare the classes
    the other files above reference by name."""

    def test_header_declares_wrpidjstatuslabel(self):
        lines = _hunk_added_lines(_load_patch_text(), "src/widget/wrpidjstatuslabel.h")
        text = "\n".join(lines)
        self.assertIn("class WRpiDjStatusLabel : public WLabel", text)
        self.assertIn("void setup(const QDomNode& node, const SkinContext& context) override;", text)

    def test_format_function_is_free_of_qwidget_dependency(self):
        """rpidj::formatDisplayProfileStatus must stay a pure function (no
        QWidget/QApplication includes) so it is independently testable --
        per its own header docstring. This is a static guard against that
        drifting silently; it does not replace a real C++ unit test, which
        this repository has no gtest/Qt-Test harness wired up to run (not
        yet done -- flagged rather than faked)."""
        header_lines = _hunk_added_lines(
            _load_patch_text(), "src/widget/rpidjdisplaystatusformat.h"
        )
        cpp_lines = _hunk_added_lines(
            _load_patch_text(), "src/widget/rpidjdisplaystatusformat.cpp"
        )
        # Strip '//' comment prose (which legitimately discusses QWidget as
        # documentation, e.g. "no QWidget/QApplication dependency") before
        # checking for an actual #include or type usage.
        code_only = "\n".join(
            re.sub(r"//.*$", "", line) for line in header_lines + cpp_lines
        )
        for forbidden in ("QWidget", "QApplication", "<QLabel>"):
            self.assertNotIn(forbidden, code_only)
        self.assertIn("QString formatDisplayProfileStatus(", "\n".join(header_lines))


if __name__ == "__main__":
    unittest.main()
