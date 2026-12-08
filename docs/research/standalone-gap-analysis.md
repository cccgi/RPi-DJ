# Pioneer Standalone vs DDJ-FLX10: Control Gap Analysis

**Date:** 2026-12-07 · **Status:** research complete, layout is a proposal (not built)
**Purpose:** decide which standalone-unit functions the FLX-10 lacks, and which of
those go on the 7" touchscreen (800x480) of our custom UI. Mixxx UI is no longer used.

## 1. Sources and how far to trust them

| Source | Used for | Caveat |
|---|---|---|
| VirtualDJ DDJ-FLX10 layout pages (decks, mixer, pads) | FLX-10 physical control inventory | Describes VirtualDJ's mapping of each control; the physical controls are what matter here |
| VirtualDJ CDJ-3000X controls page | CDJ-3000X physical button inventory | Several buttons are "no function in CONTROL MODE"; that means unmapped in VDJ, not absent |
| AlphaTheta XDJ-AZ product page (fw 1.30, Apr 2026) + Digital DJ Tips XDJ-AZ review | XDJ-AZ touchscreen and hardware | Product page does not list every deck button |
| Digital DJ Tips XDJ-AZ vs Opus Quad (Oct 2024) | Opus Quad differences | Dated; few control details |
| Pioneer CDJ-3000 pages, reviews, manual TOC | CDJ-3000 touchscreen features | Manual body not read |
| Pioneer / DJ TechTools XDJ-RX3 pages | Playlist Bank, Touch Preview, 12-track list | Track Filter / keyboard not confirmed for RX3 |

Items marked **(unconfirmed)** are from general product knowledge and were not verified in these sources.

## 2. What the FLX-10 already has (no touchscreen needed)

Per deck: Play/Pause, Cue, Beat Jump ◀▶ (4 beats, Shift = 16), Deck Select 1/3 · 2/4,
Slip Reverse (Shift = reverse latch), Loop In / Loop Out (halve/double in loop),
4-Beat Loop (Shift = Reloop), Active Part (Drums/Vocal/Inst stems), Cue Call ◀▶,
Mix Point Link (Select ◀▶ + Link), Quantize, Slip (Shift = jog mode), Jog Feel knob,
jog wheel with on-jog display, Tempo fader, Beat Sync (Shift = set Master),
Tempo Reset (Shift = tempo range 6/10/16/100), Key Sync (Shift = key lock / Master Tempo),
8 RGB pads with 8 modes (Hot Cue, Pad FX, Beat Jump, Sampler, Keyboard/Key cue,
Loop Roll, Beat Loop, Slicer) + Page ◀▶.

Mixer: 4 ch volume, 3-band EQ, Trim, Color FX knob, PFL, source selectors,
crossfader + assign, master/booth level, master VU, mic 1/2 controls,
sampler volume/PFL, headphone mix/level.
Beat FX: On, Level/Depth, Assign, Select, Beat ◀▶, Part Select (stems), its own LCD.
Browser: Browse encoder (x2, same MIDI), Back, View; pressing the knob = Load.

**Conclusion:** transport, loops, pads, FX and mixing are fully covered by hardware.
The FLX-10's gaps are almost all things a laptop screen normally does.

## 3. The gap: standalone functions the FLX-10 lacks

Priority: **P1** = needed to play a gig without a laptop; **P2** = standalone-class
convenience; **P3** = nice to have / later.

### A. Library and track selection (largest gap)

| Function | Found on | FLX-10 | Priority | Where |
|---|---|---|---|---|
| Source select (Internal / USB / SMB share) | CDJ-3000X SOURCE, XDJ-AZ | none | P1 | Touch |
| Search with on-screen keyboard | CDJ-3000 touch, CDJ-3000X SEARCH | none | P1 | Touch (keyboard) → results on HDMI |
| Track Filter (BPM range, key-compatible, tags) | CDJ-3000 / 3000X TRACK FILTER | none | P1 | Touch |
| Playlist / Playlist Bank (4 pinned playlists) | XDJ-RX3, XDJ-AZ, CDJ-3000X PLAYLIST | none | P1 | Touch |
| Touch Preview (audition a list track without loading) | CDJ-3000, XDJ-RX3, XDJ-AZ | none | P2 | Touch (needs headphone cue routing) |
| Tag List add / view (prep crate during set) | CDJ-3000X TAG TRACK, TAG LIST | Shift+Back (software-defined) | P2 | Touch |
| Sort (BPM / key / title / artist) | RX3, CDJ-3000 | none | P2 | Touch |
| History (played tracks) | standalones (unconfirmed) | none | P3 | Touch |
| Track Search ◀◀ ▶▶ (prev/next track in list) | CDJ-3000X | none | P3 | Touch |

