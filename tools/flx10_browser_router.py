"""Pure decision logic routing confirmed FLX-10 browser MIDI events to Mixxx
library/channel control commands.

This module is a Python mirror of the decision logic implemented for real in
``controllers/flx10/Pioneer-DDJ-FLX10-script.js`` (the ``DDJFLX10.browserBack``,
``DDJFLX10.browserView``, ``DDJFLX10.loadLeft``, and ``DDJFLX10.loadRight``
functions). It exists so B2's mapping logic can be unit-tested by replaying
real captured MIDI byte sequences and asserting exact resulting Mixxx control
calls, without a Mixxx process, Qt, or ALSA -- the same plan/execute
separation this repo already uses in ``tools/media_mount.py`` and
``tools/display_profile.py``. Mixxx itself (via the JS script) is still the
only thing that ever actually calls ``engine.setValue``; this module performs
no I/O.

Grounded exclusively in:
  - ``evidence/flx10-browser-capture.json`` (D1 live hardware capture,
    2026-10-01).
  - Read-only inspection of the pinned Mixxx 2.5.0+dfsg source on the Pi,
    ``src/library/librarycontrol.cpp`` and ``src/library/library_decl.h``
    (2026-10-01): the ``FocusWidget`` enum order, the fact that
    ``[Library],focused_widget`` is read/write (a script can set it and
    ``LibraryControl::setLibraryFocus()`` moves real Qt keyboard focus), and
    that ``[Library],MoveLeft`` sends a native ``Qt::Key_Left`` to whichever
    widget currently has focus (which, for the sidebar's QTreeView, collapses
    the current node or selects its parent under stock Qt behavior).

2026-10-01 follow-up capture (orchestrator-led, live FLX-10, isolated to just
the two physical deck-layer-selector buttons) resolved the prior ambiguity:
each side's button is a simple toggle that always emits the SAME note
identity regardless of direction -- left = channel 2 / note 114, right =
channel 3 / note 114 (press = Note On vel 127, release = Note Off). The
earlier-captured "channels 0-3, notes 60" activity is a separate, unrelated
signal: the controller's own LED-state echo of which deck (0=1, 1=2, 2=3,
3=4) is currently active on that side, not a control to bind. Raw capture
log is recorded in ``docs/ORCHESTRATION-PROGRESS.md``'s U1/B2 follow-up
entry. ``LAYER_LEFT_STATUS``/``LAYER_RIGHT_STATUS`` below and
``BrowserRouter.toggle_layer`` implement this.

Deliberately NOT implemented here (open questions, not guesses -- see this
module's accompanying test file and the B2 handoff report):
  - Whether the two Browse-knob-press notes (0x46/0x47) change identity when
    layer 3/4 is active. Unconfirmed by D1. This module always decodes 0x46
    as "load, left side" and 0x47 as "load, right side" (the only hardware
    evidence that exists) and resolves the *target channel* from
    ``DeckLayerState``, which is the only approach consistent with not
    inventing a second note identity for the unconfirmed case.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

# Mixxx src/library/library_decl.h FocusWidget enum order, confirmed via
# read-only inspection of the pinned 2.5.0+dfsg source on the Pi
# (/srv/rpi-dj/cache/sources/mixxx-2.5.0+dfsg/src/library/library_decl.h).
FOCUS_NONE = 0
FOCUS_SEARCHBAR = 1
FOCUS_SIDEBAR = 2
FOCUS_TRACKS_TABLE = 3
FOCUS_CONTEXT_MENU = 4
FOCUS_DIALOG = 5
FOCUS_UNKNOWN = 6

_VALID_LEFT_DECKS = (1, 3)
_VALID_RIGHT_DECKS = (2, 4)
_VALID_SIDES = ("left", "right")

# Confirmed D1 MIDI identities (evidence/flx10-browser-capture.json).
# All five arrive on ALSA sequencer client 24:0, status byte channel 6
# (0xB6 for the shared Browse rotary CC, 0x96 for the four Note On buttons).
BROWSE_STATUS = 0xB6
BROWSE_CONTROL = 0x40
LOAD_LEFT_STATUS = 0x96
LOAD_LEFT_NOTE = 0x46
LOAD_RIGHT_STATUS = 0x96
LOAD_RIGHT_NOTE = 0x47
BACK_STATUS = 0x96
BACK_NOTE = 0x65
VIEW_STATUS = 0x96
VIEW_NOTE = 0x7A

# Deck-layer-selector buttons, confirmed by a 2026-10-01 isolated live
# capture (see module docstring). Each side's button toggles regardless of
# direction, always on the same channel/note: left = Note On/Off channel 2,
# right = Note On/Off channel 3, both note 114 (0x72). Status bytes below
# are Note On; a Note Off event on the same channel/note is the release
# (data2 == 0), ignored the same way the other buttons ignore release.
LAYER_LEFT_STATUS = 0x92
LAYER_LEFT_NOTE = 0x72
LAYER_RIGHT_STATUS = 0x93
LAYER_RIGHT_NOTE = 0x72


@dataclass(frozen=True)
class MixxxCommand:
    """One Mixxx engine control write (group, key, value)."""

    group: str
    key: str
    value: float

    def __post_init__(self) -> None:
        if not isinstance(self.group, str) or not self.group:
            raise ValueError(f"Invalid group: {self.group!r}")
        if not isinstance(self.key, str) or not self.key:
            raise ValueError(f"Invalid key: {self.key!r}")
        if not isinstance(self.value, (int, float)) or isinstance(self.value, bool):
            raise ValueError(f"Invalid value: {self.value!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"group": self.group, "key": self.key, "value": self.value}


@dataclass(frozen=True)
class DeckLayerState:
    """Which physical deck each side currently targets for Load.

    Defaults match the only layer D1 ever confirmed by hardware capture
    (left=1, right=2). Nothing in this codebase currently changes this at
    runtime from a MIDI handler -- see the module docstring.
    """

    left: int = 1
    right: int = 2

    def __post_init__(self) -> None:
        if self.left not in _VALID_LEFT_DECKS:
            raise ValueError(f"Invalid left deck: {self.left!r}")
        if self.right not in _VALID_RIGHT_DECKS:
            raise ValueError(f"Invalid right deck: {self.right!r}")

    def with_layer(self, side: str, deck: int) -> "DeckLayerState":
        """Return a new state with one side's target deck changed."""
        if side == "left":
            return replace(self, left=deck)
        if side == "right":
            return replace(self, right=deck)
        raise ValueError(f"Invalid side: {side!r}")


