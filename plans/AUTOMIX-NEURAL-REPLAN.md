# Automix 2.0 re-plan: Neural Mix (stems) + Crossfader FX + Phrase Sync on TrackSense sections

2026-12-08. User, after listening to the first continuous Automix run: "the transition is not clean at all.
What about Neural Mix that we ported over earlier? Since these tracks are pre-processed on this PC with
RTX-3090, we could use Neural Mix with 3 or 4 stems to crossfade one song to another as seamlessly as
possible. Re-visit AutoMix, Neural Mix, Crossfader FX, Phrase Sync in depth again to re-plan how to make
Automix much smarter ... without abrupt jump or clashing beats."

Status: PLAN, waiting for the user's go. Nothing in this file is implemented yet.

---

## 1. What you heard, and why (evidence from the run, 18:01-18:20 Pi time)

| # | Plan the director chose | What it means |
|---|---|---|
| 1 | D1->D2 **CUT 0 bars**, A "Drop 4" @350 s -> B "Drop 3" | hard switch from one full drop into the *middle* of the next song |
| 2 | CUT, Drop 5 -> Drop 1 @247 s | same |
| 3 | VOCAL SUSTAIN 8 bars, Verse 5 -> Instrumental | the only blend; with EQ only, A's vocal + B's music overlap |
| 4-6 | CUT, Drop -> Drop | same as 1 |

Root causes, in order of how much they hurt:

1. **Wrong in-point.** `mpl.suggest_in_sections` scores B's sections by "fit" with A's out-section, so a Drop
   out-section picks a Drop in-section in the *middle* of B. A DJ brings B in at its **intro**. These tracks
   have DJ-friendly intros: per-bar stem activity (PC stem waveforms, below) shows "VKEY" has **13 bars of
   drums only** (no bass, no vocals) and "CO DON QUA..." **7 bars drums only + a vocal pickup in bar 8**.
2. **Wrong out-point.** `auto_out_section` takes "the first calm section in A's last 45 %", else the *last
   section that fits*. In this library (Vinahouse, all 140 BPM, 6A, energy 8) almost everything late is
   "Drop", so it lands on a mid/late drop and cuts A off early or mid-phrase.
3. **The style chooser falls back to CUT.** `_style_auto`: drop + drop -> `cut` (EQ) / `drum_cut` (stems).
   CUT is a deliberate hard switch: exactly the "abrupt jump" you heard. Automix should almost never cut.
4. **EQ cannot separate what clashes.** Without stems, two kicks, two basslines or two vocals overlap
   whenever both decks are up. EQ low-cut removes kick *and* bass together; mid-cut removes vocals *and* chords.
5. **The weaker TrackSense is used.** The core re-derives sections on the Pi with the *stem-free* rules
   (`rules.analyze` on features .pkl). The library already carries the 3090's **stem-based** sections (with
   real `has_vocals`) and a 720-bin **4-stem waveform** per track. Automix ignores both.
6. **Phrase length is 16 beats.** `phrase_snap` snaps to 4-bar lines. Vinahouse phrases are 8 bars (32 beats)
   with 16/32-bar sections; a mix that starts on a 4-bar line can still start mid-phrase.

What was *fine*: audio engine (0 new overloads in 19 min), track loading, sync (same BPM), jog waveforms
re-uploaded on every load, Smart Match key/tempo picks (all 6A / 140).

Not yet measured (must be, before we trust any style): **beat alignment during an overlap**. "Clashing
beats" can also mean B's downbeat is off by a beat or more (grid/downbeat error). Plan step P1.4 adds a
meter for it.

## 2. What "professional" means for this library

Your crate is Vietnamese house / Vinahouse remixes: one tempo (140), one key (6A), energy 8, built from 8-bar
phrases, drums-only intros, vocal pickups one bar before a phrase, drops that run to the end. A pro mix of
two such tracks, which we copy:

