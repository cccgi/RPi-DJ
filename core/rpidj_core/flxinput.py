"""FLX-10 browse controls -> rpi-dj-core (phase 5).

Reads the FLX-10's ALSA sequencer port next to Mixxx (the sequencer fans out to several readers; proven live on
2026-10-01 by portrait_browser.py, whose parser this is) by running `aseqdump` and parsing its text. The Mixxx mapping
no longer binds these controls (they would move Mixxx's library selection, which core's patch-free loader owns).

MIDI identities (evidence/flx10-browser-capture.json, D1 live capture; aseqdump channels are 0-based):
  Browse rotate (both knobs)  CC   ch 6 #64  value 1 = CW (down), 127 = CCW (up)
  Left knob press  = LOAD L   Note ch 6 #70  (0x96 0x46)
  Right knob press = LOAD R   Note ch 6 #71  (0x96 0x47)
  BACK                        Note ch 6 #101 (0x96 0x65)
  VIEW                        Note ch 6 #122 (0x96 0x7A)
  Deck layer toggle left/right Note ch 2/3 #114 (0x92/0x93 0x72) -- flips 1<->3 / 2<->4
  SHIFT + jog platter turn    CC   ch 0..3 #31 (0xB0..0xB3 0x1F), 64 +- n = relative ticks -> jog screen ZOOM
                              (the Mixxx mapping ignores 0x1F since 2026-12-08: the user doesn't scratch/bend with SHIFT)
  SHIFT + PAGE <  / PAGE >    Note ch 0..3 -- the note depends on the pad mode (official MIDI list p.6):
                              PAGE< 0x01..0x08, PAGE> 0x09,0x7A..0x7F,0x00 -> jog screen display mode prev/next
  BEAT FX section (ch 4 = MIDI channel 5, official MIDI list p.3; the Mixxx mapping does not bind ch 5):
    FX select (detented)      Note 0x20..0x2D = LOW CUT ECHO, ECHO, MT DELAY, SPIRAL, REVERB, TRANS, ENIGMA JET,
                              FLANGER, PHASER, STRETCH, SLIP ROLL, ROLL, MOBIUS SAW, MOBIUS TRI
    CH select (detented)      Note 0x10..0x16 = CH1, CH2, CH3, CH4, MASTER, MIC, SAMPLER
    LEVEL/DEPTH               CC 0x02 (MSB) / 0x22 (LSB)
    ON/OFF  0x47 (SHIFT 0x43 = release)   BEAT< 0x4A (SHIFT 0x66 = AUTO)   BEAT> 0x4B (SHIFT 0x6B = TAP)
"""
from __future__ import annotations

import re
import subprocess
import threading
import time
from typing import Callable, Optional

CC_LINE = re.compile(r"Control change\s+(\d+),\s*controller\s+(\d+),\s*value\s+(\d+)")
NOTE_ON = re.compile(r"Note on\s+(\d+),\s*note\s+(\d+),\s*velocity\s+(\d+)")
NOTE_OFF = re.compile(r"Note off\s+(\d+),\s*note\s+(\d+)")
# BEAT FX ON/OFF as the hardware really sends it (MIDI capture 2026-12-09 00:07, NOT the list's 0x47): ch5 note 70
# (0x46) is a STATE, Note on = effect on, Note off = effect off. The FLX-10 keeps the toggle itself.
FX_ONOFF = 0x46


PAGE_PREV = {0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08}           # SHIFT + PAGE <, one note per pad mode
PAGE_NEXT = {0x09, 0x7A, 0x7B, 0x7C, 0x7D, 0x7E, 0x7F, 0x00}           # SHIFT + PAGE >
FX_CH = {0x10: "1", 0x11: "2", 0x12: "3", 0x13: "4", 0x14: "M", 0x15: "MIC", 0x16: "SP"}
FX_BTN = {0x47: ("fx_on",), 0x43: ("fx_release",), 0x4A: ("fx_beat", -1), 0x4B: ("fx_beat", 1),
          0x66: ("fx_auto",), 0x6B: ("fx_tap",)}
# deck-channel buttons that core owns (rekordbox csv names): MEMORY CUE CALL < / >, MEMORY (SHIFT+CALL <), DELETE
# (SHIFT+CALL >), MIX POINT SELECT < / >, EXIT (SHIFT+SELECT <), DECK (SHIFT+SELECT >), LINK, SILENT (SHIFT+LINK)
DECK_BTN = {0x51: ("cue_call", -1), 0x53: ("cue_call", 1), 0x3D: ("memory", None), 0x3E: ("memory_delete", None),
            0x59: ("mp_select", -1), 0x5A: ("mp_select", 1), 0x49: ("mp_exit", None), 0x42: ("mp_deck", None),
            0x4A: ("mp_link", None), 0x43: ("mp_silent", None)}
_fx_msb = [64]                                                        # LEVEL/DEPTH 14-bit: last MSB


