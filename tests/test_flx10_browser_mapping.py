"""Tests for B2: routing both FLX-10 Browse rotaries and four-deck loads.

These tests replay the real D1 hardware capture
(``evidence/flx10-browser-capture.json``) through the pure decision logic in
``tools/flx10_browser_router.py`` and assert the exact resulting Mixxx
control calls -- no live Mixxx process, Qt, ALSA, or MIDI hardware required,
per this repo's house style (see ``tests/test_media_mount.py``,
``tests/test_display_profile.py``).

They also directly inspect ``controllers/flx10/Pioneer-DDJ-FLX10.midi.xml``
and ``Pioneer-DDJ-FLX10-script.js`` so that a future accidental
re-introduction of an unconfirmed/invented MIDI binding (like the removed
``[Channel3]``/``[Channel4]`` ``LoadSelectedTrack`` bindings at 0x96/0x48 and
0x96/0x49, which no D1 capture ever observed) fails CI instead of being
silently reintroduced.
"""
from __future__ import annotations

import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools.flx10_browser_router import (
    FOCUS_NONE,
    FOCUS_SEARCHBAR,
    FOCUS_SIDEBAR,
    FOCUS_TRACKS_TABLE,
    BrowserRouter,
    DeckLayerState,
    MixxxCommand,
    decode_event,
    parse_raw_bytes,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = REPO_ROOT / "evidence" / "flx10-browser-capture.json"
XML_PATH = REPO_ROOT / "controllers" / "flx10" / "Pioneer-DDJ-FLX10.midi.xml"
JS_PATH = REPO_ROOT / "controllers" / "flx10" / "Pioneer-DDJ-FLX10-script.js"


def _load_evidence() -> dict:
    with EVIDENCE_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def _session(evidence: dict, session_id: str) -> dict:
    for session in evidence["sessions"]:
        if session["session_id"] == session_id:
            return session
    raise AssertionError(f"session {session_id!r} not found in evidence file")


class DecodeEventTest(unittest.TestCase):
    """decode_event only recognizes the five D1-confirmed identities."""

    def test_browse_cw_and_ccw(self):
        self.assertEqual(decode_event(0xB6, 0x40, 1), {"intent": "BROWSE", "detents": 1})
        self.assertEqual(decode_event(0xB6, 0x40, 127), {"intent": "BROWSE", "detents": -1})

    def test_load_left_and_right_press(self):
        self.assertEqual(decode_event(0x96, 0x46, 0x7F), {"intent": "LOAD", "side": "left"})
        self.assertEqual(decode_event(0x96, 0x47, 0x7F), {"intent": "LOAD", "side": "right"})

    def test_load_release_ignored(self):
        self.assertIsNone(decode_event(0x96, 0x46, 0x00))
        self.assertIsNone(decode_event(0x96, 0x47, 0x00))
        self.assertIsNone(decode_event(0x86, 0x46, 0x00))

    def test_back_and_view_press(self):
        self.assertEqual(decode_event(0x96, 0x65, 0x7F), {"intent": "BACK"})
        self.assertEqual(decode_event(0x96, 0x7A, 0x7F), {"intent": "VIEW"})

    def test_back_and_view_release_ignored(self):
        self.assertIsNone(decode_event(0x96, 0x65, 0x00))
        self.assertIsNone(decode_event(0x96, 0x7A, 0x00))
        self.assertIsNone(decode_event(0x86, 0x65, 0x00))
        self.assertIsNone(decode_event(0x86, 0x7A, 0x00))

    def test_unconfirmed_notes_are_not_guessed(self):
        """0x48/0x49 on channel 6 were never captured by D1 for anything --
        they must not silently decode to a load (the exact invented-binding
        bug this ticket corrects in the XML)."""
        self.assertIsNone(decode_event(0x96, 0x48, 0x7F))
        self.assertIsNone(decode_event(0x96, 0x49, 0x7F))

    def test_deck_layer_selector_press_resolved(self):
        """Resolved 2026-10-01 by capture5_deck_layer_selectors_isolated: the
        physical button's own press/release is a fixed identity per side --
        left = channel 2 / note 114, right = channel 3 / note 114 -- the
        same regardless of toggle direction."""
        self.assertEqual(
            decode_event(0x92, 0x72, 0x7F), {"intent": "LAYER_TOGGLE", "side": "left"}
        )
        self.assertEqual(
            decode_event(0x93, 0x72, 0x7F), {"intent": "LAYER_TOGGLE", "side": "right"}
        )

    def test_deck_layer_selector_release_ignored(self):
        self.assertIsNone(decode_event(0x82, 0x72, 0x00))
        self.assertIsNone(decode_event(0x83, 0x72, 0x00))

    def test_deck_layer_led_echo_bytes_remain_unbound(self):
        """Note 60 (0x3C) on any channel is the controller's own LED-state
        echo of which deck is active -- informational only, never a control
        to bind. Also confirms notes 114 on channels 0/1 (never observed by
        either D1 or the follow-up capture) stay unbound -- only channel 2
        (left) and channel 3 (right) are confirmed identities."""
        for channel_status in (0x90, 0x91, 0x92, 0x93):
            self.assertIsNone(decode_event(channel_status, 0x3C, 0x7F))
        self.assertIsNone(decode_event(0x90, 0x72, 0x7F))
        self.assertIsNone(decode_event(0x91, 0x72, 0x7F))

    def test_invalid_bytes_raise(self):
        with self.assertRaises(ValueError):
            decode_event(0x100, 0x00, 0x00)
        with self.assertRaises(ValueError):
            decode_event(0x90, -1, 0x00)


class MixxxCommandTest(unittest.TestCase):
    def test_valid_command(self):
        cmd = MixxxCommand(group="[Library]", key="MoveVertical", value=1)
        self.assertEqual(cmd.to_dict(), {"group": "[Library]", "key": "MoveVertical", "value": 1})

    def test_rejects_empty_group(self):
        with self.assertRaises(ValueError):
            MixxxCommand(group="", key="MoveVertical", value=1)

    def test_rejects_non_numeric_value(self):
        with self.assertRaises(ValueError):
            MixxxCommand(group="[Library]", key="MoveVertical", value="1")  # type: ignore[arg-type]


class DeckLayerStateTest(unittest.TestCase):
    def test_defaults_match_only_confirmed_layer(self):
        layers = DeckLayerState()
        self.assertEqual(layers.left, 1)
        self.assertEqual(layers.right, 2)

    def test_valid_layer_changes(self):
        layers = DeckLayerState()
        left3 = layers.with_layer("left", 3)
        self.assertEqual(left3.left, 3)
        self.assertEqual(left3.right, 2)  # unaffected
        right4 = layers.with_layer("right", 4)
        self.assertEqual(right4.right, 4)
        self.assertEqual(right4.left, 1)  # unaffected

    def test_rejects_cross_side_deck_numbers(self):
        with self.assertRaises(ValueError):
            DeckLayerState(left=2)  # 2/4 belong to the right side
        with self.assertRaises(ValueError):
            DeckLayerState(right=1)  # 1/3 belong to the left side

    def test_rejects_invalid_side(self):
        with self.assertRaises(ValueError):
            DeckLayerState().with_layer("middle", 1)


class RouteBrowseTest(unittest.TestCase):
    """Rotary routing is pane- and side-independent; exactly one command per
    detent, matching the plan's "no doubled row advances" gate."""

    def test_cw_and_ccw(self):
        self.assertEqual(
            BrowserRouter.route_browse(1),
            (MixxxCommand(group="[Library]", key="MoveVertical", value=1),),
        )
        self.assertEqual(
            BrowserRouter.route_browse(-1),
            (MixxxCommand(group="[Library]", key="MoveVertical", value=-1),),
        )

    def test_exactly_one_command_per_detent(self):
        for detents in (1, -1):
            self.assertEqual(len(BrowserRouter.route_browse(detents)), 1)

    def test_rejects_non_detent_values(self):
        with self.assertRaises(ValueError):
            BrowserRouter.route_browse(2)
        with self.assertRaises(ValueError):
            BrowserRouter.route_browse(0)


class RouteViewTest(unittest.TestCase):
    def test_always_enters_tracks_table(self):
        self.assertEqual(
            BrowserRouter.route_view(),
            (MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_TRACKS_TABLE),),
        )


