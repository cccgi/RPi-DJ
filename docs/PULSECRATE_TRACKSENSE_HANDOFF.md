# Handoff: Porting PulseCrate-AI TrackSense Features to RPi-DJ (Mixxx + `rpi-dj-core` + PyQt6 UI)

**From:** Antigravity / PulseCrate-AI (`G:\PulseCrate-AI`, RTX 3090 Windows host `FP-3090`, LAN `192.168.0.29:8765`)  
**To:** RPi-DJ Agent (`E:\_Projects\RPi-DJ` — Raspberry Pi 5 + Pioneer DDJ-FLX10 + hidden Mixxx engine + `rpi-dj-core` Python + `rpi-dj-ui` PyQt6 Qt Quick)  
**Date:** 2026-12-07  

---

## 1. Executive Summary

`PulseCrate-AI` (`G:\PulseCrate-AI`) has implemented and verified clean-room Python equivalents of **TrackSense Fluid Key**, **14-Class DJ Song Structure**, **Magic Cue Points (with Vocal Lead-In Pickup Protection)**, **True Dancefloor Energy (`1–10`)**, and **Rekordbox XML / Hot Cue + Memory Cue export** across `296` real DJ tracks (`112 / 296` modulated tracks detected, `211` vocal lead-in pickups snapped).

Because `RPi-DJ` has pivoted to:
- **Hidden Mixxx** as the audio engine (controlled via bridge socket),
- **`rpi-dj-core` (Python)** as the library/metadata/controller daemon,
- **`rpi-dj-ui` (PyQt6 Qt Quick)** on the 7" `800×480` touchscreen + `1920×1080` HDMI display, and
- **Mixxx hotcues `0–7` = Performance Hot Cues `A–H`**, **Mixxx hotcues `8–35` = Memory Cues `9–36`**,

these features drop straight into `rpi-dj-core` and `rpi-dj-ui` **with zero C++ Mixxx UI patching**.

---

## 2. Source Files in `G:\PulseCrate-AI`

| File | Role | Reusable in `RPi-DJ`? |
|---|---|---|
| `G:\PulseCrate-AI\backend\tracksense_engine.py` | **Core engine**: `compute_fluid_keys()`, `detect_vocal_lead_in()`, `enrich_tracksense_sections_and_magic_cues()`, `generate_magic_cue_points()`, `learn_preset_from_rekordbox_xml()`, `SECTION_COLORS` | **Yes — copy directly into `rpi-dj-core`** (pure Python + `numpy` + `scipy` + `librosa`, no PyTorch/GPU needed!) |
| `G:\PulseCrate-AI\backend\config.py` | `CAMELOT_MAJOR`, `CAMELOT_MINOR`, `PITCH_CLASSES`, `ANALYSIS_SR = 44100` | Copy constants into `rpi-dj-core` |
| `G:\PulseCrate-AI\backend\db.py` | SQLite schema (`tracks` table + JSON columns for `key_segments_json`, `sections_json`, `cue_points_json`) | Read directly or mirror schema in `rpi-dj-core` |
| `G:\PulseCrate-AI\backend\rekordbox_exporter.py` | Exports Hot Cues `A–H`, Memory Cues, and `[FluidKey 11A->4A]` comments | Reference for cue-to-Mixxx mapping |
| `G:\PulseCrate-AI\backend\server.py` | REST API (`/api/tracks`, `/api/magic_cues/presets`, `/api/magic_cues/apply_preset`, `/api/magic_cues/learn_xml`) | Optional LAN sync from `FP-3090` (`http://192.168.0.29:8765`) |
| `G:\PulseCrate-AI\frontend\index.html` | Reference UI for Fluid Key bottom waveform ribbon, `Longest/First/Last` key selector, `🎤⇤` vocal pickup tags, and Magic Cue preset switcher | Reference for `rpi-dj-ui` QML components |
| `G:\PulseCrate-AI\data\pulsecrate.db` | Pre-analyzed SQLite database (`296` tracks already analyzed on RTX 3090) | Can be copied directly onto the Pi 5 USB/SSD |
| `G:\PulseCrate-AI\data\exports\rekordbox_pulsecrate.xml` | Pre-generated Rekordbox XML with Fluid Keys + Magic Cues | Directly importable if `RPi-DJ` reads Rekordbox XML |

---

