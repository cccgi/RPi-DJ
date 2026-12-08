"""Controller-independent browser navigator and state machine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_INTENTS = frozenset({
    "BROWSE_UP",
    "BROWSE_DOWN",
    "VIEW",
    "BACK",
    "LOAD_A",
    "LOAD_B",
    "CLEAR_SEARCH",
    "CONTROLLER_DISCONNECTED",
    "CONTROLLER_RECONNECTED",
})


@dataclass(frozen=True)
class BrowserCommand:
    """Mixxx library control object command."""

    group: str
    key: str
    value: int

    def __post_init__(self) -> None:
        if not isinstance(self.group, str) or not self.group:
            raise ValueError(f"Invalid group: {self.group!r}")
        if not isinstance(self.key, str) or not self.key:
            raise ValueError(f"Invalid key: {self.key!r}")
        if not isinstance(self.value, int):
            raise ValueError(f"Invalid value: {self.value!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "group": self.group,
            "key": self.key,
            "value": self.value,
        }


@dataclass(frozen=True)
class BrowserNode:
    """Hierarchical node in the browser tree."""

    id: str
    label: str
    node_type: str
    children: tuple[BrowserNode, ...] = ()
    tracks: tuple[str, ...] = ()
    parent_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError(f"Invalid id: {self.id!r}")
        if not isinstance(self.label, str):
            raise ValueError(f"Invalid label: {self.label!r}")
        if not isinstance(self.node_type, str):
            raise ValueError(f"Invalid node_type: {self.node_type!r}")
        if isinstance(self.children, list):
            object.__setattr__(self, "children", tuple(self.children))
        elif not isinstance(self.children, tuple):
            raise ValueError(f"Invalid children: {self.children!r}")
        if isinstance(self.tracks, list):
            object.__setattr__(self, "tracks", tuple(self.tracks))
        elif not isinstance(self.tracks, tuple):
            raise ValueError(f"Invalid tracks: {self.tracks!r}")
        if self.parent_id is not None and not isinstance(self.parent_id, str):
            raise ValueError(f"Invalid parent_id: {self.parent_id!r}")


@dataclass(frozen=True)
class BrowserState:
    """Immutable state of the browser interface."""

    focus: str
    active_node_id: str
    selected_track_id: str | None
    ancestry: tuple[str, ...]
    search_query: str

    def __post_init__(self) -> None:
        if self.focus not in ("tree", "tracks"):
            raise ValueError(f"Invalid focus: {self.focus!r}")
        if not isinstance(self.active_node_id, str) or not self.active_node_id:
            raise ValueError(f"Invalid active_node_id: {self.active_node_id!r}")
        if self.selected_track_id is not None and (
            not isinstance(self.selected_track_id, str) or not self.selected_track_id
        ):
            raise ValueError(f"Invalid selected_track_id: {self.selected_track_id!r}")
        if not isinstance(self.ancestry, (tuple, list)):
            raise ValueError(f"Invalid ancestry: {self.ancestry!r}")
        if isinstance(self.ancestry, list):
            object.__setattr__(self, "ancestry", tuple(self.ancestry))
        for a in self.ancestry:
            if not isinstance(a, str) or not a:
                raise ValueError(f"Invalid ancestry element: {a!r}")
        if not isinstance(self.search_query, str):
            raise ValueError(f"Invalid search_query: {self.search_query!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "focus": self.focus,
            "active_node_id": self.active_node_id,
            "selected_track_id": self.selected_track_id,
            "ancestry": list(self.ancestry),
            "search_query": self.search_query,
        }


def _build_node_map(node: BrowserNode) -> dict[str, BrowserNode]:
    mapping: dict[str, BrowserNode] = {node.id: node}
    for child in node.children:
        mapping.update(_build_node_map(child))
    return mapping


def _flatten_tree(node: BrowserNode) -> list[BrowserNode]:
    result = [node]
    for child in node.children:
        result.extend(_flatten_tree(child))
    return result


def _compute_ancestry(tree: BrowserNode, target_id: str) -> tuple[str, ...]:
    def _search(curr: BrowserNode, path: tuple[str, ...]) -> tuple[str, ...] | None:
        if curr.id == target_id:
            return path
        for child in curr.children:
            res = _search(child, path + (curr.id,))
            if res is not None:
                return res
        return None

    ancestry = _search(tree, ())
    if ancestry is None:
        raise ValueError(f"Node {target_id!r} not found in tree")
    return ancestry


class BrowserNavigator:
    """Pure state machine translating navigation intents into Mixxx control commands."""

    @staticmethod
    def transition(
        state: BrowserState,
        intent: str,
        tree: BrowserNode,
    ) -> tuple[BrowserState, tuple[BrowserCommand, ...]]:
        if not isinstance(state, BrowserState):
            raise ValueError("state must be an instance of BrowserState")
        if not isinstance(tree, BrowserNode):
            raise ValueError("tree must be an instance of BrowserNode")
        if intent not in VALID_INTENTS:
            raise ValueError(f"Unknown intent: {intent!r}")

        node_map = _build_node_map(tree)
        if state.active_node_id not in node_map:
            raise ValueError(f"Active node {state.active_node_id!r} not found in tree")

        if intent in ("CONTROLLER_DISCONNECTED", "CONTROLLER_RECONNECTED"):
            return state, ()

        if intent == "CLEAR_SEARCH":
            if state.search_query != "":
                return (
                    BrowserState(
                        focus=state.focus,
                        active_node_id=state.active_node_id,
                        selected_track_id=state.selected_track_id,
                        ancestry=state.ancestry,
                        search_query="",
                    ),
                    (),
                )
            return state, ()

        if intent == "VIEW":
            if state.focus == "tree":
                active_node = node_map[state.active_node_id]
                selected_track = state.selected_track_id
                if selected_track is None or selected_track not in active_node.tracks:
                    selected_track = active_node.tracks[0] if active_node.tracks else None

                new_state = BrowserState(
                    focus="tracks",
                    active_node_id=state.active_node_id,
                    selected_track_id=selected_track,
                    ancestry=state.ancestry,
                    search_query=state.search_query,
                )
                return new_state, (
                    BrowserCommand(
                        group="[Library]",
                        key="MoveFocusForward",
                        value=1,
                    ),
                )
            return state, ()

        if intent == "BACK":
            curr_state = state
            if curr_state.search_query != "":
                curr_state = BrowserState(
                    focus=curr_state.focus,
                    active_node_id=curr_state.active_node_id,
                    selected_track_id=curr_state.selected_track_id,
                    ancestry=curr_state.ancestry,
                    search_query="",
                )

            if curr_state.focus == "tracks":
                new_state = BrowserState(
                    focus="tree",
                    active_node_id=curr_state.active_node_id,
                    selected_track_id=curr_state.selected_track_id,
                    ancestry=curr_state.ancestry,
                    search_query=curr_state.search_query,
                )
                return new_state, (
                    BrowserCommand(
                        group="[Library]",
                        key="MoveFocusBackward",
                        value=1,
                    ),
                )

            # focus is "tree"
            if curr_state.active_node_id == tree.id:
                # at root: identical state and empty commands
                return curr_state, ()

            active_node = node_map[curr_state.active_node_id]
            parent_id = active_node.parent_id
            if parent_id is None or parent_id not in node_map:
                raise ValueError("TREE_PARENT_UNRESOLVED")

            parent_ancestry = _compute_ancestry(tree, parent_id)
            new_state = BrowserState(
                focus="tree",
                active_node_id=parent_id,
                selected_track_id=curr_state.selected_track_id,
                ancestry=parent_ancestry,
                search_query=curr_state.search_query,
            )
            return new_state, ()

        if intent == "LOAD_A":
            if state.focus == "tracks" and state.selected_track_id is not None:
                return state, (
                    BrowserCommand(
                        group="[Channel1]",
                        key="LoadSelectedTrack",
                        value=1,
                    ),
                )
            return state, ()

        if intent == "LOAD_B":
            if state.focus == "tracks" and state.selected_track_id is not None:
                return state, (
                    BrowserCommand(
                        group="[Channel2]",
                        key="LoadSelectedTrack",
                        value=1,
                    ),
                )
            return state, ()

        if intent in ("BROWSE_UP", "BROWSE_DOWN"):
            delta = -1 if intent == "BROWSE_UP" else 1
            cmd = (
                BrowserCommand(
                    group="[Library]",
                    key="MoveVertical",
                    value=delta,
                ),
            )
            active_node = node_map[state.active_node_id]

            if state.focus == "tracks":
                tracks = active_node.tracks
                if not tracks:
                    new_track_id = None
                elif state.selected_track_id in tracks:
                    curr_idx = tracks.index(state.selected_track_id)
                    new_idx = max(0, min(len(tracks) - 1, curr_idx + delta))
                    new_track_id = tracks[new_idx]
                else:
                    new_track_id = tracks[0]

                new_state = BrowserState(
                    focus=state.focus,
                    active_node_id=state.active_node_id,
                    selected_track_id=new_track_id,
                    ancestry=state.ancestry,
                    search_query=state.search_query,
                )
                return new_state, cmd

            # focus is "tree"
            all_nodes = _flatten_tree(tree)
            node_ids = [n.id for n in all_nodes]
            curr_idx = node_ids.index(state.active_node_id)
            new_idx = max(0, min(len(all_nodes) - 1, curr_idx + delta))
            new_node = all_nodes[new_idx]
            new_ancestry = _compute_ancestry(tree, new_node.id)

            new_state = BrowserState(
                focus=state.focus,
                active_node_id=new_node.id,
                selected_track_id=state.selected_track_id,
                ancestry=new_ancestry,
                search_query=state.search_query,
            )
            return new_state, cmd

        raise ValueError(f"Unhandled intent: {intent!r}")