class RouteBackTest(unittest.TestCase):
    """Hierarchical Back state machine at the model boundary (focused_widget
    + native QTreeView MoveLeft), per the plan's explicit requirement that a
    generic "focus backward" control alone is insufficient."""

    def test_back_from_tracks_returns_to_same_tree_node(self):
        self.assertEqual(
            BrowserRouter.route_back(FOCUS_TRACKS_TABLE),
            (MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_SIDEBAR),),
        )

    def test_back_from_tree_asks_mixxx_native_parent_navigation(self):
        self.assertEqual(
            BrowserRouter.route_back(FOCUS_SIDEBAR),
            (MixxxCommand(group="[Library]", key="MoveLeft", value=1),),
        )

    def test_repeated_back_at_tree_keeps_asking_moveleft(self):
        """Mixxx's own QTreeView Key_Left handling (collapse/select-parent,
        no-op at root) is what satisfies "repeated Back reaches root and
        then no-ops" -- our router's job is only to keep asking for it
        consistently, never to duplicate that tree-walking logic itself."""
        for _ in range(5):
            self.assertEqual(
                BrowserRouter.route_back(FOCUS_SIDEBAR),
                (MixxxCommand(group="[Library]", key="MoveLeft", value=1),),
            )

    def test_back_from_search_or_unfocused_enters_tree_as_safe_baseline(self):
        for focus in (FOCUS_SEARCHBAR, FOCUS_NONE, 4, 5, 6):
            self.assertEqual(
                BrowserRouter.route_back(focus),
                (MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_SIDEBAR),),
            )