def decode_event(status: int, data1: int, data2: int) -> dict[str, Any] | None:
    """Decode one raw MIDI event into a semantic intent dict, or ``None``.

    Only decodes the five D1-confirmed identities. Any other byte triple --
    including the two notes (0x48/0x49) that were previously, and
    incorrectly, bound in the XML to ``[Channel3]``/``[Channel4]``
    ``LoadSelectedTrack`` with zero capture evidence -- deliberately returns
    ``None`` rather than guessing.
    """
    if not (0 <= status <= 0xFF and 0 <= data1 <= 0x7F and 0 <= data2 <= 0x7F):
        raise ValueError(f"Invalid MIDI bytes: status={status!r} data1={data1!r} data2={data2!r}")

    if status == BROWSE_STATUS and data1 == BROWSE_CONTROL:
        if data2 == 1:
            return {"intent": "BROWSE", "detents": 1}
        if data2 == 127:
            return {"intent": "BROWSE", "detents": -1}
        return None

    if status == LOAD_LEFT_STATUS and data1 == LOAD_LEFT_NOTE:
        if data2 == 0:
            return None  # release; load fires on press only
        return {"intent": "LOAD", "side": "left"}

    if status == LOAD_RIGHT_STATUS and data1 == LOAD_RIGHT_NOTE:
        if data2 == 0:
            return None
        return {"intent": "LOAD", "side": "right"}

    if status == BACK_STATUS and data1 == BACK_NOTE:
        if data2 == 0:
            return None
        return {"intent": "BACK"}

    if status == VIEW_STATUS and data1 == VIEW_NOTE:
        if data2 == 0:
            return None
        return {"intent": "VIEW"}

    if status == LAYER_LEFT_STATUS and data1 == LAYER_LEFT_NOTE:
        if data2 == 0:
            return None  # release; toggle fires on press only
        return {"intent": "LAYER_TOGGLE", "side": "left"}

    if status == LAYER_RIGHT_STATUS and data1 == LAYER_RIGHT_NOTE:
        if data2 == 0:
            return None
        return {"intent": "LAYER_TOGGLE", "side": "right"}

    return None


