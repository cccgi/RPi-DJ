# Plan: port PulseCrate-AI "TrackSense" features to RPi-DJ (on-device, no PC)

Date: 2026-12-07. Source read: `G:\PulseCrate-AI\backend\tracksense_engine.py`,
`music_intelligence.py`, `batch_runner.py`, `config.py`, `upgrade_tracksense_library.py`,
`docs/MAC_PC_LAN_AND_DJAY6_TRACKSENSE.md`, and the handoff `docs/PULSECRATE_TRACKSENSE_HANDOFF.md`.

## 0. The ground rule that changes the handoff

User, 2026-12-07: *"since this is going to a complete standalone project, a PC or Mac is not
need to ingest any music files prior."*

The handoff recommends **Tier A** (analyze on the RTX 3090, copy `pulsecrate.db` to the Pi) as
the main path. That is reversed here: **all analysis runs on the Pi**. A PulseCrate database or
export is at most an optional bonus import, never a requirement.

**Refined by the user later the same day:** *"For the majority of preshow preps, sure I can use the
RTX-3090 on this PC to prepare and ingest music before the gig. But we also need to prepare in case
I need to plug another USB drive with some new contents that need to be ingested on the go, that's
where the features we port from PulseCrate AI come in."* So there are two sources of analysis:

1. **Pre-show (main path): PC + RTX 3090.** PulseCrate's full stem pipeline analyses the crate and
   writes the same `<usb>/.rpi-dj/analysis.db` sidecar the Pi reads (an exporter on the PulseCrate
   side, keyed by our content id = xxh64 of first+last 1 MB + size, not PulseCrate's path hash).
   This is the higher-quality result (real vocal stem).
2. **On the go (fallback): the Pi's stem-free analyzer** for any USB stick or folder with tracks the
   sidecar does not cover. Same schema, marked `source = 'pi-quick'`, so the UI can show
   "quick analysis" and a later PC pass overwrites it.

The unit must still work with **only** path 2 (no PC is ever required). The T0 gates for the Pi
analyzer are re-weighted accordingly in §6: BPM, key, grid and Mix In must be solid; Energy, Song
Map and vocal-derived cues may be labelled "quick estimate".

## 1. What PulseCrate actually has, and what it depends on

| Feature | Where | Needs Demucs stems? | Portable to Pi as-is? |
|---|---|---|---|
| **Fluid Key** (per-phrase key, first/last/longest key, key-change flag) | `tracksense_engine.compute_fluid_keys` | No. `upgrade_tracksense_library.py` already runs it on band-passed full mix (32–220 Hz "bass", 130–4200 Hz "harmonic") | **Yes.** Pure numpy/scipy + librosa chroma |
| **Base sections** (intro/build/drop/vocal/breakdown/outro per 16-beat phrase) | `music_intelligence.analyze_stems_and_structure` | **Yes**: kick/hat from drums stem, bass stem, synth from other, vocals stem | Needs rework: same rules on band-split full mix |
| **14-class sections** + Trim | `enrich_tracksense_sections_and_magic_cues` | Uses base sections + vocal % | Yes once base sections exist |
| **Vocal lead-in pickup** | `detect_vocal_lead_in` | **Yes**: vocals stem RMS per beat | **Not without a vocal signal.** Biggest gap (see §4) |
| **Magic Cues A–H** (3 presets + custom) | `generate_magic_cue_points` | No (rules over sections) | **Yes**, pure Python |
| **Energy 1–10** + drop impact, bass bounce, etc. | `analyze_stems_and_structure` | **Yes**, calibrated on stems | Rework + recalibrate on full mix |
| **Learn preset from Rekordbox XML** | `learn_preset_from_rekordbox_xml` | No | Port the idea, but learn from **cues the DJ sets on the unit** (Mixxx DB), not a PC XML |
| Rekordbox XML export, LAN API, GPU guard, Demucs | `rekordbox_exporter.py`, `server.py`, `batch_runner.py`, `stem_engine.py` | — | **Not ported** (PC-only, not needed standalone) |

Things in the handoff to correct:
- HDMI is **portrait 1080×1920**, not 1920×1080.
- The "~1–2 s per track on a Pi 5" figure is **unmeasured**. My estimate for the stem-free
  pipeline is 5–15 s per track (ffmpeg decode plus CQT chroma at 11 kHz); measure it (§6, T1).
- PulseCrate's track ID is `xxh64(Windows absolute path)`, which is useless on the Pi. We need
  our own content-based ID.
- Mixxx `cues.position` units (samples = frames × 2) still need verifying on 2.5; see Phase 0.
- Section → Mixxx memory-cue mapping (hotcues 8–35) is **not** adopted: memory cues stay the
  DJ's own. Sections are drawn as colour bands instead (§5).
- "TrackSense", "Magic Cue Points" and "Algoriddim" are another company's names. Our UI uses
  neutral names: *Phrase Key*, *Song Map*, *Auto Cues (Club / Mix Points / Vocals)*.

## 2. Target design on the Pi

New process **`rpi-dj-analyzer`**: a systemd user unit, separate from core and UI so that it
can be killed or throttled without touching playback.

- Priority: `Nice=19`, `IOSchedulingClass=idle`, `CPUQuota=150%` (1.5 of 4 cores),
  `MemoryMax=450M`. Mixxx's realtime audio thread outranks it.
- **Gig-safe mode** (default on): pauses the batch queue while any deck is playing, except a
  **load-priority job**. A track that is loaded but not yet analysed jumps the queue, and Fluid
  Key and auto-cues run first, so the DJ gets them in seconds.
- Input: `ffmpeg` decodes to **11,025 Hz mono float32** straight away. A 6-min track is about
  16 MB, compared with 63 MB at 44.1 kHz. `compute_fluid_keys` is refactored to take 11 kHz
  input directly; today it resamples ×4 down, and the upgrade script upsamples ×4 just to
  satisfy it.
- Beat grid: use **Mixxx's grid** when Mixxx has analysed the track, otherwise our own
  constant-BPM grid (onset autocorrelation plus downbeat phase, adapted from
  `detect_rhythm_and_beatgrid`). Cues are stored in seconds, so a later grid change only
  re-snaps them.
- Track ID: `xxh64(first 1 MB + last 1 MB + file size)`. It survives renames and the same file
  on different sticks.
- Storage:
  - `~/.local/share/rpi-dj/analysis.db` (SQLite) holds everything.
  - Optionally, `<usb>/.rpi-dj/analysis.db` is written to the stick too, so analysis travels
    with the USB like rekordbox's `PIONEER/` folder. Read-only sticks just skip it.
- Schema: `tracks(id, path, size, dur, bpm, downbeat, key_longest, key_first, key_last,
  key_change, energy, energy_conf, vocal_conf, analyzer_ver)`, `key_segments`, `sections`,
  `auto_cues(track_id, preset, slot, name, kind, t_sec, rgb)`. Mirrors PulseCrate's JSON
  fields so the two can be compared row by row.
- Dependencies:
  - First choice: numpy, scipy and librosa for fidelity with PulseCrate.
  - librosa pulls in numba/llvmlite, roughly 100–150 MB RSS on import. If the Pi RAM test fails,
    swap `chroma_cqt` for a numpy STFT chroma. That is about 60 lines, and the validation set
    (§6) tells us whether results still match.

## 3. Feature by feature

1. **Fluid Key (port first, highest value, lowest risk).** Copy `compute_fluid_keys` nearly
   verbatim, with the 4 constants inlined and the input at 11 kHz. Output per track: segments
   plus first, last and longest key.
2. **Song Map (sections).** Port `analyze_stems_and_structure`'s phrase rules, replacing stems
   with bands of the full mix:
   - kick: 42–98 Hz transient-gated (attack vs tail, as in the code)
   - bass: 38–195 Hz sustained
   - hats: >3.8 kHz
   - synth: 280–7500 Hz minus the vocal estimate
   - vocals: §4

   Then `enrich_tracksense_sections_and_magic_cues` unchanged.
3. **Auto Cues A–H.** `generate_magic_cue_points` unchanged (3 presets). Custom presets go in
   `analysis.db`, not a JSON file beside the code.
4. **Energy 1–10.** Same feature formula on band-split mix, then **re-fit the final calibration
   curve** against PulseCrate's 296 stem-based scores (§6), so the numbers mean the same thing.
5. **Learn my cues.** Port `learn_preset_from_rekordbox_xml`, but read the DJ's own hot cues
   from Mixxx's DB for ≥3 analysed tracks. One button on the Cue/Grid tab.

## 4. The vocal problem (no Demucs on a 2 GB Pi)

Vocals drive: verse/chorus labels, `has_vocals`, vocal lead-in pickup cues, the "Vocals" preset,
and vocal-drag in Energy. Options, in the order to try:

- **(a) DSP vocal-presence estimate.** Harmonic/percussive split (median filter on the STFT) →
  300–3400 Hz harmonic band → spectral flux and pitch-salience in the 150–1000 Hz f0 range.
  Cheap. Good enough for "is someone singing in this phrase" and probably weak for exact
  pickup beats.
- **(b) Small singing-voice-detection model** (CNN, a few MB, ONNX Runtime on arm64), giving
  frame-level voice probability. Only if (a) fails the gate.
- **(c) Chunked Demucs on the Pi overnight.** Not recommended: RAM and hours per library.

Either way each track stores a `vocal_conf`. When it is low, the vocal lead-in snap is skipped,
because a cue on the downbeat is safer than a wrong pickup.

## 5. Where it shows up (UI and engine)

- **Decks (touch):**
  - live key badge from the playhead's key segment, showing `11A → 4A` when the key changes
  - thin Song-Map colour band under the waveform
  - Energy number in the deck header
- **Browse (touch):**
  - KEY MATCH gets a mode: incoming **first** key vs master's **current/last** key (the useful
    one for transitions), or longest
  - new filters: `ENERGY ≥ n` and `KEY CHANGES`
  - new sort: Energy