class RouteLoadMatrixTest(unittest.TestCase):
    """Gate: both rotaries (sides) x four deck layers x three panes x load.

    Load routing depends only on (side, DeckLayerState) -- never on pane/
    focus (loading loads whatever is currently selected in Mixxx's own real
    library model, which B1 already owns) and never on the other side's
    layer. This is exercised for all three panes to prove pane-independence,
    and for all four valid (left, right) layer combinations to prove layer-
    correctness, for both physical sides.
    """

    PANES = (FOCUS_SIDEBAR, FOCUS_TRACKS_TABLE, FOCUS_SEARCHBAR)
    LAYER_COMBOS = (
        DeckLayerState(left=1, right=2),
        DeckLayerState(left=1, right=4),
        DeckLayerState(left=3, right=2),
        DeckLayerState(left=3, right=4),
    )

    def test_load_matrix(self):
        for layers in self.LAYER_COMBOS:
            for pane in self.PANES:  # pane must never affect the outcome
                with self.subTest(layers=layers, pane=pane):
                    left_cmd = BrowserRouter.route_load("left", layers)
                    right_cmd = BrowserRouter.route_load("right", layers)
                    self.assertEqual(
                        left_cmd,
                        (
                            MixxxCommand(
                                group=f"[Channel{layers.left}]",
                                key="LoadSelectedTrack",
                                value=1,
                            ),
                        ),
                    )
                    self.assertEqual(
                        right_cmd,
                        (
                            MixxxCommand(
                                group=f"[Channel{layers.right}]",
                                key="LoadSelectedTrack",
                                value=1,
                            ),
                        ),
                    )
                    # Both sides never target the same deck for any valid layer.
                    self.assertNotEqual(layers.left, layers.right)

    def test_protected_load_is_not_this_routers_concern(self):
        """Per the plan's single-writer architecture, Mixxx's own
        ProtectedLoad behavior decides whether a load actually happens; this
        router's only job is emitting the correct target command
        unconditionally, every time, regardless of any assumed playback
        state (which this router never reads or models)."""
        layers = DeckLayerState(left=3, right=4)
        for _ in range(3):  # "playing"/"protected" or not, same command each time
            self.assertEqual(
                BrowserRouter.route_load("left", layers),
                (MixxxCommand(group="[Channel3]", key="LoadSelectedTrack", value=1),),
            )

    def test_rejects_invalid_side(self):
        with self.assertRaises(ValueError):
            BrowserRouter.route_load("middle", DeckLayerState())