1. **Mix in under A's last phrase group:** B's drums-only intro starts on A's phrase line (bar 1 of an
   8-bar phrase), 16 or 32 bars before A's final drop/vocal ends.
2. **Never two basslines:** B's bass is held back; at one downbeat (a phrase line) A's bass goes out and B's
   comes in. That swap is the moment the mix "changes song".
3. **Never two vocals:** A's vocal is out (faded or echo-thrown) **before** B's first vocal pickup bar.
4. **Never two full drum kits for long:** kicks can double for at most a phrase while levels cross; hats/
   percussion are fine.
5. **Land B's first drop on A's phrase line** so the energy peak arrives where the ear expects it.
6. **Exit A on a phrase line**, never mid-phrase; the tail (echo/reverb on A's vocal or melody) rings out
   over B's next phrase.

## 3. The four building blocks, re-examined

### 3.1 TrackSense sections -> "mix zones" (new layer)

Keep TrackSense sections for labels/UI, but plan transitions on **per-bar stem activity**, which the 3090
already gave us: `library.json` -> `waveform.bands.{drums,bass,other,vocals}` (720 bins, ~0.4 s per bin =
about 4 bins per bar at 140 BPM). From it, per bar: `D, B, O, V` levels (0-255), normalised per track.

New pure function `zones(track)` (rpidj_analysis/zones.py), bar-indexed on the phrase grid:
- **IN zone (B):** longest run from the start (after leading silence) of bars with drums present, bass
  < 15 % of the track's bass p90 and vocals < 15 % of the vocal p90; snapped down to whole phrases (8 bars).
  Plus `b_first_vocal_bar`, `b_first_bass_bar`, `b_first_drop_bar` (first bar where bass + drums are both
  full).
- **OUT zone (A):** the last bar where vocals are present (`a_last_vocal_bar`), A's last phrase line before
  the music ends (`music_end`), and any outro run (drums-only bars at the end, the mirror of the IN zone).
- **Phrase grid:** 8-bar phrases anchored at the PC grid's downbeat + `phrase_offset_beats` (the PC value,
  not the Pi's). Validate: a big energy change (stem sum) should fall on phrase lines; if most do not, shift
  the anchor by 1-7 bars to the best fit and flag the track.

Tracks without PC data (Pi-analysed on the go) fall back to today's Pi sections + EQ recipes.

### 3.2 Phrase Sync (timing rules)

- Snap everything to **8-bar phrase lines** (32 beats), not 4-bar.
- Choose A's mix start `t0` so that **B's swap bar** (its first bass/drop bar) lands on an A phrase line
  and A's vocal is already out by then: `t0 = swap_line - in_zone_len`.
- Pick the latest such `t0` that still leaves the whole IN zone before A's music ends (A plays as much of
  itself as possible).
- Start B with quantize + sync (as now); B's `playposition` is cued to its IN zone start on a downbeat.

### 3.3 Crossfader FX (djay-style transition recipes), rewritten for Automix

One recipe table (`mpl.PROFILES`) with **two output adapters**: stem volumes (Mixxx 2.6 stem decks) and EQ
(Mixxx 2.5 / MP3). New recipes are bar-based (beat 0 = mix start), driven by the zones above:

| Recipe | When | A | B |
|---|---|---|---|
| **INTRO BLEND** (default) | B has an IN zone >= 8 bars | vocals out by `swap - 1 bar` (echo-throw on last word); other fades over the zone; drums out 1 phrase after swap; bass OUT at swap | drums in at 0 (rising over 2 bars); bass IN at swap (one downbeat); other in from swap; vocals from its own first vocal bar |
| **DRUM SWAP** (stems) | B has no IN zone, both in drops | vocals + other fade over 8 bars before swap; drums + bass out at swap | drums + bass in at swap; other/vocals as written |
| **ECHO OUT** | no zone fits, tempo gap > stretch limit, or key clash | echo on A (vocals only with stems) then A out on a phrase line | B starts at its IN zone / phrase line |
| CUT | never chosen by Automix; manual MIX NOW only | | |

