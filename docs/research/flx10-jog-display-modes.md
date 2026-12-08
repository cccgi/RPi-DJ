# FLX-10 On Jog Display: display modes, zoom, Digital Marker (research, 2026-12-08)

User: "research different jog screen display modes in details in Rekordbox so we can implement similar display
modes, including zooming on the waveform. FLX-10 has dedicated View button, and together with Shift + jog wheels,
it should allow us to use various display modes & vary zooming with the jog wheel. In earlier tests, I saw the 2
spinning hands glitching. Investigate to find why they glitched. If it's difficult or costly to fix, we can remove
those spinning hands for now since I don't scratch at all."

Source: Pioneer DJ DDJ-FLX10 Operating Instructions (DRI1822D, downloads.support.alphatheta.com), pages 11-13, 14,
33-45. Text extracted locally from the official PDF.

## 1. rekordbox: four modes, switched with SHIFT + PAGE (left/right)  (manual p.33)

| Mode | Elements (manual callouts) |
|---|---|
| **Deck Info** (p.33-35) | BPM; Master tempo; Key; Key change amount; Cue/Loop/Hot Cue markers; Playback position; **Cue scope** (markers from 4 bars before to 16 bars after the playhead, plus 4-bar units from the set cue/loop points); Time (remain/elapsed per rekordbox prefs; loop beats while looping); SYNC; Artwork; Deck number; Track Separation status; Tempo range; Playing speed; On Air (white decks 1-2, blue decks 3-4); **Digital Marker**; Waveform (Full/Half and colour per rekordbox Preferences > View > Waveform); MASTER; Cue point |
| **Waveform** (p.36-38) | Same header items, plus **Enlarged waveform (playing deck)** and **Enlarged waveform (deck for mixing)** with "Deck number (deck for mixing)" |
| **Artwork Display** (p.40) | Artwork, SYNC, deck number, On Air, Digital Marker, MASTER, cue point |
| **DJ Logo Display** (p.41) | DJ logo (set in Setting Utility), cue point, SYNC, deck number, On Air, Digital Marker, MASTER |
| Mix Point Link screen (p.39) | shown while MIX POINT SELECT/LINK is used: both playheads, countdown to the next track's start, MPL position, MPL status |
| Pad functions (p.42) | while PAGE is held: pad mode, pad function names/colours, time |

Zoom in rekordbox: **SHIFT + turn rotary selector** "Enlarges or shrinks the enlarged waveform in rekordbox" (p.11)
-> that is the PC screen. The manual does not document a jog-screen zoom for rekordbox.
VIEW button (rekordbox, p.12): press = deck display smaller / browse bigger (PC screen); hold = add/remove Tag
List; SHIFT+press = Related Tracks. Nothing about the jog screen.

## 2. Serato DJ Pro: four modes, SHIFT + PAGE (p.43-45)

Virtual Deck (BPM, playing speed, loop beats, elapsed + remaining time, SYNC, deck number, tempo range, key lock,
key, key change, selected deck, nearest Hot Cue, Digital Marker, playback-position ring), **Waveform** (loop, speed,
selected deck, playback position, **Detailed waveform**, deck number for mixing, SYNC ...), Artwork, DJ Logo.
Zoom: "To enlarge or shrink the detailed waveform, turn the rotary selector while holding the [SHIFT] button" (p.45,
also p.12). VIEW (Serato): changes Serato's screen layout; SHIFT+VIEW changes the panel display (PC screen).

## 3. The "two spinning hands" = Digital Marker (+ the playback-position ring)

"Digital Marker: Shows the current playback position. Rotates during playback, and stops when the deck is paused.
Press the [SHIFT] button twice to switch between display and non-display. The default setting is non-display."
(p.35/37/40/42/44). So hiding them may need no code at all: double-press SHIFT (if the firmware handles it locally
in our Serato-style HID session; to verify on hardware).

## 4. Why they glitch with our jogd (code analysis; to confirm with jogd's new self-audit)

The firmware animates the marker/needle from the xx 27 position fields and is very sensitive to the *sequence*:
1. **Backward steps.** jogd v1 re-anchored to the core's 10 Hz position whenever its estimate ran > 60 ms ahead, and
   snapped to the stale report when no new report came for 300 ms. Each is a small backward jump -> visible twitch.
   This is the main difference from the reference implementation, which is *forward-only*: it re-anchors only
   when the real position passes its extrapolation and snaps back only for a seek (no fresh position for 200 ms)
   or a runaway (> 500 ms ahead). Ours, with a 10 Hz feed and forward-biased re-anchoring, crossed the 60 ms
   threshold often -> frequent backward twitches.
2. (Checked and ruled out) "b21 must follow file time" and "6 ms quantisation" come from older reference notes
   that its final code superseded: final code derives b5..b8, b21 and b22 all from the smoothed WALL time, as v1 did.
Fix (jogd v2): a monotonic slewing clock (PLL): never steps backward unless a real seek (> 0.35 s off); converges by
speeding/slowing <= 8 %; built-in audit (backward steps, max step) in the per-minute stats line.

## 5. What we can implement (and what needs hardware experiments)

- Our jogd drives the Serato-style protocol, so the reachable modes are the **Serato set**. Whether the firmware
  switches Virtual Deck / Waveform / Artwork / Logo **by itself** on SHIFT+PAGE (local) or needs a host packet is
  unknown -> hardware test T-JOG1 (press SHIFT+PAGE with jogd running; watch).