class ToggleLayerTest(unittest.TestCase):
    """BrowserRouter.toggle_layer: resolved 2026-10-01, see
    capture5_deck_layer_selectors_isolated. Pure local-state flip, never a
    Mixxx command (the plan's single-writer-architecture / "deck selection
    changes the target, not the highlighted track" rule)."""

    def test_left_toggles_between_1_and_3(self):
        layers = DeckLayerState()
        toggled = BrowserRouter.toggle_layer("left", layers)
        self.assertEqual(toggled, DeckLayerState(left=3, right=2))
        back = BrowserRouter.toggle_layer("left", toggled)
        self.assertEqual(back, DeckLayerState(left=1, right=2))

    def test_right_toggles_between_2_and_4(self):
        layers = DeckLayerState()
        toggled = BrowserRouter.toggle_layer("right", layers)
        self.assertEqual(toggled, DeckLayerState(left=1, right=4))
        back = BrowserRouter.toggle_layer("right", toggled)
        self.assertEqual(back, DeckLayerState(left=1, right=2))

    def test_toggling_one_side_never_affects_the_other(self):
        layers = DeckLayerState(left=3, right=4)
        self.assertEqual(BrowserRouter.toggle_layer("left", layers).right, 4)
        self.assertEqual(BrowserRouter.toggle_layer("right", layers).left, 3)

    def test_rejects_invalid_side(self):
        with self.assertRaises(ValueError):
            BrowserRouter.toggle_layer("middle", DeckLayerState())


class RouteIntentDispatchTest(unittest.TestCase):
    def test_dispatches_each_intent_kind(self):
        self.assertEqual(
            BrowserRouter.route_intent({"intent": "BROWSE", "detents": 1}),
            BrowserRouter.route_browse(1),
        )
        self.assertEqual(
            BrowserRouter.route_intent({"intent": "VIEW"}),
            BrowserRouter.route_view(),
        )
        self.assertEqual(
            BrowserRouter.route_intent({"intent": "BACK"}, focused_widget=FOCUS_SIDEBAR),
            BrowserRouter.route_back(FOCUS_SIDEBAR),
        )
        self.assertEqual(
            BrowserRouter.route_intent({"intent": "LOAD", "side": "left"}, layers=DeckLayerState()),
            BrowserRouter.route_load("left", DeckLayerState()),
        )

    def test_rejects_unknown_intent(self):
        with self.assertRaises(ValueError):
            BrowserRouter.route_intent({"intent": "NOPE"})

    def test_layer_toggle_is_deliberately_not_a_routable_intent(self):
        """LAYER_TOGGLE is local deck-layer state, never a Mixxx engine
        command -- route_intent only ever returns real control writes, so a
        LAYER_TOGGLE intent must raise here rather than silently no-op or
        return an empty command tuple. The controller script calls
        BrowserRouter.toggle_layer (equivalently, DDJFLX10.setDeckLayer)
        directly instead; see ToggleLayerTest."""
        with self.assertRaises(ValueError):
            BrowserRouter.route_intent({"intent": "LAYER_TOGGLE", "side": "left"})