### B. Deck information (FLX-10 relies on software to render)

| Function | Found on | FLX-10 | Priority | Where |
|---|---|---|---|---|
| Overview waveform + needle search | CDJ-3000 / XDJ-AZ screens | jog display (software-driven) | P1 | Touch |
| Touch Cue (hear another part of the playing track) | CDJ-3000, XDJ-AZ | none | P2 | Touch |
| BPM, key, elapsed/remaining time, ON AIR | all standalones | jog display (software-driven) | P1 | Touch + HDMI |
| Time mode (elapsed ↔ remaining) | standalones (unconfirmed) | none | P2 | Touch (tap the time) |
| Phrase display | XDJ-AZ | none | P3 | HDMI |
| Eject / Load Lock | XDJ-AZ, CDJ-3000X | none | P1 (Load Lock protects live deck) | Touch |
| 2-deck / 4-deck view toggle | XDJ-AZ | none | P2 | Touch |

**Risk:** the FLX-10's on-jog displays are drawn by rekordbox/Serato over USB.
Whether our own engine can drive them is unknown. Until proven, the touchscreen
must show all deck info itself.

### C. Cues, loops, beat jump

| Function | Found on | FLX-10 | Priority | Where |
|---|---|---|---|---|
| Memory cue save / delete | CDJ-3000X MEMORY / DELETE | Cue Call only | P1 | Touch |
| Beat Jump size select (1/2…64) | CDJ-3000 / 3000X (Shift+jump) | fixed 4 / 16 | P2 | Touch |
| 8-beat auto loop | CDJ-3000X LOOP 8, XDJ-AZ | via pad Beat Loop mode | P3 | Pads cover it |
| Hot cue bank / Hot Cue A–H | CDJ-3000 | 8 hot cues on pads | covered | — |
| Gate Cue | XDJ-AZ | none | P3 | Touch |

### D. Beatgrid and tempo

| Function | Found on | FLX-10 | Priority | Where |
|---|---|---|---|---|
| Beatgrid adjust (shift grid, set downbeat, tap BPM) | standalone utility / rekordbox | Shift+Quantize tap (software-defined) | P2 | Touch |
| Tempo range, Master Tempo, Master | CDJ-3000X dedicated buttons | Shift combos exist | P3 | Show state on touch; buttons optional |
| Speed adjust (vinyl brake) | CDJ-3000X SPEED ADJ | none | P3 | Settings |

### E. Mixer settings and system

| Function | Found on | FLX-10 | Priority | Where |
|---|---|---|---|---|
| Crossfader curve, channel fader curve | XDJ-AZ MIXER SETTINGS | none | P2 | Touch settings |
| Utility menu (brightness, auto standby, output, eject/load lock) | CDJ-3000X MENU, XDJ-AZ | none | P1 (minimal) | Touch |
| Shortcut menu | CDJ-3000X SHORTCUT | none | P3 | Touch |
| Power: standby / safe shutdown | all standalones | none | P1 | Touch (hold to confirm) |
| USB safe eject | CDJ-3000X USB STOP | none | P1 | Touch |
| Controller connected / asleep indicator | n/a (built in) | none | P1 | Touch status bar |
| Recording to USB | some standalones (unconfirmed) | none | P3 | Touch |
| Streaming / Pro DJ Link / SonicLink | XDJ-AZ | none | out of scope | — |

## 4. Screen roles

- **7" touchscreen (800x480):** the "standalone brain": deck status, needle search,
  memory cues, library control (source, search, filter, playlist bank), settings, power.
- **HDMI monitor (portrait, 90°):** the big library list and track detail, driven by
  the FLX-10 Browse knobs and by touch actions (search, filter, playlist bank).
- **FLX-10:** everything it already does physically, unchanged.