## 3. Recommended Integration Architecture for `RPi-DJ` (Two-Tier)

Because the Raspberry Pi 5 has a **2 GB RAM budget** and should prioritize low-latency audio during live gigs, use a **two-tier strategy**:

### Tier A (Recommended for Live Gigs): Pre-Analyzed Metadata Ingestion (Zero Pi CPU/RAM Overhead)
1. Analyze tracks on the Windows RTX 3090 (`G:\PulseCrate-AI`) or M2 Pro Mac Mini (`PulseCrate AI.app`) where 4-stem `htdemucs` separation runs on GPU.
2. Sync `pulsecrate.db` (or export per-USB JSON sidecar / Rekordbox XML) onto the Pi 5 music drive, or pull over LAN from `http://192.168.0.29:8765/api/tracks`.
3. `rpi-dj-core` matches tracks by `(file_name, duration_sec)` or audio path relative to the mounted USB root, then:
   - Hydrates `rpi-dj-ui` (Fluid Key ribbon, 14-class section colors, True Energy `1–10`, Vocal Lead-In badges).
   - Writes Hot Cues `0–7` and Memory Cues `8–35` into Mixxx's `mixxxdb.sqlite` `cues` table (or via engine bridge commands on track load).

### Tier B (Optional Standalone Pi 5 Fallback): On-Device Analysis in `rpi-dj-core`
If a DJ plugs in an unanalyzed USB stick directly into the Pi 5:
- **Do NOT run `htdemucs` on Pi 5** (too heavy for 2 GB RAM).
- Instead, run `tracksense_engine.compute_fluid_keys()` directly on the **full-mix mono audio** (pass `bass_mono = mix_mono`, `other_mono = mix_mono`). It only uses `scipy` + `librosa` at `11,025 Hz` and runs in ~1–2 seconds per track on a Pi 5 background worker thread with low memory.

---

## 4. Feature-by-Feature Porting Guide

### 4.1 Fluid Key (`compute_fluid_keys`)
**Algorithm (already implemented in `tracksense_engine.py:91-260`):**
1. Downsamples harmonic signal (`0.60 * bass + 1.0 * other`, or full mix on Pi fallback) and sub-bass (`32–220 Hz`) to `11,025 Hz`, computes CQT chroma.
2. Scores all `24` keys per bar using a 3-bar context window `[b-1, b, b+1]`.
3. Collapses each Major key and its Relative Minor (`C ↔ Am`, 12 Camelot numbers `1..12`) into one diatonic state during bar-sequence optimization so chord loops never flip between `8B` and `8A`.
4. Runs exact Semi-Markov Minimum-Dwell Dynamic Programming (`min_segment_bars = 8`, `change_penalty = 0.55`).
5. Resolves each phrase's Minor (`A`) vs Major (`B`) mode from bass-root cadence and tonic triad weight.

**Output JSON structure per track:**
```json
{
  "camelot_key": "11A",
  "key_first_camelot": "11A",
  "key_last_camelot": "4A",
  "has_key_change": true,
  "key_segments": [
    {
      "start_sec": 0.0,
      "end_sec": 124.5,
      "start_bar": 0,
      "end_bar": 64,
      "bars": 64,
      "camelot": "11A",
      "musical_key": "F#m",
      "confidence": 0.82
    },
    {
      "start_sec": 124.5,
      "end_sec": 248.0,
      "start_bar": 64,
      "end_bar": 128,
      "bars": 64,
      "camelot": "4A",
      "musical_key": "Fm",
      "confidence": 0.79
    }
  ]
}
```

**How to wire into `RPi-DJ`:**
- **`rpi-dj-ui` `DECKS` tab (800×480) & HDMI (1920×1080):**
  - Render `key_segments` as a thin color-coded horizontal ribbon along the bottom of the overview/needle waveform (just like `frontend/index.html`).
  - As Mixxx reports live playhead position (`playposition * duration`), look up the active `key_segment` and display the **live current key** on the deck header (plus an indicator like `11A → 4A` when `has_key_change == true`).
- **`rpi-dj-ui` `BROWSE` tab (800×480):**
  - Add a **Key Mode** toggle (`Longest` / `Mix-In (First)` / `Mix-Out (Last)`) and a **`Key Changes`** filter pill so the DJ can match the *outgoing* key of Deck 1 (`key_last_camelot`) to the *incoming* key of Deck 2 (`key_first_camelot`).

