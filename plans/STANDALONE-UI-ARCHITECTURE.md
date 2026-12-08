# RPi-DJ Standalone UI — Architecture Plan

**Date:** 2026-12-07 · **Status:** proposed, awaiting user approval of decision D1
**Supersedes:** the Mixxx-skin/top-bar work (patch 0004, U1), the Mixxx-library browser
bridge (patch 0003, B1/B2 browser parts) and `tools/portrait_browser.py`.
**Inputs:** `docs/research/standalone-gap-analysis.md`, touch mockup
(`ui/touch-mockup/project/Main.dc.html`, https://claude.ai/artifact/ETr3Fw5WNRoDFgJKjcmxhZ).

## 1. Goal and constraints

Make Pi 5 + DDJ-FLX10 behave like a standalone unit. The DJ never sees Mixxx:
our own touch UI (7" DSI, 800x480) and HDMI browser (portrait) sit on top of
Mixxx, which runs hidden as the audio engine.

Hard constraints:
- **2 GB RAM.** Oct 2026: the OOM killer took down the live Mixxx during a
  build. Nothing heavy runs beside Mixxx; Mixxx is never built on the Pi again.
- **Audio must never depend on our UI.** If our UI or service crashes, music
  keeps playing and the FLX-10 keeps working.
- **FLX-10 → Mixxx stays direct** (lowest latency, already working).
- **Minimise Mixxx C++ patching** (past patches were slow and risky to build/verify).

## 2. Overview

```
 ┌───────────── Pi 5 (Sway, user dj) ────────────────────────────────────────┐
 │                                                                            │
 │  FLX-10 ──USB MIDI/audio──► MIXXX (hidden, audio engine)                   │
 │   (jogs, pads, FX, mixer)    │  FLX-10 JS mapping (existing)               │
 │                              │    Browse/Back/View/Load ──┐ forwarded      │
 │                              │  Engine bridge (patch 0005)│                │
 │                              └──── /run/rpi-dj/engine.sock┘                │
 │                                         ▲  JSON lines                      │
 │                                         ▼                                  │
 │                 rpi-dj-core (Python asyncio service)                       │
 │                   • deck state model    • library index + search           │
 │                   • command router      • waveform overview cache          │
 │                   • power/USB/settings  • load lock, history, tag list     │
 │                                         ▲  /run/rpi-dj/ui.sock (JSON)      │
 │                                         ▼                                  │
 │                 rpi-dj-ui (one PyQt6 Qt Quick process, two windows)        │
 │                   • Touch window  → DSI-2 800x480 (the mockup)             │
 │                   • Browser window → HDMI-A-1 portrait                     │
 └────────────────────────────────────────────────────────────────────────────┘
```

Three processes we own, each restartable on its own: Mixxx (engine), core, UI.

## 3. Components

### 3.1 Mixxx as hidden engine
- Runs as today (`mixxx.rpi-dj-patched`, `RPI_DJ_SILENT_SOUND=1`, patch 0002), plus
  the new bridge (3.2).
- Hidden: Sway rule moves its window to the scratchpad. A minimal XML-only skin
  (no waveforms, no library widget) plus `WaveformType` set to the empty
  renderer keeps its GPU/CPU cost low. XML skin files are config, not C++.
- Keeps its own library DB, analysis (BPM, key, beatgrid) and FLX-10 mapping.
- Memory cues = Mixxx hotcues 9–36 (stock Mixxx 2.5 has 36 per deck; pads use 1–8). No patch needed.

### 3.2 Engine bridge — the one remaining Mixxx patch (decision D1)
A local socket in Mixxx, `/run/rpi-dj/engine.sock`, newline-delimited JSON.
Gated by `RPI_DJ_ENGINE_BRIDGE=1` like the existing patches; unset = stock Mixxx.

| Message | Direction | Mixxx internals used (stock) |
|---|---|---|
| `{"op":"get","group":"[Channel1]","key":"bpm"}` | core → Mixxx | `ControlObject::getControl(ConfigKey)` |
| `{"op":"set",…,"value":1}` | core → Mixxx | same |
| `{"op":"sub","keys":[…]}` → `{"ev":"chg",…}` | both | `ControlProxy` value-changed signal |
| `{"op":"load","group":"[Channel2]","location":"/srv/…","play":false}` | core → Mixxx | `PlayerManager::slotLoadLocationToPlayer` |
| `{"ev":"loaded","group":…,"location":…,"track_id":…}` | Mixxx → core | `BaseTrackPlayer::newTrackLoaded` |
| `{"ev":"hw","name":"browse","value":1}` | Mixxx → core | forwarded by FLX-10 JS mapping (see 3.5) |

- About 300 lines: one new class plus a few lines of wiring in `mixxxmainwindow.cpp`
  and `CMakeLists.txt`. After this, every new feature is Python, not C++.
- Fast-changing values (`playposition`, VU) are polled by core at 20 Hz instead
  of subscribed.
- **Built off-device:** Debian trixie arm64 container on the Windows PC (Docker +
  QEMU), producing a `.deb`/binary. Same source and flags as the Debian package.
  Never on the Pi.
- **Alternative if D1 = "no patch":** a virtual MIDI port (`snd-virmidi`) plus a
  second Mixxx JS mapping that mirrors controls over SysEx. That covers get/set/
  subscribe with zero C++, but **cannot load a chosen track** or report which
  track is loaded. The browser would have to drive Mixxx's own library cursor:
  the same mismatch that made the old HDMI browser unreliable. Not recommended.
- **UPDATE 2026-12-08: D1 = PATCH-FREE (user decision), and the claim above is
  disproven.** `core/rpidj_core/loader.py` loads a chosen track by path with no
  patch: it sorts Mixxx's library view by Duration, identifies the selected row
  by loading it into `[PreviewDeck1]` (duration + file BPM), moves the cursor with
  `[Playlist] SelectTrackKnob` (shortest way round, settle 0.5 s + 3 ms/row),
  re-identifies, then `[ChannelN] LoadSelectedTrack` and verifies. Live: 10/10
  correct, 2.2-4.3 s per load. Which track is loaded is reported by matching
  duration + BPM against the library. The FLX-10 Browse knob no longer drives
  Mixxx's cursor (core reads it from the ALSA sequencer), so the old mismatch is gone.

### 3.3 rpi-dj-core (Python, asyncio, systemd user service)
- **Deck state model:** per deck: loaded track, play, position, duration, bpm, key,
  rate, rate range, keylock, sync/master, beat-jump size, loop, quantize, hotcues
  and memory cues, on-air (channel fader + crossfader).
- **Command router:** UI intents → Mixxx controls. Examples: needle search →
  `playposition`; MEMORY → `hotcue_N_set`; grid ◀▶ → `beats_translate_earlier/later`;
  SET 1.1 → `beats_translate_curpos`; tap BPM → `bpm_tap`; JUMP size →
  `beatjump_size`; tempo range → `rateRange`; MT → `keylock`; crossfader curve →
  `[Mixer Profile]`; recording → `[Recording],toggle_recording`. Exact control
  names are verified against Mixxx 2.5 in gate V1.
- **Safety rules live here, not in the UI:** load lock (refuse a load into a deck
  that is playing and on air), needle search only when paused, shutdown only after a confirmed hold.
- **Library index:** its own SQLite (`/var/lib/rpi-dj/library.db`) over Internal,
  USB and SMB sources. Tags via `mutagen`; BPM, key and cues read **read-only**
  from Mixxx's `mixxxdb.sqlite` once Mixxx has analysed a track. Provides
  search, filters (BPM ±%, compatible key, tagged), sort, Playlist Bank,
  Tag List and History.
- **Overview waveforms:** computed once per track at ingest at low priority
  (`nice`, one track at a time), 400 points, cached in `/var/lib/rpi-dj/wave/`.
  Paused while a set is playing if CPU is tight.
- **Reuses existing tools:** `power_action.py` (standby/shutdown socket),
  `media_mount.py` / `media_ingest.py` (USB, SMB ingest), `display_profile.py`
  (which output is which).
- **Track preview:** loads into Mixxx `[PreviewDeck1]`, which plays on the
  headphone cue output.

### 3.4 rpi-dj-ui (PyQt6 + Qt Quick, one process, two windows)
- One process saves memory (one Qt runtime, roughly 100–150 MB est.).
- Touch window = the mockup's five tabs. Browser window = big track list, track
  detail, source tree; scrolled by the FLX-10 Browse knobs (via core).
- Pure view: holds no state of its own. On reconnect it asks core for a full
  snapshot. If core is gone it shows "Reconnecting…"; audio is unaffected.
- `python3-pyqt6` is already on the Pi. Qt Quick modules (`python3-pyqt6.qtquick`)
  are verified in gate V5.

### 3.5 FLX-10 mapping changes (JS only, no C++)
- Browse/Back/View and both knob presses (load) stop driving Mixxx's library;
  the JS forwards them to core through the bridge (`ev:"hw"`). Core moves the HDMI
  browser cursor and loads the chosen track via `op:"load"` into the active
  deck layer (deck layer state already tracked in the mapping).
- Everything else (transport, pads, loops, FX, mixer, layer toggles) is unchanged.

### 3.6 Startup and supervision
- systemd **user** units for `dj`: `rpi-dj-engine` (Mixxx), `rpi-dj-core`,
  `rpi-dj-ui`, each `Restart=on-failure`. Replaces the `exec` lines in `sway.conf`
  and `mixxx_resident.py`. Its FLX-10 hotplug → sound-reload logic moves into core.
- Sway: Mixxx → scratchpad; touch window → DSI-2 fullscreen; browser → HDMI-A-1
  fullscreen, `transform 90` (setting on the SYSTEM tab); touch input mapped to DSI-2.
- zram swap enabled as a cushion (not for builds).

## 4. Memory budget (estimates; measured in gate V4)

| Process | Est. RSS |
|---|---|
| OS + Sway | ~300 MB |
| Mixxx (hidden, minimal skin, mid-size library) | 400–600 MB |
| rpi-dj-core | ~50 MB |
| rpi-dj-ui | 100–150 MB |
| **Headroom left of 2 GB** | **~0.7–1.1 GB** |

## 5. Failure behaviour

| Failure | What the DJ experiences |
|---|---|
| UI crashes | Screens blank ~2 s, then come back; music and FLX-10 unaffected |
| Core crashes | UI shows "Reconnecting"; FLX-10 still plays/mixes; browser loads pause until restart |
| Mixxx crashes | Audio stops (unavoidable); restarts automatically; UI shows a red alarm and the decks to reload |
| FLX-10 sleeps / wakes | Status shows ASLEEP; on wake, sound reload as today (patch 0002 path) |
| USB pulled while a track plays from it | Core marks those tracks missing; deck keeps playing only if Mixxx buffered it; warning on screen |

## 6. Kept, changed, retired

- **Kept:** patch 0002 (silent sound), FLX-10 mapping + layer toggles, power_action,
  media_mount/ingest, Samba share, display_profile, ALSA/modprobe fixes, tests.
- **Changed:** `mixxx_resident.py` → systemd units + core; `sway.conf` rewritten.
- **Retired:** patch 0001 (never real), 0003 (browser bridge), 0004 (top bar),
  `portrait_browser.py`, `library_display.py`, `apply_display_profile_cli.py`
  launched from Mixxx.

## 7. Phases and gates

Each phase ends with a gate that must pass on the real Pi before the next begins.

| Phase | Work | Gate |
|---|---|---|
| **0. Verify** (low risk) | V1 Mixxx 2.5 control names exist (`hotcue_36_set`, `beats_translate_*`, `rateRange`, `[PreviewDeck1]`, `[Recording]`, channel fader curve) · V2 Mixxx in scratchpad with minimal skin: CPU/RAM · V3 confirm `PlayerManager::slotLoadLocationToPlayer` in pinned 2.5 source · V4 RAM baseline · V5 PyQt6 Qt Quick on Pi under Sway · V6 read `mixxxdb.sqlite` while Mixxx runs | Written results in `docs/research/phase0-verification.md` |
| **1. Bridge patch 0005** | Write patch; arm64 container build on PC; unit tests for the protocol | Off-device build passes; patch round-trips on pristine 2.5 + 0002 |
| **2. Core skeleton** | Bridge client, deck state model, command router, snapshot API; Python tests with a fake Mixxx socket | Live on Pi: a CLI can load a track, play, needle-search, set a memory cue |
| **3. Library** | Index, search/filter/sort, Playlist Bank, Tag List, History, waveform cache | 1,000-track USB indexed without disturbing playback |
| **4. UI** | Touch window from the mockup; HDMI browser | Every mockup control works against the real engine |
| **5. FLX-10 browse forwarding** | JS mapping changes | Browse knobs drive the HDMI browser; press loads into the active layer deck |
| **6. System** | systemd units, sway.conf, power, USB eject, auto standby | Cold boot to ready with no keyboard/mouse; safe shutdown from touch |
| **7. Acceptance** | 2-hour gig simulation; kill UI/core mid-set; FLX-10 sleep/wake; memory ceiling | No audio dropout from UI/core failures; RAM stays under 1.6 GB |

## 8. Decisions and open questions

- **D1: DECIDED 2026-12-08 — patch-free** (see the 3.2 update: chosen-track
  loading works without a patch).
- **Q2:** read rekordbox-exported USBs (`export.pdb`) for instant BPM/key/cues/
  waveforms like a CDJ? Later phase; would use a parser library such as `pyrekordbox`.
- **Q3:** FLX-10 on-jog displays: can we drive them? Research only; not on the critical path.
- **Q4:** channel fader curve: Mixxx may not expose it as a control; verify in V1,
  else drop from the MIXER tab.