- Zoom: no documented host byte. Options: (a) T-JOG2: check whether SHIFT+browse-knob zoom is firmware-local;
  (b) emulate zoom in jogd by re-uploading the PWV5 at another column rate (fewer columns per second = zoomed
  out) while keeping positions consistent; needs a hardware test because the firmware's entry-to-time mapping
  (xx 35 count vs duration) is not documented.
- Controls the user asked for: VIEW = cycle jog display modes; SHIFT + jog turn = zoom (user doesn't scratch).
  The core already reads FLX-10 MIDI (flxinput) -> it can own these, publish `jog_view` / `jog_zoom` in its state,
  and jogd follows. The Mixxx mapping must then ignore VIEW / SHIFT+jog.

## 6. Update 2026-12-08 (evening): user corrections and new findings

**Controls (corrected by the user):** VIEW (96 7A) belongs to the *browser* (now cycles the HDMI browser layout).
Jog screen modes are **SHIFT + PAGE ◀/▶** in the pad section (MIDI list: SHIFT+PAGE◀ = 9n 0x01-0x08, SHIFT+PAGE▶ =
9n 0x09, 0x7A-0x7F, 0x00; the note depends on the pad mode). Core `flxinput` turns these into
`("jogmode", deck, ±1)`, and the core keeps a per-deck mode (`state.jog.mode = {"1": ..}`).

**The glitching hands: the most likely root cause found.** The official MIDI list (p7, "Illumination Control")
documents the Digital Marker as a *MIDI* output: `BF 10-13 / 30-33` (decks 1-4, MSB/LSB) = **0-359 degrees**.
Our Mixxx mapping (`track_marker`) sent `playposition x 359`, i.e. *track progress*: about 1 degree per second.
At the same time the firmware spins the marker like a platter from our HID xx27 clock. Every MIDI update snapped the
hands to the track-progress angle, then the firmware spun them on: a consistent twitch, which no xx27 clock fix
could remove (the jogd v2 clock audit was already clean). Fix: `USER_CONFIG.digitalMarker = "off"` (default; the
firmware owns the hands), `"platter"` (33 1/3 rpm angle from elapsed time) or `"track"` (old behaviour).
Backup lever if any twitch remains: the touch screen's MIXER tab "JOG MARKER TEST" switches jogd's xx27 byte set:
A = Serato-matched, B = b22 platter counter 0, C = B + b21 0x80, D = A with Serato's "smoothplay" flags.

**No bars:** jogd sent xx2f as Serato's dense 16 ms pattern, not a beat grid. jogd now has `grid = beats` (the
default): one record per real beat from Mixxx's own grid (`library.beats` protobuf, BeatGrid-2.0 on all 299
analysed tracks; verified intervals = 60/BPM), with the bar phase (record type 03 = bar start) taken from the
analysis downbeat (`downbeat_sec`). MIXER tab "JOG BEAT GRID": BEATS | DENSE | NONE for an A/B test.

**Dual-deck waveform (the "deck for mixing"):** the manual's Serato Waveform mode (p.45-46) shows item 6 "Deck
number (deck for mixing)" and item 13 "Waveform (deck for mixing): displays the waveform of the track on the deck
for mixing". The deck for mixing is chosen with **SHIFT + MIX POINT SELECT ▶** ("Selects another deck displayed on
the Waveform mode screen of the On Jog Display", p.24; MIDI 9n 0x42). What it takes on our side:
1. Every deck's waveform uploaded to the unit: done (jogd uploads each loaded deck under its own deck byte), plus
   each deck's live xx27 position (done). Veezuhz's notes say Serato's dual view *needs* deck 1's data to draw
   deck 2's view, which fits: the firmware draws both from what it already holds.
2. The firmware in its **Waveform mode** (not Virtual Deck). Unknown: whether SHIFT+PAGE switches the firmware
   mode locally while our host session runs, or whether Serato sends a mode packet. Test T-JOG1 (below).
3. If the firmware needs a host packet for the mode or the mixing deck, it was not in the captures we have; the
   next step would be a USB capture of Serato DJ Pro on a PC with the FLX-10 (USBPcap) while pressing SHIFT+PAGE
   and SHIFT+MIX POINT SELECT ▶, then diffing for a new report ID or a changed xx27 byte.

Hardware tests for the user (FLX-10 awake, two tracks loaded, both playing):
- T-JOG1: press SHIFT + PAGE ▶ a few times on deck 1. Does the screen layout change (a second, smaller waveform with
  a deck number appears)? Photo of each step.
- T-JOG2: in that layout, press SHIFT + MIX POINT SELECT ▶. Does the mixing deck number change?
- T-JOG3: hands: still twitching? If yes, try MIXER tab JOG MARKER TEST B, C, D; report which is smooth.
- T-JOG4: bars: are beat/bar ticks visible on the waveform with JOG BEAT GRID = BEATS? Compare DENSE / NONE.

## 7. Hardware result 2026-12-08 23:30
SHIFT+PAGE did nothing visible; deck 1 showed the dual (own + mixing deck) waveform, deck 2 only play/remaining
time. The display layout is not a MIDI function (the official list's ch16 section has no mode command) and no
public decode has it, so rekordbox/Serato must set it over HID. Next: capture rekordbox <-> FLX-10 USB traffic on
the PC while pressing SHIFT+PAGE on each deck and SHIFT twice, then diff for the mode command.
Hands: likely cause = b21/b22 period mismatch (128 vs 123.2 ticks); hands frozen by default (variant C), carry
variant E to test.
