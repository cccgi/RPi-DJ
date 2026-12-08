"""Offline behavioural tests for the pure browser navigation state machine."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.browser_navigation import (
    BrowserCommand,
    BrowserNavigator,
    BrowserNode,
    BrowserState,
)


class TestBrowserNavigation(unittest.TestCase):
    def setUp(self) -> None:
        """Construct the static fixture tree:

        root -> EDM -> Festivals -> FP 2026, plus Internal and USB/Example-uuid.
        """
        self.fp_2026 = BrowserNode(
            id="FP 2026",
            label="FP 2026",
            node_type="playlist",
            children=(),
            tracks=("track_fp1", "track_fp2", "track_fp3"),
            parent_id="Festivals",
        )
        self.festivals = BrowserNode(
            id="Festivals",
            label="Festivals",
            node_type="folder",
            children=(self.fp_2026,),
            tracks=(),
            parent_id="EDM",
        )
        self.edm = BrowserNode(
            id="EDM",
            label="EDM",
            node_type="folder",
            children=(self.festivals,),
            tracks=(),
            parent_id="root",
        )
        self.internal = BrowserNode(
            id="Internal",
            label="Internal",
            node_type="source",
            children=(),
            tracks=("track_int1",),
            parent_id="root",
        )
        self.usb = BrowserNode(
            id="USB/Example-uuid",
            label="USB/Example-uuid",
            node_type="source",
            children=(),
            tracks=(),
            parent_id="root",
        )
        self.tree = BrowserNode(
            id="root",
            label="Root",
            node_type="root",
            children=(self.edm, self.internal, self.usb),
            tracks=(),
            parent_id=None,
        )
        self.navigator = BrowserNavigator()

    def test_1_root_folder_back_noop(self) -> None:
        """1. Root folder Back no-op (same state, empty command list)."""
        state = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "BACK", self.tree)
        self.assertEqual(new_state, state)
        self.assertEqual(commands, ())

    def test_2_view_enters_tracks(self) -> None:
        """2. View of a tree playlist/node enters tracks."""
        state = BrowserState(
            focus="tree",
            active_node_id="FP 2026",
            selected_track_id=None,
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "VIEW", self.tree)
        self.assertEqual(new_state.focus, "tracks")
        self.assertEqual(new_state.active_node_id, "FP 2026")
        self.assertEqual(new_state.selected_track_id, "track_fp1")
        self.assertEqual(new_state.ancestry, ("root", "EDM", "Festivals"))
        self.assertEqual(new_state.search_query, "")
        self.assertEqual(
            commands,
            (
                BrowserCommand(
                    group="[Library]",
                    key="MoveFocusForward",
                    value=1,
                ),
            ),
        )
        self.assertEqual(
            commands[0].to_dict(),
            {"group": "[Library]", "key": "MoveFocusForward", "value": 1},
        )

    def test_3_back_from_tracks_selects_same_playlist(self) -> None:
        """3. Back from tracks selects the same playlist/node."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp2",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "BACK", self.tree)
        self.assertEqual(new_state.focus, "tree")
        self.assertEqual(new_state.active_node_id, "FP 2026")
        self.assertEqual(new_state.selected_track_id, "track_fp2")
        self.assertEqual(new_state.ancestry, ("root", "EDM", "Festivals"))
        self.assertEqual(
            commands,
            (
                BrowserCommand(
                    group="[Library]",
                    key="MoveFocusBackward",
                    value=1,
                ),
            ),
        )
        self.assertEqual(
            commands[0].to_dict(),
            {"group": "[Library]", "key": "MoveFocusBackward", "value": 1},
        )

    def test_4_back_from_playlist_selects_parent(self) -> None:
        """4. Back from playlist selects parent."""
        state = BrowserState(
            focus="tree",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "BACK", self.tree)
        self.assertEqual(new_state.focus, "tree")
        self.assertEqual(new_state.active_node_id, "Festivals")
        self.assertEqual(new_state.ancestry, ("root", "EDM"))
        self.assertEqual(commands, ())

    def test_5_repeated_back_reaches_root(self) -> None:
        """5. Repeated Back reaches root."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        # 1. Back from tracks -> same playlist in tree
        s1, c1 = self.navigator.transition(state, "BACK", self.tree)
        self.assertEqual(s1.focus, "tree")
        self.assertEqual(s1.active_node_id, "FP 2026")
        self.assertEqual(c1, (BrowserCommand("[Library]", "MoveFocusBackward", 1),))

        # 2. Back from FP 2026 -> Festivals
        s2, c2 = self.navigator.transition(s1, "BACK", self.tree)
        self.assertEqual(s2.focus, "tree")
        self.assertEqual(s2.active_node_id, "Festivals")
        self.assertEqual(s2.ancestry, ("root", "EDM"))
        self.assertEqual(c2, ())

        # 3. Back from Festivals -> EDM
        s3, c3 = self.navigator.transition(s2, "BACK", self.tree)
        self.assertEqual(s3.focus, "tree")
        self.assertEqual(s3.active_node_id, "EDM")
        self.assertEqual(s3.ancestry, ("root",))
        self.assertEqual(c3, ())

        # 4. Back from EDM -> root
        s4, c4 = self.navigator.transition(s3, "BACK", self.tree)
        self.assertEqual(s4.focus, "tree")
        self.assertEqual(s4.active_node_id, "root")
        self.assertEqual(s4.ancestry, ())
        self.assertEqual(c4, ())

        # 5. Back from root -> no-op root
        s5, c5 = self.navigator.transition(s4, "BACK", self.tree)
        self.assertEqual(s5, s4)
        self.assertEqual(c5, ())

    def test_6_browse_changes_exactly_one_item_per_signed_detent(self) -> None:
        """6. Browse changes exactly one item per signed detent."""
        # Test in tracks focus:
        s0 = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        # Detent +1 (down) -> track_fp2
        s1, c1 = self.navigator.transition(s0, "BROWSE_DOWN", self.tree)
        self.assertEqual(s1.selected_track_id, "track_fp2")
        self.assertEqual(c1, (BrowserCommand("[Library]", "MoveVertical", 1),))
        self.assertEqual(c1[0].to_dict(), {"group": "[Library]", "key": "MoveVertical", "value": 1})

        # Detent +1 (down) -> track_fp3
        s2, c2 = self.navigator.transition(s1, "BROWSE_DOWN", self.tree)
        self.assertEqual(s2.selected_track_id, "track_fp3")
        self.assertEqual(c2, (BrowserCommand("[Library]", "MoveVertical", 1),))

        # Detent -1 (up) -> track_fp2
        s3, c3 = self.navigator.transition(s2, "BROWSE_UP", self.tree)
        self.assertEqual(s3.selected_track_id, "track_fp2")
        self.assertEqual(c3, (BrowserCommand("[Library]", "MoveVertical", -1),))
        self.assertEqual(c3[0].to_dict(), {"group": "[Library]", "key": "MoveVertical", "value": -1})

        # Test in tree focus:
        st0 = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        # Detent +1 (down) -> EDM
        st1, ct1 = self.navigator.transition(st0, "BROWSE_DOWN", self.tree)
        self.assertEqual(st1.active_node_id, "EDM")
        self.assertEqual(ct1, (BrowserCommand("[Library]", "MoveVertical", 1),))

        # Detent +1 (down) -> Festivals
        st2, ct2 = self.navigator.transition(st1, "BROWSE_DOWN", self.tree)
        self.assertEqual(st2.active_node_id, "Festivals")
        self.assertEqual(ct2, (BrowserCommand("[Library]", "MoveVertical", 1),))

        # Detent -1 (up) -> EDM
        st3, ct3 = self.navigator.transition(st2, "BROWSE_UP", self.tree)
        self.assertEqual(st3.active_node_id, "EDM")
        self.assertEqual(ct3, (BrowserCommand("[Library]", "MoveVertical", -1),))

    def test_7_browse_never_changes_deck_target(self) -> None:
        """7. Browse never changes deck target."""
        for focus in ("tree", "tracks"):
            state = BrowserState(
                focus=focus,
                active_node_id="FP 2026",
                selected_track_id="track_fp1",
                ancestry=("root", "EDM", "Festivals"),
                search_query="",
            )
            for intent in ("BROWSE_UP", "BROWSE_DOWN"):
                new_state, commands = self.navigator.transition(state, intent, self.tree)
                for cmd in commands:
                    self.assertNotIn("Channel", cmd.group)
                    self.assertEqual(cmd.group, "[Library]")
                    self.assertEqual(cmd.key, "MoveVertical")

    def test_8_load_a_emits_channel1_load_selected_track(self) -> None:
        """8. Load A emits only {"group": "[Channel1]", "key": "LoadSelectedTrack", "value": 1}."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "LOAD_A", self.tree)
        self.assertEqual(new_state, state)
        self.assertEqual(
            commands,
            (
                BrowserCommand(
                    group="[Channel1]",
                    key="LoadSelectedTrack",
                    value=1,
                ),
            ),
        )
        self.assertEqual(
            commands[0].to_dict(),
            {"group": "[Channel1]", "key": "LoadSelectedTrack", "value": 1},
        )

    def test_9_load_b_emits_channel2_load_selected_track(self) -> None:
        """9. Load B emits only {"group": "[Channel2]", "key": "LoadSelectedTrack", "value": 1}."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp2",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        new_state, commands = self.navigator.transition(state, "LOAD_B", self.tree)
        self.assertEqual(new_state, state)
        self.assertEqual(
            commands,
            (
                BrowserCommand(
                    group="[Channel2]",
                    key="LoadSelectedTrack",
                    value=1,
                ),
            ),
        )
        self.assertEqual(
            commands[0].to_dict(),
            {"group": "[Channel2]", "key": "LoadSelectedTrack", "value": 1},
        )

    def test_10_load_rejected_with_no_selected_track(self) -> None:
        """10. Load is rejected with no selected track (no command emitted)."""
        # In tracks with None selected_track_id
        state_no_track = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id=None,
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        s_a, c_a = self.navigator.transition(state_no_track, "LOAD_A", self.tree)
        self.assertEqual(s_a, state_no_track)
        self.assertEqual(c_a, ())

        s_b, c_b = self.navigator.transition(state_no_track, "LOAD_B", self.tree)
        self.assertEqual(s_b, state_no_track)
        self.assertEqual(c_b, ())

        # In tree focus even with a track ID set
        state_tree = BrowserState(
            focus="tree",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="",
        )
        st_a, ct_a = self.navigator.transition(state_tree, "LOAD_A", self.tree)
        self.assertEqual(st_a, state_tree)
        self.assertEqual(ct_a, ())

    def test_11_search_back_clears_search_and_applies_back(self) -> None:
        """11. Search Back clears search and then applies ordinary Back transition."""
        # 1. In tracks with active search: clears search and switches focus to tree
        state_tracks = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp2",
            ancestry=("root", "EDM", "Festivals"),
            search_query="festival",
        )
        s1, c1 = self.navigator.transition(state_tracks, "BACK", self.tree)
        self.assertEqual(s1.focus, "tree")
        self.assertEqual(s1.active_node_id, "FP 2026")
        self.assertEqual(s1.selected_track_id, "track_fp2")
        self.assertEqual(s1.search_query, "")
        self.assertEqual(c1, (BrowserCommand("[Library]", "MoveFocusBackward", 1),))

        # 2. In tree at playlist with active search: clears search and selects parent
        state_tree_playlist = BrowserState(
            focus="tree",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="query",
        )
        s2, c2 = self.navigator.transition(state_tree_playlist, "BACK", self.tree)
        self.assertEqual(s2.focus, "tree")
        self.assertEqual(s2.active_node_id, "Festivals")
        self.assertEqual(s2.ancestry, ("root", "EDM"))
        self.assertEqual(s2.search_query, "")
        self.assertEqual(c2, ())

        # 3. In tree at root with active search: clears search and remains at root
        state_tree_root = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="root search",
        )
        s3, c3 = self.navigator.transition(state_tree_root, "BACK", self.tree)
        self.assertEqual(s3.focus, "tree")
        self.assertEqual(s3.active_node_id, "root")
        self.assertEqual(s3.ancestry, ())
        self.assertEqual(s3.search_query, "")
        self.assertEqual(c3, ())

    def test_12_disconnect_reconnect_preserves_serialized_state(self) -> None:
        """12. Disconnect/reconnect preserves a serialized state byte-for-byte."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp2",
            ancestry=("root", "EDM", "Festivals"),
            search_query="test",
        )
        serialized_orig = json.dumps(state.to_dict(), sort_keys=True)

        s_disc, c_disc = self.navigator.transition(
            state, "CONTROLLER_DISCONNECTED", self.tree
        )
        self.assertEqual(s_disc, state)
        self.assertEqual(c_disc, ())
        self.assertEqual(json.dumps(s_disc.to_dict(), sort_keys=True), serialized_orig)

        s_reconn, c_reconn = self.navigator.transition(
            s_disc, "CONTROLLER_RECONNECTED", self.tree
        )
        self.assertEqual(s_reconn, state)
        self.assertEqual(c_reconn, ())
        self.assertEqual(json.dumps(s_reconn.to_dict(), sort_keys=True), serialized_orig)

    def test_clear_search_intent(self) -> None:
        """CLEAR_SEARCH clears search_query without triggering Back transition."""
        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="query",
        )
        new_state, commands = self.navigator.transition(state, "CLEAR_SEARCH", self.tree)
        self.assertEqual(new_state.focus, "tracks")
        self.assertEqual(new_state.search_query, "")
        self.assertEqual(commands, ())

    def test_immutability(self) -> None:
        """Verify BrowserState and BrowserCommand instances are immutable."""
        state = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        with self.assertRaises((TypeError, AttributeError)):
            state.focus = "tracks"  # type: ignore[misc]

        cmd = BrowserCommand(group="[Library]", key="MoveVertical", value=1)
        with self.assertRaises((TypeError, AttributeError)):
            cmd.value = -1  # type: ignore[misc]

    def test_malformed_input_rejections(self) -> None:
        """Raise ValueError for malformed inputs or unknown intents."""
        state = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        # Unknown intent
        for bad_intent in ("UNKNOWN", "PLAY", "STOP", "EJECT", ""):
            with self.assertRaises(ValueError):
                self.navigator.transition(state, bad_intent, self.tree)

        # Invalid focus
        with self.assertRaises(ValueError):
            BrowserState(
                focus="invalid",
                active_node_id="root",
                selected_track_id=None,
                ancestry=(),
                search_query="",
            )

        # Empty active_node_id
        with self.assertRaises(ValueError):
            BrowserState(
                focus="tree",
                active_node_id="",
                selected_track_id=None,
                ancestry=(),
                search_query="",
            )

        # Node not in tree
        missing_state = BrowserState(
            focus="tree",
            active_node_id="nonexistent_node",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        with self.assertRaises(ValueError):
            self.navigator.transition(missing_state, "VIEW", self.tree)

    def test_contract_schema_validation(self) -> None:
        """Verify BrowserState.to_dict() validates against spec/browser-smb-contract.json."""
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not available")

        contract_path = ROOT / "spec" / "browser-smb-contract.json"
        if not contract_path.exists():
            self.skipTest("browser-smb-contract.json not found")

        schema_all = json.loads(contract_path.read_text(encoding="utf-8"))
        state_schema = schema_all["$defs"]["BrowserState"]

        state = BrowserState(
            focus="tracks",
            active_node_id="FP 2026",
            selected_track_id="track_fp1",
            ancestry=("root", "EDM", "Festivals"),
            search_query="test",
        )
        jsonschema.validate(instance=state.to_dict(), schema=state_schema)

        # Also validate with selected_track_id=None
        state_none = BrowserState(
            focus="tree",
            active_node_id="root",
            selected_track_id=None,
            ancestry=(),
            search_query="",
        )
        jsonschema.validate(instance=state_none.to_dict(), schema=state_schema)


if __name__ == "__main__":
    unittest.main()