---

### 4.2 14-Class Song Structure + Vocal Lead-In Protection *(Updated 2026-12-08)*
**14 Section Classes (`SECTION_COLORS` in `tracksense_engine.py:67-82`):**
`trim`, `intro`, `verse`, `pre_chorus`, `chorus`, `post_chorus`, `buildup`, `drop`, `break`, `breakdown`, `bridge`, `groove`, `instrumental`, `outro` + boolean `has_vocals`.

**Critical Accuracy Fixes (Synced in `G:\PulseCrate-AI\backend\tracksense_engine.py` & `pulsecrate.db`):**
- **Bar-Level Vocal-Onset Sub-Splitter (`_split_segments_on_vocal_onsets`):** Sub-splits long merged `Intro`/`Groove`/`Breakdown` blocks on the exact bar downbeat where singing begins (75th-percentile 50 ms vocal RMS per bar + 1-bar breath bridging), eliminating late `"Verse"`/`"Vocals"` labels (`426` vocal sections pickup-snapped across 296 tracks).
- **Extended Vinahouse Outro/Intro Melodic-Decay Pass (`other_mono`):** Uses melodic/synth lead energy (`other_mono`) + vocal absence to classify trailing non-vocal drum+bass DJ outros (last 18–28% of track) as **`Outro`** and leading bare beats (first 24%) as **`Intro`** — eliminating fake late `"Buildup 2"` / `"2nd Drop"` markers (`251/296` clean Outros, `0` late orphan buildups).
- **Orphan Buildup Elimination:** A `Buildup` is only kept if immediately followed by a real `Drop` or `Chorus`; any trailing buildup before an Outro is merged into `Outro`.

**Vocal Lead-In Protection (`detect_vocal_lead_in`):**
- Checks the 4 beats before every vocal section on the vocal stem envelope.
- If singing starts on a pickup beat before the downbeat, records `vocal_lead_in_beat_sec` / `vocal_lead_in_bar_sec` and snaps the Magic Cue back to the pickup so triggering the cue on the FLX-10 pads never clips the first syllable.

---

### 4.3 Magic Cue Points → Mixxx `cues` Table Mapping
`generate_magic_cue_points()` outputs up to 8 performance Hot Cues (`A–H`, indices `0–7`) plus Mix-In / Mix-Out / structural points, with 3 built-in presets:
- `algoriddim_club` (`TrackSense Club A–H`): Mix In, First Vocal (with lead-in), Buildup, Drop 1, Breakdown, Drop 2, Mix Out, Outro.
- `mix_points`: Phrase-aligned Mix-In, Drops, Mix-Out.
- `vocal_sections`: Vocal entry points with pickup protection.

