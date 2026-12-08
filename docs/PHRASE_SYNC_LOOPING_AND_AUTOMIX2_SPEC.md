# Clean-Room Architecture & Porting Spec: Phrase Sync, Phrase Meter & Phrase Looping, and Automix 2.0

**Derived from architectural analysis of `djay Pro 6.app`** (`DJPhraseSyncCalculator`, `ARMidiPhraseLoopHelper`, `DJAutomixRangeAnalyzer`, `DJAutomixTransitionPlanner`, `DJAutomixCrossfadeFX*Module`)  
**Target Projects:**
1. **PulseCrate-AI** (`G:\PulseCrate-AI` — Offline analysis, set/transition planner, web & Mac native studio, Rekordbox XML export)
2. **RPi-DJ** (`E:\_Projects\RPi-DJ` — Live Raspberry Pi 5 + Pioneer DDJ-FLX10 + hidden Mixxx engine + `rpi-dj-core` Python + `rpi-dj-ui` PyQt6 Qt Quick)

---

## 1. Phrase Sync (`DJPhraseSyncCalculator`)

### How It Works in djay 6
- Extends standard beat/bar sync (`BeatSyncIntervalPhrase`) so two decks stay aligned not just on **beats (1/4)** or **bars (4/4)**, but on **musical phrase boundaries** (typically 8-bar / 16-bar / TrackSense section boundaries).
- **Intro Trim Awareness (`forPhraseSyncingIntroTrimOfSlaveTable`)**: Skips non-musical `Trim` sections at the start of the incoming ("slave") deck so its first real musical bar (`Intro` / `Drop` / `Verse`) aligns with the master deck's phrase grid.
- **Phrase-Aligned Cue Jumps (`setPhraseAlignCuePoint1..16`)**: When triggering a cue point with Phrase Align active, the jump offset is shifted by `(master_phrase_bar_pos - cue_phrase_bar_pos) mod phrase_len` (or quantized to the next phrase boundary) so both decks hit the next phrase/drop change together.
- **Phrase Nudge (`setPhraseNudgeForward` / `setPhraseNudgeBackward`)**: Shifts the slave deck's phrase phase by ±1 bar (or ±4 bars) while preserving beat-lock.