EQ adapter (Mixxx 2.5): bass = low EQ, vocals/other = mid EQ (shared, so INTRO BLEND keeps A's mid until
`a_last_vocal_bar` and B's mid low until its first vocal bar), drums = channel volume + high EQ. Still much
better than today because the *timing* comes from the stem data (no overlap of the clashing parts in time).
Stem adapter (Mixxx 2.6): each row maps to `[ChannelN_StemM],volume`, true Neural Mix.

Pro Club FX (beat FX) are **optional accents**, not the transition: e.g. REVERB UP or ECHO on A's vocal at
the throw-out. Only after the clean recipe passes listening.

### 3.4 Neural Mix (stems): what it takes on the Pi

- Mixxx 2.5 (what the Pi runs) has **no stem decks**. Stems are in the **2.6 line**, still beta/unreleased
  as far as we can see (latest stable is 2.5.6, March 2026). So live Neural Mix = a pinned 2.6 beta arm64
  build (already planned in `docs/research/mixxx-stems-rpi5-flx10.md`, bench gate **V7**).
- **Full-length stems do not exist yet.** PulseCrate kept only **42 s previews** (`G:\PulseCrate-AI\data\
  stems_preview`, 298 tracks, 1.4 GB). New PC job: run htdemucs (4 stems) on the RTX 3090 for the whole
  crate, pack NI `.stem.mp4` (master + drums/bass/other/vocals, AAC), ~5x the MP3 size, plus per-bar stem RMS
  into the analysis DB. Runtime on the 3090: to be measured; estimate about 1-2 h for 300 tracks.
- 3-stem mode (drums / bass / vocals+other) is just the 4-stem file with "other" tied to "vocals" or "bass"
  in the recipe (`three_stem` flag already exists in the director).
- Pi risk (V7): two stem decks = 16 decoded channels; keylock runs the time-stretcher on all of them. This
  crate is all 140 BPM, so keylock rarely stretches, but V7 must still test +-6 % with keylock on, plus
  RAM (Mixxx RSS is ~1.1 GB today, ~440-560 MB free).

## 4. Plan, with gates

**P1: Smarter Automix on the current Pi (Mixxx 2.5, EQ).** No new engine, a few days of work.
1. `zones.py` (3.1) + unit tests on 20 library tracks (expected IN zones checked by eye on the waveform).
2. Planner: Automix uses zones + 8-bar phrase lines (3.2); in-point = B's IN zone; out-point = latest
   phrase line that fits; recipe chooser (3.3); CUT removed from Automix.
3. Director: EQ adapter for INTRO BLEND / ECHO OUT, single-downbeat bass swap.
4. **Alignment meter:** during every overlap, log `beat_distance` A vs B every 50 ms -> "phase error ms"
   per mix; a mix with > 20 ms median error is a grid problem, not a recipe problem. Fix grids before recipes.
5. Use the PC grid/downbeat (`grid_source`) consistently in planner and Mixxx (one source of truth).

**P2: Listen before deploying (PC, RTX 3090, no Pi needed).** `t-mpl0` render tool: for each pair from the
session above (and 10 more), render 30-60 s WAVs of the *same* transition three ways: (a) today's director,
(b) P1 EQ recipe, (c) 4-stem recipe (Demucs on the 3090 over the overlap window). You listen and pick.
**Gate G1:** (b) clearly better than (a) -> deploy P1 to the Pi and repeat the 60-min Automix run.
**Gate G2:** (c) clearly better than (b) -> start P3.

**P3: Real Neural Mix on the Pi (Mixxx 2.6 stem decks).**
1. 3090 batch: full-length htdemucs -> `.stem.mp4` + per-bar stem RMS for the crate (resumable job).
2. Build pinned Mixxx 2.6 (beta tag) for arm64 off-device; carry our patches / patch-free bridge mapping;
   verify CO names (`stem_count`, `[ChannelN_StemM],volume|mute`).
3. Bench V7 on the Pi: two stem decks, keylock on, 60 min Automix, 0 overloads, RAM headroom, FLX-10 mapping
   + jog waveforms (jogd reads Mixxx analysis: check stem tracks still get a waveform).
4. Director stem adapter on; FLX-10 TRACK SEPARATION (VOCAL / INST / DRUMS) buttons -> stem mutes.
5. Keep the 2.5 image as fallback; the library keeps MP3s, so EQ recipes still work on it.

## 5. Decisions needed from you

1. Go with P1 + P2 now (smarter timing on the current Pi + side-by-side listening renders on this PC)?
2. Start the full-length stem batch on the 3090 now (it runs unattended; P2's (c) and all of P3 need it)?
3. OK to try a Mixxx **2.6 beta** build on the Pi later (P3), with 2.5 kept as the fallback image?

---

## 6. Gap review: the other agent's updated handoffs (both edited 2026-12-08 11:32) vs what the Pi runs

| Handoff item | Status on the Pi | Action |
|---|---|---|
| TrackSense fixes in `pulsecrate.db` (vocal-onset splitter, Vinahouse Outro/Intro pass: 251/296 real Outros, orphan buildups removed) | **Not on the Pi.** `library.json` was deployed before the db update (VKEY: Pi has no outro, db has `outro@241`). And Automix doesn't read library sections at all: it re-derives stem-free sections with `rules.analyze`. | Redeploy library (`tools/deploy_library.py`); planner reads library sections (+ `has_vocal_pickup`, `vocal_lead_in_beat_sec`) |
| `energy_mode="high_energy"`: exit A in the last 8/16 bars of its real last Drop/Chorus; enter B 8/16 bars before its first Drop/Chorus/vocal hook | **Missing.** Ours: "first calm section in A's last 45 %" + fit-scored B section (picked mid-track drops) | Port `plan_automix_transition` out/in logic (`automix_planner.py:577-700`) |
| Never cut on non-stem tracks; equal-power (cos/sin) + isolator EQ, bass swap on a downbeat | **Missing.** `_style_auto` chooses CUT for drop->drop (5 of 6 mixes) | Automix never picks CUT; equal-power on channel volume (we keep the crossfader manual: the hardware fader would fight automation) |
| Phrase Sync with 8-bar phrases (`compute_phrase_sync_offset`, `phrase_bars=8`) | **Partial.** Ours snaps to 16 beats (4 bars) | Switch to 8-bar phrase lines |
| 7 Neural Mix profiles + `build_stem_envelopes` + stem clash guard | **Ported** (`mpl.PROFILES`, `stem_automation`, director stem output) but only reachable with stem decks | Becomes live with 2.6 + `.stem.mp4` |
| Stem-routed echo (only Other + Vocals of A) | **Missing**; needs 2.6. Note: 2.6 per-stem FX is the stem's *QuickEffect* slot, not an effect unit, so "Echo only on stems 3+4" must be done with the stem quick effects or by echoing the deck while ducking A's drum/bass stems. Verify on the build. | After 2.6 is up |
| Pro Club LOW CUT ECHO / HPF ECHO tails | Effects installed; not wired. Use unit 4 (unit 1 belongs to the FLX-10 FX section) and look them up by ID like Mixxx Echo | Optional accent after listening |
| "Mixxx 2.5+ native `.stem.mp4` support" | **Incorrect claim.** 2.5 has no stem engine; stems = 2.6 line. This is why stems weren't playable. | 2.6 beta build started 2026-12-08 18:44 Pi time |
| Full-length stems on the 3090 (`prepare_full_track_stems`, ~1.8 s/track) | **8 of 298 tracks** done (`data/stems_preview/full_stems`, 4 MP3 each, ~37 MB/track) | Batch the rest, then pack NI `.stem.mp4` (Mixxx 2.6 plays that container, not loose MP3s) |