**Mapping into Mixxx (`mixxxdb.sqlite` `cues` table) for `RPi-DJ`:**
Remember Mixxx stores cue positions in **frames × 2 (stereo samples at track sample rate)** (`position = int(round(time_sec * sample_rate)) * 2`), and RGB colors as `0xRRGGBB` integer:
- **Hot Cues `A–H` (`cue["index"]` `0..7`)** → Mixxx `type = 1` (Hotcue), `hotcue = 0..7` (directly triggers FLX-10 Performance Pads `1–8`!).
- **Section / Mix-In / Mix-Out Memory Cues** → Mixxx `type = 1`, `hotcue = 8..35` (matches `RPi-DJ`'s decided convention: **Memory Cues = Mixxx hotcues `9–36`** in 1-based UI numbering!).
- **Labels**: Preserve short labels (`"Mix In"`, `"Drop 1"`, `"🎤⇤ Verse 1"`, `"Mix Out"`) for the `CUE/GRID` tab on the 7" touchscreen.

**Example SQLite upsert snippet for `rpi-dj-core`:**
```python
def write_pulsecrate_cues_to_mixxx(conn, mixxx_track_id: int, sample_rate: int, hot_cues: list[dict], sections: list[dict]):
    """
    Writes PulseCrate Magic Cues into Mixxx's `cues` table:
      - hotcue 0..7  -> Performance Pads A..H (FLX-10)
      - hotcue 8..35 -> RPi-DJ Memory Cues (9..36)
    """
    cur = conn.cursor()
    # Optional: only populate if track has no user-edited cues yet
    existing = cur.execute("SELECT COUNT(*) FROM cues WHERE track_id = ? AND hotcue >= 0", (mixxx_track_id,)).fetchone()[0]
    if existing > 0:
        return

    for cue in hot_cues[:8]:
        pos_samples = int(round(float(cue["time_sec"]) * sample_rate)) * 2
        rgb = (int(cue.get("r", 255)) << 16) | (int(cue.get("g", 180)) << 8) | int(cue.get("b", 0))
        cur.execute(
            "INSERT INTO cues (track_id, type, position, length, hotcue, label, color) VALUES (?, 1, ?, 0, ?, ?, ?)",
            (mixxx_track_id, pos_samples, int(cue["index"]), cue["name"], rgb),
        )

    # Map major sections to Memory Cues (hotcue 8..35)
    mem_slot = 8
    for sec in sections:
        if mem_slot > 35:
            break
        pos_samples = int(round(float(sec["start_sec"]) * sample_rate)) * 2
        hex_c = sec.get("color", "#3878FF").lstrip("#")
        rgb = int(hex_c, 16)
        label = sec.get("label", sec.get("type", "Section")).title()
        if sec.get("has_vocal_lead_in"):
            label = f"V⇤ {label}"
        cur.execute(
            "INSERT INTO cues (track_id, type, position, length, hotcue, label, color) VALUES (?, 1, ?, 0, ?, ?, ?)",
            (mixxx_track_id, pos_samples, mem_slot, label, rgb),
        )
        mem_slot += 1
    conn.commit()
```

---

### 4.4 True Dancefloor Energy (`1–10`) & Drop/Bass-Bounce Metrics
In `pulsecrate.db` (`tracks` table), each track also includes:
- `energy_score` (`1.0–10.0` calibrated dancefloor energy — fixes Mixed In Key's unreliable energy rating)
- `bpm`, `drop_impact`, `bass_bounce`, `vocal_density`

Surface `energy_score` in `rpi-dj-ui`'s `BROWSE` tab (sort/filter by Energy `7+` for peak-hour crates) and on the `DECKS` info header.

---

## 5. Step-by-Step Porting Checklist for the `RPi-DJ` Agent

1. **Decide Metadata Source (resolves Open Decision #4 in `HANDOFF.md`)**:
   - Adopt **PulseCrate-AI SQLite (`pulsecrate.db`) + Rekordbox `export.pdb`/XML** as the dual metadata backend in `rpi-dj-core`.
2. **Copy Core Module**:
   - Copy `G:\PulseCrate-AI\backend\tracksense_engine.py` into `rpi-dj-core/analysis/tracksense_engine.py` and inline the 4 constants from `backend/config.py` (`ANALYSIS_SR`, `CAMELOT_MAJOR`, `CAMELOT_MINOR`, `PITCH_CLASSES`).
3. **Add `pulsecrate.db` Reader / LAN Sync in `rpi-dj-core`**:
   - Read `tracks` (`file_path`, `camelot_key`, `key_first_camelot`, `key_last_camelot`, `has_key_change`, `key_segments_json`, `sections_json`, `cue_points_json`, `energy_score`, `bpm`).
   - Optionally sync over LAN from `http://192.168.0.29:8765/api/tracks` when the Pi 5 is on home Wi-Fi/Ethernet.
4. **Wire Mixxx Cue Sync**:
   - On library scan or deck load, populate Mixxx `cues` slots `0..7` (FLX-10 Hot Cues) and `8..35` (Memory Cues) when a track has no manual cues yet.
5. **Wire `rpi-dj-ui` (PyQt6 Qt Quick)**:
   - `DECKS` + HDMI waveform: draw `key_segments` Fluid Key ribbon + 14-class section markers + live playhead key badge.
   - `BROWSE` tab: add `Energy`, `Key Mode (Longest / Mix-In / Mix-Out)`, and `Key Changes` filters.
   - `CUE/GRID` tab: expose Magic Cue preset switcher (`TrackSense Club`, `Mix Points`, `Vocal Sections`) via `tracksense_engine.generate_magic_cue_points()`.
6. **Verify on Pi 5**:
   - Confirm `rpi-dj-core` stays well within the 2 GB RAM budget (Tier A SQLite/JSON ingestion uses `< 15 MB` RAM).
