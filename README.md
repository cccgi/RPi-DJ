# RPi-DJ

**A standalone DJ system on a Raspberry Pi 5 (2 GB) for the Pioneer DJ DDJ-FLX10: no laptop, no rekordbox.**

Plug the FLX-10 into the Pi, switch it on, and play. The Pi runs a custom touch-screen UI with a big HDMI
library browser, uses per-track analysis (BPM, key, energy, song sections), mixes on its own with Automix 2.0,
plays stem files, and draws real scrolling waveforms on the FLX-10's jog screens.

![Touch screen: decks](docs/img/touch_decks.png)

> Status (December 2026): runs daily on the author's setup. It is a personal project, built for one controller
> (DDJ-FLX10, firmware 1.14) and one board (Raspberry Pi 5, 2 GB). Expect to adapt it for anything else.

---

## Contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [FLX-10 jog screens](#flx-10-jog-screens)
- [How it works](#how-it-works)
- [Automix 2.0 and stems](#automix-20-and-stems)
- [Hardware](#hardware)
- [Repository layout](#repository-layout)
- [Installing](#installing)
- [Status and known limits](#status-and-known-limits)
- [Research documents](#research-documents)
- [Credits](#credits)

## What it does

| Area | Features |
|---|---|
| **Decks** | 2 or 4 decks; colour waveforms with a Song Map (intro / drop / breakdown / outro) and phrase counter; elapsed or remaining time; tempo range; key lock; memory cues; beat jump. |
| **Load Lock** | Three states per deck: **LOAD LOCK** (no load over a deck that is playing on air), **LOCKED** (no loads at all) and **UNLOCKED** (load anytime). |
| **Browser** | 296+ tracks on the touch screen and on a 1080p HDMI screen (landscape or portrait). Sort and search; BPM ±6 % and harmonic key-match filters; history; tag list; headphone preview. The FLX-10's browse knob, LOAD and BACK buttons drive it; **VIEW** cycles the HDMI browser layout (list + track detail · wide list · compact list). |
| **Track analysis** | Analysed ahead of time on a PC GPU (PulseCrate / TrackSense: BPM, beatgrid, Camelot key, energy 1–10, sections, stem activity). The Pi has its own stem-free analyser for when no PC is around. |
| **Automix 2.0** | One button. Picks the next track (Smart Match: key, BPM, energy, not recently played), loads it, finds the mix point by phrase and section, and blends with channel volume and EQ plus an echo-out. |
| **Mix Point Link** | Choose a section on each deck and LINK them; the mix starts at the right phrase. |
| **Stems** | Mixxx 2.6 engine with NI `.stem.mp4` support (drums / bass / melody / vocals), with per-stem volume and mute. |
| **FX** | The FLX-10's Color FX, and its **Beat FX** section mapped to *Pro Club FX* (a 36-effect LV2 pack built for the Pi's ARM64 CPU): effect selector, channel selector, BEAT ◀▶, LEVEL/DEPTH and ON/OFF, synced to the routed deck's BPM. |
| **Jog screens** | Real track waveforms on both FLX-10 jog displays, with time, BPM and Camelot key. **SHIFT + PAGE ◀▶** switches that deck's screen mode; **SHIFT + jog** zooms. |
| **Reliability** | Audio never depends on the UI. The UI, the core, the jog-screen service and the audio engine are separate processes, and each restarts on its own if it fails. |

## Screenshots

All screenshots were taken on the Pi (800×480 touch screen, 1920×1080 HDMI).

| Decks (2-deck view) | Decks (4-deck view) |
|---|---|
| ![2 decks](docs/img/touch_decks.png) | ![4 decks](docs/img/touch_four.png) |
| **Browse**: search, BPM/key filters, sort, tag, preview, load | **Cue**: hot cue pads, memory cues, beatgrid tools |
| ![Browse](docs/img/touch_browse.png) | ![Cue](docs/img/touch_cue.png) |
| **Mixer**: crossfader curve, talk-over, recording, preview | **System**: Load Lock, HDMI screen and rotation, audio buffer, power |
| ![Mixer](docs/img/touch_mixer.png) | ![System](docs/img/touch_system.png) |

### HDMI library browser

The second screen shows the library with the selected track's waveform, Song Map and section list. It follows the
FLX-10's browse knob. The **System** tab switches it between landscape and portrait (for a monitor turned on its
side), or hands the screen to Mixxx.

![HDMI browser, landscape](docs/img/hdmi_browser.png)

<img src="docs/img/hdmi_portrait.png" alt="HDMI browser, portrait" width="360">

## Beat FX (FLX-10 effects section)

| Control | What it does |
|---|---|
| **Beat FX selector** | Picks the effect: LOW CUT ECHO, ECHO, MT DELAY, SPIRAL, REVERB, TRANS, ENIGMA JET, FLANGER, PHASER, STRETCH, SLIP ROLL, ROLL, MOBIUS SAW, MOBIUS TRI (each one a Pro Club FX plugin) |
| **CH selector** | Routes it: CH 1–4, MASTER or SAMPLER (MIC uses the FLX-10's own on-board effect) |
| **BEAT ◀ / ▶** | Beat length 1/16 … 16; the effect follows the routed deck's BPM (MASTER: the sync leader or the deck on air) |
| **LEVEL / DEPTH** | Wet/dry and depth |
| **ON / OFF** | Effect on/off (lit while on); **SHIFT + ON/OFF** = release FX |

The selection is saved and restored after a restart. The **Mixer** tab on the touch screen shows the current Beat FX.

## FLX-10 jog screens

The FLX-10 draws its jog screens itself; the host only uploads data. A small service, `rpi-dj-jogd`, does this
over the controller's screen interface (HID interface 5): a colour waveform (PWV5 columns built from Mixxx's
analysis), cover art, the beatgrid, and a 200 Hz playhead. It never touches the audio path.

| Control | What it does |
|---|---|
| **SHIFT + PAGE ◀ / ▶** (pad section) | That deck's jog screen mode: **WAVEFORM + LOGO** or **WAVEFORM + COVER ART** (the track's embedded artwork) |
| **SHIFT + turn the jog wheel** | Zoom that deck's jog waveform: 0.5× · 0.75× · 1× · 1.25× · 1.5× |
| **SHIFT twice** | Show/hide the rotating Digital Marker (an FLX-10 firmware feature) |
| **SHIFT + MIX POINT SELECT ▶** | In the firmware's Waveform mode: choose the other deck shown for mixing (being tested) |

Zoom works by changing how many waveform columns stand for one second of music, then re-uploading the waveform
about 0.6 s after you stop turning. The screen always shows the same number of columns, so fewer columns per
second shows more of the track:

![Jog zoom levels](docs/img/jog_zoom_levels.png)

*(A rendering of the data jogd sends. Photos of the real screens will follow.)*

**How the glitching rotating markers were fixed.** The first version re-synchronised its playhead clock
*backwards* whenever it ran slightly ahead of the 10 Hz position feed. That happened about 1.5 times a second,
and every backward step made the markers twitch. jogd now runs a phase-locked clock that only speeds up or
slows down (by at most 8 %) and steps only on a real seek. Details:
[docs/research/flx10-jog-display-modes.md](docs/research/flx10-jog-display-modes.md).

## How it works

```
 DDJ-FLX10 ──USB──┬─ audio + MIDI ──► Mixxx 2.6 (hidden audio engine, never shown)
                  │                     ▲  FLX-10 mapping (controllers/flx10) + RPi-DJ Bridge mapping
                  │                     │  virtual MIDI (snd-virmidi)
                  │                  rpi-dj-core (Python, asyncio) ◄── PulseCrate / TrackSense library
                  │                     │  library · browser · loader · Load Lock · Automix 2.0 · Mix Point Link
                  │                     │  unix socket /run/rpi-dj/ui.sock (JSON lines, state at 10 Hz)
                  │          ┌──────────┴──────────┐
                  │     rpi-dj-ui (PyQt6)        rpi-dj-jogd
                  │     touch 800x480 + HDMI     jog screens
                  └─ HID interface 5 ◄───────────┘
```

- **Mixxx is the audio engine only.** Its window is never shown. One small patch makes it start silently when
  the FLX-10 is off, instead of showing a sound-device dialog ([patches/mixxx](patches/mixxx)).
- **rpi-dj-core** owns everything else. It reads and sets Mixxx's controls through the Bridge mapping, loads
  tracks by steering Mixxx's own library view, reads the FLX-10's browse controls next to Mixxx (ALSA
  sequencer), and publishes one state snapshot that the UI and jogd follow.
- **rpi-dj-ui** is a PyQt6 app on Sway (Wayland). If it crashes, the music keeps playing and a supervisor
  restarts it.
- **Track analysis** comes from PulseCrate on a PC with an RTX 3090 (sections, per-bar stem activity, energy).
  `tools/deploy_library.py` turns its database into the Pi's `library.json`.

## Automix 2.0 and stems

Automix keeps going until you stop it: it picks the next track, loads it on the free deck, plans the transition
and runs it. Planning follows the TrackSense sections and Phrase Sync, so mixes start on phrase boundaries. It
automates channel volume, a 3-band EQ bass swap and an echo-out on a dedicated effect unit. It never moves the
crossfader, because the hardware fader would fight it.

Mixxx 2.6 plays NI **`.stem.mp4`** files: 5 audio streams (the full mix, then drums, bass, melody and vocals).
[`tools/make_stem_mp4.py`](tools/make_stem_mp4.py) packs a track and its four GPU-separated stems into that
format. On stem decks, Automix can use the Neural Mix profiles (for example, bring the new track's drums in under
the old vocals). The plan for transitions that never clash is in
[plans/AUTOMIX-NEURAL-REPLAN.md](plans/AUTOMIX-NEURAL-REPLAN.md).

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 5, **2 GB** | Raspberry Pi OS (Debian 13) arm64. Everything is tuned to fit in 2 GB; never run two Mixxx instances. |
| Pioneer DJ **DDJ-FLX10** | Firmware 1.14. USB audio (the only sound card used) + MIDI + jog-screen HID. |
| 7" touch screen, 800×480 | Main UI |
| Any HDMI monitor (optional) | Library browser, landscape or portrait |
| PC with an NVIDIA GPU (optional) | Pre-show analysis and stem separation. The Pi works without it. |

## Repository layout

| Path | What |
|---|---|
| `core/rpidj_core` | rpi-dj-core: engine, library, browser, loader, FLX-10 input, socket server |
| `ui/rpidj_ui` | Touch + HDMI UI (PyQt6) |
| `analysis/rpidj_analysis` | Automix director, Mix Point Link planner, stem-free analyser |
| `tools/jogd` | rpi-dj-jogd jog screen service, systemd unit, udev rule, test harness |
| `controllers/flx10` | Mixxx mapping for the DDJ-FLX10 |
| `bridge` | RPi-DJ Bridge mapping (core ↔ Mixxx over virtual MIDI) |
| `plugins/proclub_fx_arm64` | Pro Club FX LV2 pack (ARM64 build) |
| `patches/mixxx` | Mixxx patches (2.5 and 2.6) |
| `tools` | Deployment, library import, stem packing, diagnostics |
| `docs`, `plans` | Research, design decisions, specs and plans |
| `HANDOFF.md` | Running engineering log: every change, test and rollback, in order |

## Installing

There is no one-step installer yet. In outline:

1. Raspberry Pi OS (Debian 13) arm64 with Sway, and a `dj` user that runs the session.
2. Build Mixxx 2.6 with `-DSTEM=ON -DFFMPEG=ON`, apply `patches/mixxx/0002-rpi-dj-silent-sound-mixxx2.6.patch`,
   install to `/opt/mixxx-2.6`, and link `/usr/local/bin/mixxx-rpi-dj` to it.
3. Install the FLX-10 and Bridge mappings, the udev rules (FLX-10 unlock, hidraw access) and the services:
   `rpi-dj-core`, `rpi-dj-jogd`, plus the Mixxx and UI supervisors started from the Sway config.
4. Analyse your music and deploy `library.json` with `tools/deploy_library.py`.

`HANDOFF.md` records the exact commands used on the reference Pi.

## Status and known limits

- Built and tested on one controller and one Pi. Other Pioneer controllers would need their own mappings.
- Mixxx 2.6 is a **beta**. Mixxx 2.5 stays installed as a fallback (re-point the `mixxx-rpi-dj` link).
- Jog screen modes are limited to what the FLX-10 firmware draws in its HID screen mode.
- Stem files have to be made on a PC first; the Pi does not separate stems itself.

## Research documents

The project started with a research phase (September 2026):
[blueprint](docs/BLUEPRINT.md) · [decisions](docs/DECISIONS.md) · [validation plan](docs/VALIDATION.md) ·
[controller compatibility](docs/research/controller-compatibility.md) ·
[platform and appliance](docs/research/platform-and-appliance.md) ·
[engines and library](docs/research/engines-and-library.md) ·
[dual-display workflow](docs/research/dual-display-workflow.md).

## Credits

- [Mixxx](https://mixxx.org), the open-source DJ engine underneath (GPL-2.0-or-later).
- PulseCrate / TrackSense: the author's PC-side analysis tool (sections, stem activity, Automix planning).
- FLX-10 jog screen protocol notes from community reverse-engineering of the controller's screen interface.

No licence has been chosen for this repository yet. The Mixxx patches follow Mixxx's GPL licence.