class D1CaptureReplayTest(unittest.TestCase):
    """Replay the real D1 evidence file sessions end to end."""

    @classmethod
    def setUpClass(cls):
        cls.evidence = _load_evidence()

    def test_evidence_file_present_and_shaped(self):
        self.assertEqual(self.evidence["schema_version"], 1)
        self.assertEqual(self.evidence["controller_usb_id"], "2b73:0041")

    def test_zero_event_session_replays_to_nothing(self):
        session = _session(self.evidence, "capture1_empty")
        self.assertEqual(session["outcome"], "zero_events")
        self.assertEqual(session["events"], [])

    def test_both_sides_browse_rotation_produce_identical_commands(self):
        """The core shared-identity gate: independent physical capture of
        both the left and right Browse rotary, replayed through the router,
        must produce byte-for-byte identical Mixxx commands -- proving both
        physical controls drive the one shared selection, with no per-side
        divergence introduced anywhere in this mapping layer."""
        session = _session(self.evidence, "capture2_browse_and_buttons")
        left_commands = []
        right_commands = []
        for event in session["events"]:
            if not isinstance(event.get("seq"), int):
                continue  # skip the superseded-block note entry
            if event["physical_control"] != "browse_rotary":
                continue
            status, data1, data2 = parse_raw_bytes(event["raw_bytes"])
            intent = decode_event(status, data1, data2)
            self.assertIsNotNone(intent, event)
            commands = BrowserRouter.route_intent(intent)
            if event["side"] == "left":
                left_commands.append(commands)
            else:
                right_commands.append(commands)

        self.assertEqual(len(left_commands), 10)  # 5 CW + 5 CCW, per D1 method
        self.assertEqual(len(right_commands), 10)
        self.assertEqual(left_commands, right_commands)
        # And the actual directionality is correct: 5 "+1" (CW) then 5 "-1" (CCW).
        expected = [(MixxxCommand("[Library]", "MoveVertical", 1),)] * 5 + [
            (MixxxCommand("[Library]", "MoveVertical", -1),)
        ] * 5
        self.assertEqual(left_commands, expected)

    def test_back_and_view_events_from_capture2(self):
        session = _session(self.evidence, "capture2_browse_and_buttons")
        by_control = {}
        for event in session["events"]:
            if not isinstance(event.get("seq"), int):
                continue
            if event["physical_control"] not in ("back_button", "view_button"):
                continue
            status, data1, data2 = parse_raw_bytes(event["raw_bytes"])
            intent = decode_event(status, data1, data2)
            by_control.setdefault(
                (event["physical_control"], event["action"]), []
            ).append(intent)

        self.assertEqual(
            by_control[("back_button", "press")], [{"intent": "BACK"}]
        )
        self.assertEqual(by_control[("back_button", "release")], [None])
        self.assertEqual(
            by_control[("view_button", "press")], [{"intent": "VIEW"}]
        )
        self.assertEqual(by_control[("view_button", "release")], [None])

    def test_isolated_load_button_capture_routes_to_confirmed_default_layer(self):
        """capture4_button_isolation is D1's authoritative, clean replay for
        Load identity (superseding the messier capture2/3 ordering)."""
        session = _session(self.evidence, "capture4_button_isolation")
        layers = DeckLayerState()  # default/only-confirmed layer, 1/2
        left_loads = 0
        right_loads = 0
        for event in session["events"]:
            status, data1, data2 = parse_raw_bytes(event["raw_bytes"])
            intent = decode_event(status, data1, data2)
            if intent is None:
                self.assertEqual(event["action"], "release")
                continue
            commands = BrowserRouter.route_intent(intent, layers=layers)
            if event["side"] == "left":
                left_loads += 1
                self.assertEqual(
                    commands,
                    (MixxxCommand("[Channel1]", "LoadSelectedTrack", 1),),
                )
            else:
                right_loads += 1
                self.assertEqual(
                    commands,
                    (MixxxCommand("[Channel2]", "LoadSelectedTrack", 1),),
                )
        self.assertEqual(left_loads, 3)
        self.assertEqual(right_loads, 3)

    def test_layer_selector_capture_is_not_replayed_as_confirmed(self):
        """capture3_layer_selectors is explicitly recorded as ambiguous; this
        test documents (rather than silently skips) that its raw decoded
        lines are not plugged into decode_event anywhere, by construction --
        decode_event only recognizes status/data1 pairs this module's
        constants name, none of which match those lines' channels 0-3."""
        session = _session(self.evidence, "capture3_layer_selectors")
        self.assertEqual(session["outcome"], "events_captured_ambiguous")
        self.assertIn("NOT treated as resolved evidence", session["note"])

    def test_deck_layer_selector_isolated_capture_replays_correctly(self):
        """capture5_deck_layer_selectors_isolated is the resolved follow-up
        (2026-10-01, orchestrator-led, live FLX-10). Its raw bytes are
        byte-identical to capture3's "ambiguous" data -- what changed is the
        interpretation, not the hardware. Replays every press/release event
        through decode_event + BrowserRouter.toggle_layer and asserts the
        resulting DeckLayerState matches each event's recorded
        from_deck/to_deck, and that the LED-echo events (note 60) never
        decode to anything (they are not pressed/released controls)."""
        session = _session(self.evidence, "capture5_deck_layer_selectors_isolated")
        self.assertEqual(session["outcome"], "events_captured_resolved")
        layers = DeckLayerState()
        for event in session["events"]:
            status, data1, data2 = parse_raw_bytes(event["raw_bytes"])
            if event["physical_control"] == "deck_layer_led_echo":
                self.assertIsNone(decode_event(status, data1, data2), event)
                continue
            intent = decode_event(status, data1, data2)
            if event["action"] == "release":
                self.assertIsNone(intent, event)
                continue
            self.assertEqual(intent, {"intent": "LAYER_TOGGLE", "side": event["side"]})
            layers = BrowserRouter.toggle_layer(event["side"], layers)
            actual_deck = layers.left if event["side"] == "left" else layers.right
            self.assertEqual(actual_deck, event["to_deck"], event)


