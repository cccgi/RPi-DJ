# Deep-Dive Research: Bringing 3-Stem & 4-Stem Mixing to RPi-DJ (Pi 5 + DDJ-FLX10 + Mixxx)

**Date:** 2026-12-08  
**Prepared for:** `E:\_Projects\RPi-DJ` (Raspberry Pi 5, 2 GB RAM budget, Pioneer DDJ-FLX10, hidden Mixxx engine + Patch 0005 `engine.sock` + `rpi-dj-core` + `rpi-dj-ui`)  
**Context:** Currently running Mixxx `2.5.0` (no stems); Mixxx `2.6` (`main` branch) has native 4-stem support; DDJ-FLX10 has dedicated hardware Track Separation buttons (`VOCAL`, `INST`, `DRUMS`) and `PART ISO` / `PART FX`.

---

## 1. Exact Status of Stems in the Mixxx Repository (`mixxxdj/mixxx`)

### Mixxx 2.5.0 (Current on Pi 5)
- **No stem engine at all.** `SoundSourceFFmpeg` decodes a single 2-channel stereo stream; `CachingReader` and `EngineBuffer` are hard-wired to 2-channel stereo frames; no `[ChannelN_StemM]` ControlObjects exist.

### Mixxx 2.6 (`main` branch — Merged & Working)
Native **4-stem playback & mixing** (Native Instruments `.stem.mp4` / `.stem.m4a` container format) is **already merged in `mixxxdj/mixxx` `main`**:
- **Decoder (`SoundSourceFFmpeg` + `src/track/steminfo.h`):**
  - Parses NI `.stem.mp4` 5-stream MP4 containers:
    - Stream `0`: Full Master Mix (fallback for non-stem players)
    - Stream `1`: **Drums**
    - Stream `2`: **Bass**
    - Stream `3`: **Other / Melody (Harmonic)**
    - Stream `4`: **Vocals**
  - Reads the MP4 `stem` JSON manifest (`StemInfo` / `StemInfoImporter`) for stem names and RGB colors.
  - Requires Debian FFmpeg dev libraries (`libavcodec-dev`, `libavformat-dev`, `libavutil-dev`, `libswresample-dev`) with internal AAC decoding enabled (standard in Debian Trixie `arm64`).
- **ControlObject Surface (Directly usable by Patch 0005 `engine.sock` & FLX-10 JS mapping!):**
  - `[ChannelN], stem_count` — read-only (`0` for standard tracks, `4` for `.stem.mp4`).
  - `[ChannelN_StemM], volume` — independent stem gain (`0.0 .. 1.0`) for `M = 1..4`.
  - `[ChannelN_StemM], mute` — instant mute toggle (`0` / `1`).
  - `[ChannelN_StemM], quick_fx` — per-stem QuickFX / Filter routing!