## 5. Proposed touchscreen layout (800x480)

Touch targets at least 56 px (≈11 mm on this panel). A tab bar at the bottom; DECKS is the home screen.

```
┌────────────────────────────────────────────────────────────────────────────┐
│ ● FLX-10   SRC: USB-1 ▾        22:14         REC ○      ⏻                  │ 40px status
├─────────────────────────────────────┬──────────────────────────────────────┤
│ DECK 1 ▸ON AIR      128.0 BPM  8A   │ DECK 2            126.0 BPM  9A      │
│ Artist – Title                      │ Artist – Title                       │
│ ▁▂▅▇▅▃▂▅▇█▇▅▂▁▂▅▇▅▃▂▁  [needle]    │ ▁▂▃▅▇▅▃▂▁▂▃▅▇█▇▅▃▂▁▂  [needle]      │ overview waveform
│ -02:41 (tap: elapsed)   ±10  MT     │ -04:12                  ±6   MT      │
│ [MEMORY][DELETE][JUMP 8 ▾][🔒LOAD]   │ [MEMORY][DELETE][JUMP 8 ▾][🔒LOAD]    │ 56px buttons
├─────────────────────────────────────┴──────────────────────────────────────┤
│  DECKS  │  BROWSE  │  CUE/GRID  │  MIXER  │  SYSTEM                         │ 56px tabs
└────────────────────────────────────────────────────────────────────────────┘
```

The deck halves follow the FLX-10 deck layer (1/3 left, 2/4 right), switched by the
existing Deck Select buttons. A 2/4-deck toggle on the DECKS tab shows all four compactly.

**Other tabs:**
- **BROWSE:** source chips · Playlist Bank (4 large buttons) · SEARCH (full-screen
  keyboard, results on HDMI) · FILTER (BPM ±%, key-compatible, tag) · SORT · TAG+ · TAG LIST · HISTORY.
- **CUE/GRID:** memory cue list per deck (tap to jump, × to delete) · grid shift ◀▶ ·
  set downbeat · tap BPM · Gate Cue.
- **MIXER:** crossfader curve · channel fader curve · mic/talk-over settings · Beat FX
  readout · recording.
- **SYSTEM:** load lock · auto-standby · brightness · USB eject · display layout ·
  controller info · standby · shutdown (hold 2 s).

## 6. Open questions for the next step

1. **Audio engine under the new UI**: keep Mixxx running headless/hidden as the engine
   and drive it from our UI, or switch engines? This decides how deck data
   (waveforms, cues, BPM/key) reaches the touchscreen.
2. **FLX-10 on-jog displays**: can our stack drive them at all? Needs a USB/HID investigation.
3. **Library metadata source**: rekordbox-exported USBs (`export.pdb`), our own analysis,
   or both? Track Filter and key-compatible filtering need BPM/key per track.
4. **Touch Preview** needs a separate headphone preview player routed to the FLX-10's
   headphone channels (3/4) without disturbing master output.

## 7. Sources

- https://virtualdj.com/manuals/hardware/pioneer/ddjflx10/layout/decks.html
- https://virtualdj.com/manuals/hardware/pioneer/ddjflx10/layout/mixer.html
- https://virtualdj.com/manuals/hardware/pioneer/ddjflx10/layout/pads.html
- https://virtualdj.com/manuals/hardware/alphatheta/cdj3000x/controls.html
- https://alphatheta.com/en/product/all-in-one-dj-systems/xdj-az/
- https://www.digitaldjtips.com/reviews/alphatheta-xdj-az-standalone-dj-system/
- https://www.digitaldjtips.com/xdj-az-vs-opus-quad/
- https://www.digitaldjtips.com/reviews/pioneer-dj-ddj-flx10/
- https://www.pioneerdj.com/en-us/product/player/cdj-3000/overview/
- https://www.fullcompass.com/common/files/87303-CDJ3000UserManual.pdf
- https://djtechtools.com/2021/11/09/pioneer-djs-new-xdj-rx3-is-here-bigger-screen-features-to-browse-faster-beat-fx-bank-more/
- https://www.pioneerdj.com/en-au/news/2023/ddj-flx10-4-channel-dj-performance-controller-for-multiple-dj-applications/