class BrowserRouter:
    """Pure translation from a decoded intent (+ known Mixxx focus state and
    deck-layer state) to the exact Mixxx engine control writes the controller
    script should issue.

    Carries no I/O and creates no hidden per-deck cursor: ``DeckLayerState``
    tracks only which physical deck each side currently targets for Load
    (telemetry the plan requires), never a second browser selection. The one
    shared Browser selection is Mixxx's own, already bridged externally by
    B1; this router never invents a second one.
    """

    @staticmethod
    def route_browse(detents: int) -> tuple[MixxxCommand, ...]:
        if detents not in (1, -1):
            raise ValueError(f"Invalid detents: {detents!r}")
        return (MixxxCommand(group="[Library]", key="MoveVertical", value=detents),)

    @staticmethod
    def route_view() -> tuple[MixxxCommand, ...]:
        return (
            MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_TRACKS_TABLE),
        )

    @staticmethod
    def route_back(focused_widget: int) -> tuple[MixxxCommand, ...]:
        if focused_widget == FOCUS_TRACKS_TABLE:
            # Back from tracks returns focus to the SAME node in the tree
            # (sidebar selection is never touched here).
            return (
                MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_SIDEBAR),
            )
        if focused_widget == FOCUS_SIDEBAR:
            # Already in the tree: ask Mixxx's native QTreeView Key_Left
            # behavior to collapse/select-parent. Naturally no-ops at root.
            return (MixxxCommand(group="[Library]", key="MoveLeft", value=1),)
        # Searchbar, ContextMenu, Dialog, Unknown, or None (e.g. the
        # performance view has focus and this is the first browser event):
        # bring focus into the tree as the safe baseline.
        return (MixxxCommand(group="[Library]", key="focused_widget", value=FOCUS_SIDEBAR),)

    @staticmethod
    def toggle_layer(side: str, layers: DeckLayerState) -> DeckLayerState:
        """Flip one side's target deck between its two valid decks.

        Not a Mixxx engine command -- this is purely local state (which
        physical deck each side's Browse knob currently targets for Load),
        per the plan's "deck selection changes the target, not the
        highlighted track" and single-writer-architecture rules. The
        controller script calls this directly from the layer-select button
        handler; it is never routed through ``route_intent``, which only
        ever returns real Mixxx control writes.
        """
        if side == "left":
            return layers.with_layer("left", 3 if layers.left == 1 else 1)
        if side == "right":
            return layers.with_layer("right", 4 if layers.right == 2 else 2)
        raise ValueError(f"Invalid side: {side!r}")

    @staticmethod
    def route_load(side: str, layers: DeckLayerState) -> tuple[MixxxCommand, ...]:
        if side == "left":
            deck = layers.left
        elif side == "right":
            deck = layers.right
        else:
            raise ValueError(f"Invalid side: {side!r}")
        return (
            MixxxCommand(group=f"[Channel{deck}]", key="LoadSelectedTrack", value=1),
        )

    @classmethod
    def route_intent(
        cls,
        intent: dict[str, Any],
        *,
        focused_widget: int = FOCUS_NONE,
        layers: DeckLayerState = DeckLayerState(),
    ) -> tuple[MixxxCommand, ...]:
        """Route one decoded intent dict (as returned by ``decode_event``)."""
        kind = intent["intent"]
        if kind == "BROWSE":
            return cls.route_browse(intent["detents"])
        if kind == "VIEW":
            return cls.route_view()
        if kind == "BACK":
            return cls.route_back(focused_widget)
        if kind == "LOAD":
            return cls.route_load(intent["side"], layers)
        raise ValueError(f"Unhandled intent: {intent!r}")


def parse_raw_bytes(raw_bytes: str) -> tuple[int, int, int]:
    """Parse a D1 evidence-file ``raw_bytes`` string like ``"B6 40 01"``."""
    parts = raw_bytes.strip().split()
    if len(parts) != 3:
        raise ValueError(f"Invalid raw_bytes: {raw_bytes!r}")
    status, data1, data2 = (int(p, 16) for p in parts)
    return status, data1, data2