class ControllerXmlBindingTest(unittest.TestCase):
    """Lock the controller XML to the confirmed D1 bindings and the fix for
    the previously-invented 0x96/0x48 and 0x96/0x49 bindings."""

    @classmethod
    def setUpClass(cls):
        cls.tree = ET.parse(XML_PATH)
        cls.controls = cls.tree.getroot().findall(".//control")

    def _find(self, status_hex: str, midino_hex: str):
        matches = [
            c
            for c in self.controls
            if c.findtext("status") == status_hex and c.findtext("midino") == midino_hex
        ]
        return matches

    def test_browse_rotary_binding_unchanged(self):
        matches = self._find("0xB6", "0x40")
        self.assertEqual(len(matches), 1)
        control = matches[0]
        self.assertEqual(control.findtext("group"), "[Library]")
        self.assertEqual(control.findtext("key"), "MoveVertical")
        self.assertIsNotNone(control.find("options/selectknob"))

    def test_load_left_is_script_bound_not_hardcoded(self):
        matches = self._find("0x96", "0x46")
        self.assertEqual(len(matches), 1)
        control = matches[0]
        self.assertEqual(control.findtext("key"), "DDJFLX10.loadLeft")
        self.assertIsNotNone(control.find("options/script-binding"))

    def test_load_right_is_script_bound_not_hardcoded(self):
        matches = self._find("0x96", "0x47")
        self.assertEqual(len(matches), 1)
        control = matches[0]
        self.assertEqual(control.findtext("key"), "DDJFLX10.loadRight")
        self.assertIsNotNone(control.find("options/script-binding"))

    def test_invented_channel3_channel4_load_bindings_are_gone(self):
        """Regression lock: these two bindings had zero D1 capture evidence
        and must never silently come back."""
        self.assertEqual(self._find("0x96", "0x48"), [])
        self.assertEqual(self._find("0x96", "0x49"), [])

    def test_back_is_script_bound(self):
        matches = self._find("0x96", "0x65")
        self.assertEqual(len(matches), 1)
        control = matches[0]
        self.assertEqual(control.findtext("key"), "DDJFLX10.browserBack")
        self.assertIsNotNone(control.find("options/script-binding"))

    def test_view_is_script_bound(self):
        matches = self._find("0x96", "0x7A")
        self.assertEqual(len(matches), 1)
        control = matches[0]
        self.assertEqual(control.findtext("key"), "DDJFLX10.browserView")
        self.assertIsNotNone(control.find("options/script-binding"))

    def test_deck_layer_toggle_bindings_resolved(self):
        """Resolved 2026-10-01 (capture5_deck_layer_selectors_isolated)."""
        left = self._find("0x92", "0x72")
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0].findtext("key"), "DDJFLX10.leftDeckLayerToggle")
        self.assertIsNotNone(left[0].find("options/script-binding"))

        right = self._find("0x93", "0x72")
        self.assertEqual(len(right), 1)
        self.assertEqual(right[0].findtext("key"), "DDJFLX10.rightDeckLayerToggle")
        self.assertIsNotNone(right[0].find("options/script-binding"))

    def test_deck_layer_led_echo_bytes_remain_unbound(self):
        """Note 60 (0x3C) is the controller's own LED-state echo of which
        deck is active -- informational only, never a control to bind.
        Channels 0/1 note 114 (0x72) also remain unbound: no capture ever
        observed those bytes, only channel 2 (left) and channel 3 (right)."""
        for status in ("0x90", "0x91", "0x92", "0x93"):
            self.assertEqual(self._find(status, "0x3C"), [])
        self.assertEqual(self._find("0x90", "0x72"), [])
        self.assertEqual(self._find("0x91", "0x72"), [])


