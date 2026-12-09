"""FLX-10 SOUND COLOR FX buttons -> the chosen effect in every channel's QuickEffect chain, slot 2.

rekordbox's DDJ-FLX10.midi.csv (docs/research/rekordbox-flx10-re.md): CFX1..6 = SPACE, DUB ECHO, CRUSH, PITCH, NOISE,
FILTER on ch7 notes 0x00..0x05 (SHIFT 0x08..0x0D); one choice for all four channels; the CFX knobs are CC B6 17..1A
(+ LSB 37..3A). The Mixxx mapping (DDJFLX10.cfxSelect / cfxKnob) keeps the same choice and drives the knob: FILTER
(or none) -> the QuickEffect super knob (Mixxx Filter, as before); any other CFX -> super knob centred and
[QuickEffectRack1_[ChannelN]_Effect2] meta = distance of the knob from centre (Pro Club FX links meta -> level).
This module only LOADS the effect into slot 2 (the script cannot map an effect id to a list index).

Audio never depends on this: if core is down the knob still filters; a CFX button then does nothing.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional, Sequence

NAMES = ("SPACE", "DUB ECHO", "CRUSH", "PITCH", "NOISE", "FILTER")
# candidates per CFX, first one present in Mixxx's VISIBLE effect list wins
CANDIDATES: Sequence[Sequence[str]] = (
    ("urn:proclub:fx:reverb", "org.mixxx.effects.reverb"),
    ("urn:proclub:fx:echo", "org.mixxx.effects.echo"),
    ("org.mixxx.effects.bitcrusher", "urn:proclub:fx:crush_echo"),
    ("urn:proclub:fx:pitch", "org.mixxx.effects.pitchshift"),
    ("urn:proclub:fx:noise", "org.mixxx.effects.whitenoise"),
    (),
)


def slot(ch: int) -> str:
    return f"[QuickEffectRack1_[Channel{ch}]_Effect2]"


class ColorFx:
    def __init__(self, link: Any, effect_index: Callable[[str], Optional[int]], say: Callable[[str], None]) -> None:
        self.link, self.effect_index, self.say = link, effect_index, say
        self.cfx = 6                       # 6 = FILTER (the knob's QuickEffect filter); same toggle rule as the script
        self._lock = threading.Lock()

    def press(self, k: int) -> None:
        """CFX button k (1..6). Same rule as DDJFLX10.cfxSelect: the lit one again = back to FILTER."""
        if not 1 <= k <= 6:
            return
        self.cfx = 6 if self.cfx == k else k
        threading.Thread(target=self._load, args=(self.cfx,), name="colorfx", daemon=True).start()

    def _load(self, k: int) -> None:
        with self._lock:
            off = [(slot(ch), "enabled", 0.0) for ch in range(1, 5)]
            if k == 6:
                self.link.set(off)
                self.say("COLOR FX: FILTER")
                return
            ix = next((i for i in (self.effect_index(e) for e in CANDIDATES[k - 1]) if i), None)
            if ix is None:
                self.say(f"COLOR FX {NAMES[k - 1]}: effect not installed")
                return
            sets = []
            for ch in range(1, 5):
                sets += [(slot(ch), "enabled", 0.0), (slot(ch), "loaded_effect", float(ix))]
            self.link.set(sets)
            time.sleep(0.15)
            r = self.link.get([(slot(ch), "loaded_effect") for ch in range(1, 5)], timeout=0.5)
            ok = all(r.get((slot(ch), "loaded_effect")) == ix for ch in range(1, 5))
            # Mixxx re-enables a slot after loading; the script's knob handler owns 'enabled' (off at centre)
            self.link.set(off)
            self.say(f"COLOR FX: {NAMES[k - 1]}" + ("" if ok else " (load not confirmed)"))
