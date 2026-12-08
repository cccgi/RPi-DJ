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