class ControllerScriptContentTest(unittest.TestCase):
    """Lightweight static checks on the JS source (no JS engine available in
    this test environment); confirms the handlers this ticket requires exist
    and guard on note-off the same way the Python mirror does."""

    @classmethod
    def setUpClass(cls):
        cls.source = JS_PATH.read_text(encoding="utf-8")

    def test_required_functions_defined(self):
        for name in (
            "DDJFLX10.browserBack",
            "DDJFLX10.browserView",
            "DDJFLX10.loadLeft",
            "DDJFLX10.loadRight",
            "DDJFLX10.setDeckLayer",
            "DDJFLX10.leftDeckLayerToggle",
            "DDJFLX10.rightDeckLayerToggle",
        ):
            with self.subTest(name=name):
                self.assertRegex(self.source, re.escape(name) + r"\s*=\s*function")

    def test_load_and_button_handlers_guard_on_release(self):
        for name in (
            "browserBack",
            "browserView",
            "loadLeft",
            "loadRight",
            "leftDeckLayerToggle",
            "rightDeckLayerToggle",
        ):
            match = re.search(
                r"DDJFLX10\." + name + r"\s*=\s*function[^{]*\{(.*?)\n\};",
                self.source,
                re.DOTALL,
            )
            self.assertIsNotNone(match, f"could not locate {name} body")
            self.assertIn("value === 0", match.group(1))

    def test_focus_enum_matches_mixxx_source_order(self):
        """None=0, Searchbar=1, Sidebar=2, TracksTable=3 per
        src/library/library_decl.h, read-only inspected on the Pi."""
        self.assertIn("NONE: 0", self.source)
        self.assertIn("SEARCHBAR: 1", self.source)
        self.assertIn("SIDEBAR: 2", self.source)
        self.assertIn("TRACKS_TABLE: 3", self.source)

    def test_browser_layer_defaults_match_confirmed_layer(self):
        self.assertIn("browserLayer = {left: 1, right: 2}", self.source)

    def test_set_deck_layer_is_called_by_both_toggle_handlers(self):
        """Resolved 2026-10-01: setDeckLayer is no longer dead code -- both
        new toggle handlers call it exactly once each."""
        calls = re.findall(r"DDJFLX10\.setDeckLayer\(", self.source)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