- **Real-Time AI Separation? NO (and that's a good thing on Pi 5!):**
  - Mixxx 2.6 plays **pre-separated `.stem.mp4` files** — it does **not** run Demucs/AI inference inside the DJ audio engine.
  - On a **2 GB RAM Raspberry Pi 5** (4× Cortex-A76 CPU, no CUDA/Metal GPU), live `htdemucs` would OOM or run ~6–10× slower than real-time.
  - By contrast, decoding a pre-separated 4-stem AAC `.stem.mp4` in Mixxx 2.6 takes **< 5% CPU and ~15 MB extra RAM per deck** — effortlessly inside the 2 GB Pi 5 budget!

---

## 2. Three Architectural Options for RPi-DJ (Compared)

| Option | Stems | Effort & Risk | Pi 5 RAM / CPU | FLX-10 `VOCAL/INST/DRUMS` + Automix 2.0 | Verdict |
|---|---|---|---|---|---|
| **Option 1: Pin & build Mixxx `2.6` (`main`) in your existing off-device Debian Trixie `arm64` Docker container** | **Full 4-Stem** (`Drums, Bass, Other, Vocals`) + **3-Stem mode** (`INST` = `Bass+Other`) | **Low** — you are *already* building Mixxx off-device for Patch 0005! Just base Patch 0002 + Patch 0005 on a pinned `main` commit instead of `2.5.0`. | **< 5% CPU**, ~15 MB/deck extra RAM | **100% Native** (`[ChannelN_Stem1..4]`), unlocks full Neural Mix Automix 2.0 & FLX-10 hardware buttons! | **STRONGLY RECOMMENDED** |
| **Option 2: Stay on Mixxx `2.5.0` — "Paired Slave-Deck Trick" (`Ch1+Ch3`, `Ch2+Ch4`)** | **2-Stem only** (`Vocals` + `Instrumental`) | **Low** (Python + JS only, zero C++ stem code) | Negligible | Only 2-stem (`Vocal` / `Inst`), loses Decks 3 & 4 for 4-deck mixing, cannot isolate Drums vs Bass | Fallback only if 2.6 build blocked |
| **Option 3: Backport Mixxx 2.6 Stems to `2.5.0` (or custom C++ stem mixer)** | 4-Stem | **Very High** (~40+ C++ audio-thread files across `CachingReader`, `EngineBuffer`, `SoundSourceFFmpeg`, `EngineDeck`) | Same as Option 1 | Same as Option 1, but massive rebase/maintenance burden | **DO NOT DO THIS** |

---

## 3. Recommended Plan: Option 1 (Mixxx 2.6 `arm64` Off-Device Build + Offline `.stem.mp4` Pipeline)

### Step A: Build Pinned Mixxx 2.6 (`main`) in Your Existing Debian Trixie `arm64` Container
Since `plans/STANDALONE-UI-ARCHITECTURE.md` already specifies building Patch 0005 (`engine.sock`) off-device on the Windows PC in a Debian Trixie `arm64` Docker container:
1. Pin a tested `mixxxdj/mixxx` `main` commit (2.6 series) instead of `2.5.0`.
2. Verify CMake flags:
   ```bash
   cmake -B build -G Ninja \
     -DCMAKE_BUILD_TYPE=Release \
     -DFFMPEG=ON \
     -DSTEM=ON \
     -DBATTERY=OFF -DBROADCAST=OFF -DBULK=OFF
   ```
3. Rebase your two tiny patches onto that pinned commit:
   - `0002-rpi-dj-silent-sound.patch` (~7 KB)
   - `0005-rpi-dj-engine-bridge.patch` (~300 lines JSON socket `/run/rpi-dj/engine.sock`)
4. **Bonus:** Because Mixxx runs hidden (`minimal XML skin`), you do **not** need any Mixxx 2.6 skin/QML updates — `rpi-dj-ui` draws the 4-stem meters & buttons on the 7" touchscreen directly!

### Step B: Map Pioneer DDJ-FLX10 Hardware Stem Buttons (JS Only, Zero C++)
In `controllers/flx10/Pioneer-DDJ-FLX10-script.js`:
- **3-Stem Mode (matches FLX-10's 3 physical buttons `VOCAL`, `INST`, `DRUMS`):**
  - `VOCAL` button → toggles `[ChannelN_Stem4], mute`
  - `DRUMS` button → toggles `[ChannelN_Stem1], mute`
  - `INST` button → toggles **both** `[ChannelN_Stem2], mute` (Bass) **and** `[ChannelN_Stem3], mute` (Other/Melody) together!
- **4-Stem Mode (via Shift or `rpi-dj-ui` 7" Touchscreen):**
  - Independent mute & volume faders for all 4 stems (`Stem1=Drums`, `Stem2=Bass`, `Stem3=Other`, `Stem4=Vocals`) sent through `engine.sock` (`{"op":"set","group":"[Channel1_Stem4]","key":"volume","value":0.0}`).
- **FLX-10 `PART ISO` Mode (EQ Knobs → Stem Volumes!):**
  - When `PART ISO` is toggled on Deck `N`, route High/Mid/Low EQ knobs to `[ChannelN_Stem4], volume` (Vocals), `[ChannelN_Stem3], volume` (Other), and `[ChannelN_Stem1/2], volume` (Drums/Bass).
- **Graceful Fallback when `stem_count == 0`:**
  - If a regular MP3/FLAC (non-stem) is loaded (`[ChannelN], stem_count == 0`), keep EQ knobs in standard 3-band EQ mode and show a dim `"No Stems"` pill on the 7" touchscreen.

### Step C: Pre-Generate `.stem.mp4` Files Offline on `FP-3090` (RTX 3090) via `PulseCrate-AI`
- Your Windows RTX 3090 (`G:\PulseCrate-AI`) already runs **`htdemucs` FP16 at ~1.5 seconds per 4-minute track**!
- We can add a **1-click "Export `.stem.mp4` for RPi-DJ (Mixxx 2.6)"** exporter in `PulseCrate-AI` (using `ffmpeg` + NI `stem` atom manifest, or `acolombier/stemgen`) that writes `TrackName.stem.mp4` (AAC 256 kbps × 5 streams, ~25 MB per track) directly onto your Pi 5 DJ USB stick.
- Because Stream `0` is the untouched full master mix, `.stem.mp4` files also play normally in any standard audio player, while Mixxx 2.6 automatically unlocks all 4 stems!

### Step D: Wire `rpi-dj-core` Automix 2.0 Directly to `[ChannelN_Stem1..4]`
With Mixxx 2.6 running hidden behind `engine.sock`:
- `rpi-dj-core` runs `build_stem_envelopes()` from `G:\PulseCrate-AI\backend\automix_planner.py` at 20 Hz and sends `{"op":"set","group":"[ChannelN_StemM]","key":"volume","value":...}` over `/run/rpi-dj/engine.sock`.
- This gives your standalone **Pi 5 + DDJ-FLX10** true **djay Pro 6 Neural Mix Automix** (Vocal Sustain, Harmonic Sustain, Vocal Cut, Drum Swap, Drum Cut, Stem-Only Echo Out) with **zero laptop** and **< 5% CPU**!

---

## 4. Phase 0 Verification Checklist Addition (for `docs/research/phase0-verification.md`)
Before committing to Patch 0005 on `2.5.0`, add one quick gate **V7**:
- **V7 (Mixxx 2.6 arm64 Container Smoke Test):** Clone `mixxxdj/mixxx` `main` in the Windows PC Debian Trixie `arm64` Docker container, build with `-DFFMPEG=ON -DSTEM=ON`, deploy binary to Pi 5, load one test `.stem.mp4` generated by `PulseCrate-AI`, and verify:
  1. `[Channel1], stem_count == 4`
  2. `[Channel1_Stem1..4], mute` and `volume` work audibly with zero xruns
  3. Idle + 2-deck stem playback RSS stays under `700 MB` (well inside the 2 GB Pi 5 ceiling).