def parse(line: str):
    """One aseqdump line -> event tuple or None."""
    m = CC_LINE.search(line)
    if m:
        ch, cc, v = (int(g) for g in m.groups())
        if cc == 31 and ch in (0, 1, 2, 3) and v != 64:
            return ("zoom", ch + 1, v - 64)        # deck number, signed ticks (CW = zoom in)
        if ch == 4 and cc == 0x02:                 # Beat FX LEVEL/DEPTH MSB (LSB follows)
            _fx_msb[0] = v
            return ("fx_level", v / 127.0)
        if ch == 4 and cc == 0x22:
            return ("fx_level", min(1.0, ((_fx_msb[0] << 7) | v) / 16383.0))
        if ch == 6 and cc == 64:
            if 1 <= v <= 63:
                return ("browse", v)
            if 65 <= v <= 127:
                return ("browse", v - 128)
        return None
    m = NOTE_OFF.search(line)
    if m:
        ch, note = (int(g) for g in m.groups())
        return ("fx_state", False) if ch == 4 and note == FX_ONOFF else None
    m = NOTE_ON.search(line)
    if m:
        ch, note, vel = (int(g) for g in m.groups())
        if ch == 4 and note == FX_ONOFF:
            return ("fx_state", vel > 0)
        if vel == 0:
            return None
        if ch == 6:
            # rekordbox DDJ-FLX10.midi.csv: ForwardAndLoad = 0x46..0x49 for decks 1..4 (0x48/0x49 = LOAD while the
            # side is on deck 3/4), Area 0x66 (SHIFT+BACK), AddToTagList 0x67 (VIEW long press), RelatedTracks 0x68
            # (SHIFT+VIEW), SOUND COLOR FX 1..6 = 0x00..0x05 (SHIFT 0x08..0x0D)
            if note <= 0x05 or 0x08 <= note <= 0x0D:
                return ("cfx", (note & 0x07) + 1)
            return {70: ("load", "L"), 71: ("load", "R"), 72: ("load_deck", 3), 73: ("load_deck", 4),
                    101: ("back",), 122: ("view",), 0x66: ("area",), 0x67: ("tag",), 0x68: ("related",)}.get(note)
        if ch in (0, 1, 2, 3) and note in DECK_BTN:
            return ("deckbtn", ch + 1) + DECK_BTN[note]
        if note == 0x3C and ch in (0, 1, 2, 3):
            # DECK SELECT is switched inside the FLX-10; it then reports the absolute state (MIDI list p2):
            # 9n 3C 7F = "deck n+1 control On". Follow that instead of toggling our own copy on 9x 72.
            return ("deck_on", ch + 1)
        if ch in (0, 1, 2, 3) and note in PAGE_PREV:
            return ("jogmode", ch + 1, -1)
        if ch in (0, 1, 2, 3) and note in PAGE_NEXT:
            return ("jogmode", ch + 1, 1)
        if ch == 4:
            if 0x20 <= note <= 0x2D:
                return ("fx_select", note - 0x20)
            if note in FX_CH:
                return ("fx_ch", FX_CH[note])
            return FX_BTN.get(note)
    return None


def find_port() -> Optional[str]:
    """FLX-10's sequencer client:port (the client number changes across replugs)."""
    try:
        out = subprocess.run(["aconnect", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("client ") and "DDJ-FLX10" in s:
            return s.split()[1].rstrip(":") + ":0"
    return None


def subscribed(pid: int) -> Optional[bool]:
    """Is the aseqdump with this pid still subscribed to the FLX-10? None = cannot tell.
    aseqdump does NOT exit when the FLX-10 auto-standbys/unplugs: the kernel drops the subscription and aseqdump
    waits forever on a dead port (seen 2026-12-08 15:23). So the listener has to check the subscription itself."""
    try:
        out = subprocess.run(["aconnect", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    me, flx, block = None, None, None
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("client "):
            cid = s.split()[1].rstrip(":")
            block = "flx" if "DDJ-FLX10" in s else None
            if f"pid={pid}]" in s:
                me = cid
        elif block == "flx" and s.startswith("Connecting To:"):
            flx = s
    if me is None:
        return False
    return flx is not None and re.search(rf"(^|[ ,]){me}:0", flx.split(":", 1)[1]) is not None


class FlxInput(threading.Thread):
    def __init__(self, cb: Callable[[tuple], None]) -> None:
        super().__init__(daemon=True, name="flx-input")
        self.cb = cb
        self.port: Optional[str] = None

    def run(self) -> None:
        while True:
            port = find_port()
            if not port:
                self.port = None
                time.sleep(2)
                continue
            self.port = port
            try:
                p = subprocess.Popen(["aseqdump", "-p", port], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
            except OSError:
                time.sleep(5)
                continue
            threading.Thread(target=self._watchdog, args=(p,), daemon=True, name="flx-watchdog").start()
            try:
                assert p.stdout is not None
                for line in p.stdout:              # ends when the watchdog kills a dead subscription
                    ev = parse(line)
                    if ev:
                        try:
                            self.cb(ev)
                        except Exception as e:     # never let a handler bug kill the listener
                            print("flx-input handler:", e, flush=True)
            finally:
                p.kill()
                p.wait()
            time.sleep(1)

    @staticmethod
    def _watchdog(p: subprocess.Popen) -> None:
        misses = 0
        time.sleep(2)                              # let aseqdump subscribe
        while p.poll() is None:
            ok = subscribed(p.pid)
            misses = misses + 1 if ok is False else 0
            if misses >= 2:                        # dead port: kill -> run() re-finds the FLX-10 and re-subscribes
                print("flx-input: subscription lost, reconnecting", flush=True)
                p.kill()
                return
            time.sleep(2)