- **HDMI browser:**
  - Energy column
  - key shown as `11A→4A` when it changes
  - the detail panel gets the Song-Map band and key ribbon on the overview waveform
  - "analysing… / queued" badges
- **Cue/Grid (touch):**
  - Auto-cue preset (Club / Mix Points / Vocals)
  - `FILL EMPTY PADS`
  - `LEARN FROM MY CUES`
- **System (touch):** analysis queue (n of N analysed, paused while playing, ANALYSE NOW).
- **Into Mixxx:**
  - On deck load, empty hot cues 1–8 are filled from the active preset; existing user cues are
    never overwritten.
  - Mix In / Mix Out also go to Mixxx's `intro_start` / `outro_start` markers.
  - Safe writing needs the engine bridge (patch 0005: a `cue.set` op calling Mixxx's track cue
    API). Writing `mixxxdb.sqlite` directly while Mixxx runs is unsafe, because Mixxx caches
    tracks and overwrites cues on save.
  - **This is a strong extra reason to choose D1 = build patch 0005.**

## 6. Steps and gates

| Step | Where | What | Gate |
|---|---|---|---|
| **T0** | PC (here) | Build `rpidj_analysis` (stem-free pipeline) and run it on the **same 296 tracks** in `G:\_DJ` that PulseCrate analysed with stems. Compare with `G:\PulseCrate-AI\data\pulsecrate.db` | Longest key = PulseCrate (or relative/±1 Camelot) ≥ 85 %. First/last key ≥ 80 %. Section boundaries within 1 bar ≥ 70 %. Cue A/D/H within 1 bar ≥ 75 %. Energy Spearman ≥ 0.8 after re-fit. Vocal phrase agreement ≥ 80 % (else try §4b) |
| **T1** | Pi | Time and peak RSS per track **with Mixxx playing**, and xrun count during analysis | ≤ 20 s/track, ≤ 450 MB, **0 new xruns** |
| T2 | Pi | Analyzer service, queue, gig-safe mode, `analysis.db`, USB sidecar | Survives USB pull mid-analysis |
| T3 | Pi | Core exposes the analysis to UI; browser filters/sorts | — |
| T4 | Pi | Auto cues into Mixxx via bridge `cue.set` (needs D1) | User cues never touched |
| T5 | Pi | Learn-from-my-cues | — |

T0 needs no Pi and can start now. It reuses PulseCrate's existing 296-track results as ground
truth, which is the most valuable thing that project gives us.

## 7. Open questions for the user

- P1. Is it OK to write a small `.rpi-dj/` folder onto your USB sticks, so analysis travels
  with them?
- P2. Gig-safe default: pause background analysis while a deck plays (recommended), or keep
  analysing at low priority?
- P3. Should any of PulseCrate's extra scores (drop impact, bass bounce, vocal drag) show in
  the UI, or just Energy?