### Clean-Room Math
Given Master deck playhead at beat `b_M` inside a section starting at beat `s_M` (with phrase length `P` in beats, default `32` beats = `8 bars`, or the section's exact length), and Slave deck at beat `b_S` inside section starting at `s_S`:
- Master phrase phase: `phi_M = (b_M - s_M) mod P`
- Slave phrase phase: `phi_S = (b_S - s_S) mod P`
- Phase error: `delta = ((phi_M - phi_S + P/2) mod P) - P/2` (in beats, range `[-P/2, +P/2]`)
- **Sync Action**: Beat-jump Slave by `delta` beats (or wait `delta` beats before launching Slave) so `phi_S == phi_M`.

### Porting Targets
- **PulseCrate-AI (`G:\PulseCrate-AI`)**:
  - Store `phrase_len_bars` (8 or 16) and `first_musical_beat_sec` (first non-`trim` section) in `tracksense_engine.py` and `pulsecrate.db`.
  - Add a **2-Deck Transition Preview** player in `frontend/index.html` that phrase-aligns Deck B's Mix-In to Deck A's Mix-Out.
- **RPi-DJ (`E:\_Projects\RPi-DJ`)**:
  - Implement `PhraseSyncController` in `rpi-dj-core`: reads live playhead beats from Mixxx bridge, computes `delta` against TrackSense sections from `pulsecrate.db`, and issues Mixxx `beatjump` / `beatsync` commands via the engine bridge.
  - Add **Phrase Sync** toggle + **±Phrase Nudge** buttons on the `DECKS` / `CUE/GRID` tabs of the 7" touchscreen.

---

## 2. Phrase Meter & Phrase Looping (`ARMidiPhraseLoopHelper` + `isPhraseLineAtBar`)

### How It Works in djay 6
- **Phrase Meter**:
  - Computes phrase lines (`isPhraseLineAtBar`) from TrackSense section boundaries subdivided into 8-bar / 4-bar phrases.
  - Shows a live bar countdown (`Bar 5 / 8`, `8 bars to Drop`) and a dual-deck phase bar so the DJ sees whether Deck A and Deck B are phrase-aligned.
- **Phrase Looping (`deckToolLoopPhrase`, `isPhraseLoopAlignmentEnabled`)**:
  - Standard auto-loops (`1, 2, 4, 8, 16, 32, 64, 128` beats) snap their **Loop In** and **Loop Out** to the nearest phrase boundary (`BeatIntervalPhraseAligned`) rather than the exact beat you pressed the pad.
  - Also supports **Section Looping**: one tap loops the current TrackSense section (`Intro`, `Breakdown`, `Groove`, `Outro`) cleanly without clipping the phrasing.
  - **Exit on Jump (`ExitLoopWhenJumpingOutsideOfLoop`)**: automatically deactivates the loop when jumping to a hot cue outside the loop region.

### Porting Targets
- **PulseCrate-AI (`G:\PulseCrate-AI`)**:
  - Export `phrase_lines_sec` (every 8-bar boundary anchored to TrackSense sections) in `tracksense_engine.py`.
  - Render phrase tick marks on the waveform and allow one-click **Section Loop** preview in the web UI.
- **RPi-DJ (`E:\_Projects\RPi-DJ`)**:
  - **Phrase Meter**: Render a sleek 8-segment bar meter + `"8 bars → Drop"` countdown on the `DECKS` tab (`800×480`) and HDMI (`1920×1080`).
  - **Phrase Looping**: In `rpi-dj-core`, intercept FLX-10 Auto-Loop pad presses (when `Phrase Loop` mode is enabled) and snap `loop_start_position` / `loop_end_position` in Mixxx to the nearest `phrase_lines_sec` boundary (or current TrackSense section).

---

## 3. Automix 2.0 (`DJAutomixRangeAnalyzer` + `DJAutomixTransitionPlanner` + `DJAutomixCrossfadeFX*Module`)

### How It Works in djay 6
Automix 2.0 is a **4-stage deterministic planner + modular mixer automation engine**:

1. **Range Analysis (`DJAutomixRangeAnalyzer` + `DJAutomixSegmentsInformedRange`)**:
   - Picks each track's **Start Range** (skipping `Trim` when `Skip Trim Sections` is enabled, preferring `Intro` / `Groove` / `Mix In`) and **End Range** (preferring `Outro` / post-Drop `Breakdown` / `Mix Out`).
   - Respects `Use Saved Transition Markers` and `Limit Playback Duration` (`Max: X s` or `Max: X bars`).
2. **Transition Planning (`DJAutomixTransitionPlanner` → `DJAutomixTransitionPlan`)**:
   - Given outgoing Deck A and incoming Deck B, chooses transition length `L` in **bars** (typically `8` or `16` bars, or `4` bars for high-energy cuts) so that:
     - Deck A's `transitionOutStart` aligns with a phrase boundary in its End Range.
     - Deck B's `transitionInStart` aligns with a phrase boundary in its Start Range (avoiding vocal-on-vocal clashes using `has_vocals`!).
     - Both decks are **Phrase-Synced** across the overlap window.
3. **Tempo Matching (`DJCrossfadeFXTempoAdjustModeAutomix`)**:
   - `Off`: Original tempos.
   - `Sync`: Locks Deck B to Deck A's BPM for the whole track.
   - `Sync + Tempo Blend (Morph)`: Matches BPM during the transition, then smoothly ramps back to Deck B's native BPM over `8–16` bars after the transition ends.
   - `Automatic`: Uses `Sync` when `|BPM_A - BPM_B| <= 6%`, otherwise `Sync + Tempo Blend`.
4. **Modular Crossfade FX Curves (`DJAutomixCrossfadeFX*Module`)**:
   - **Classic Mixer Modules** (works natively on Mixxx & RPi-DJ with zero extra CPU!):
     - `VolumeModule`: Equal-power crossfade curve.
     - `LowEQModule`: **Bass Swap** at the midpoint (bar `L/2`) — cuts Deck A Low EQ while bringing in Deck B Low EQ on the downbeat.
     - `MidEQModule`: Gently dips outgoing Mids if Deck B has vocals.
     - `FXModule`: `Echo Out` (`ARFXDelayOutAutomix`) or `Brake` on Deck A at transition end.
   - **Stem / Neural Mix Modules** (`DJAutomixCrossfadeUnmixerFXModule` — works offline/GPU in PulseCrate-AI using our existing `htdemucs` 4 stems!):
     - `Drum Swap`: Swaps `drums` stem at midpoint while blending `bass` + `other`.
     - `Vocal Sustain` / `Vocal Cut`: Holds or cuts Deck A's `vocals` cleanly before Deck B's `vocals` enter.
     - `Harmonic Sustain` / `Echo Out`: Echoes out Deck A's `other` + `vocals` over Deck B's `drums` + `bass`.

### Porting Targets
- **PulseCrate-AI (`G:\PulseCrate-AI`)**:
  - Add `backend/automix_planner.py`: takes any crate/playlist, orders tracks by **Fluid Key (`key_last_camelot` → `key_first_camelot`) + Energy curve + BPM**, generates a `DJAutomixTransitionPlan` for every pair, and can render a **full club-ready AI DJ Mix WAV/FLAC** using our 4-stem `htdemucs` stems (`Drum Swap`, `Bass Swap`, `Vocal Cut`, `Echo Out`, `Tempo Blend`)!
- **RPi-DJ (`E:\_Projects\RPi-DJ`)**:
  - Add `AutomixEngine` in `rpi-dj-core`: uses the exact same `automix_planner.py` to plan transitions between queued tracks, then drives hidden **Mixxx** in real time over the bridge socket:
    - Loads next track to inactive deck, seeks to `transitionInStart`, enables `beatsync` + Phrase Sync,
    - Automates `crossfader`, `filterLow` (Bass Swap at bar `L/2`), `filterMid` (vocal dip), `rate` (Tempo Blend ramp), and optional Mixxx Echo FX out,
    - Displays the dual-track **Segment Strip Overlap** (`DJMAutomixSegmentStripPairView` style) on the 7" touchscreen with a **"Mix Now"** button.
