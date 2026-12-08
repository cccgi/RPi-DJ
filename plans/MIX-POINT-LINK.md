# Mix Point Link, done properly: pick an out-section and an in-section on the FLX-10, the unit mixes

**Date:** 2026-12-07 · **Status:** proposal, needs user OK (and D1 = bridge patch 0005)

User, 2026-12-07: *"I can use the Mix Point Link buttons on the left deck to choose any song section I want to mix
out from, and use the Mix Point Link from right deck to choose any section of next song to mix in from, and then
Mixxx will seamlessly mix from last deck to right deck, beatmatch and all, as professionally as possible, without
any clashing beat."*

## 1. What Pioneer's version does, and why it feels clumsy

rekordbox 7 + FLX-10 ([rekordbox FAQ](https://rekordbox.com/en/support/faq/mixpoint-link-6/), FLX-10 manual):
- You must have **hot cues or memory cues already set** on both tracks (pre-gig prep).
- MIX POINT SELECT ◀▶ steps through those cues. Confusingly, the *incoming* deck's buttons also pick the out-point
  on the *playing* deck (reviewers call this "a bit strange").
- MIX POINT LINK arms it. When the playing track reaches the out-point, the next track **just starts** at its
  in-point. That is all: no tempo, phrase, EQ or volume handling. Optional "Silent" mode mutes the next deck up to
  its in-point.

Mixxx has nothing like it. AutoDJ only crossfades between intro/outro markers, with no bar/phrase alignment and no
EQ.

## 2. Our version in one paragraph

The Song Map from the analyzer (or from the PC/3090 pass) already knows every track's sections: intro, build,
drop, vocal, breakdown, outro, on a 16-beat phrase grid. It also knows the key per phrase, energy and vocals. So:
- **no pre-gig cue setting at all**: sections are the mix points;
- **each deck's own buttons pick its own section**: left picks OUT, right picks IN;
- **LINK arms it**, and our transition director does what a good DJ would do: tempo, phrase-aligned start, bass swap,
  volume/EQ curves, and a safe fallback if something does not fit.

## 3. Controls (FLX-10 hardware first, touchscreen mirrors it)

Each deck: **MIX POINT SELECT ◀ / ▶**, **MIX POINT LINK** (with LED), **CUE/LOOP CALL ◀ / ▶**, plus SHIFT.

| Action | Outgoing deck (playing, e.g. left) | Incoming deck (loaded, e.g. right) |
|---|---|---|
| **SELECT ◀▶** | Step through the **remaining** sections of this track: "OUT · Breakdown 3:12 · 16 bars", "OUT · Outro 4:40 · 32 bars". Default = the auto Mix Out | Step through sections of the new track: "IN · Intro 0:00 · 32 bars", "IN · Drop 1 1:04". Default = auto Mix In (intro) |
| **SHIFT + SELECT ◀▶** | Step through **suggested** sections only, ranked by fit (key at *that* phrase, energy, vocal overlap) | Same, ranked against the chosen out-section |
| **LINK** (press) | Arm / disarm. LED on = armed. Either deck's LINK works | same |
| **LINK** (long press) | Cycle transition style: AUTO → BLEND → BASS SWAP → ECHO OUT → CUT | same |
| **SHIFT + LINK** | **"Mix now"**: ignore the chosen out-point; start the transition at the next phrase boundary (≤ 16 beats). The panic button | same |
| **CUE/LOOP CALL ◀▶** | unchanged (normal cue/loop call) | unchanged |
| **Any fader / EQ / filter / crossfader touch** during a running transition | **That control is handed back to you at once** (soft takeover); the director keeps doing the rest. Touch the crossfader = you take over the whole blend | same |

What you see:
- **Touchscreen deck view:** the Song Map band highlights the chosen OUT section (left) and IN section (right), with a
  fit badge (KEY 8A→9A ✓, ENERGY 7→7, VOCALS clash ⚠) and a countdown "MIX IN 24 BARS".
- **On-jog display (cheap MIDI path, see `docs/research/flx10-jog-display-and-ring.md`):** the **cue-point needle**
  jumps to the chosen section on each deck, so you see where you are going without looking at the screen.
- **Jog ring (white only):** steady = armed; flashing faster over the last 4 bars before the transition starts.
- **HDMI browser:** while armed, the detail panel shows both Song Maps aligned bar-for-bar (where A's out-section sits
  against B's in-section).

## 4. The transition director: "no clashing beats" rules

Runs in the core (Python) on our engine bridge. All timing is in **beats of the outgoing deck**, not wall-clock, so
jitter cannot misalign anything (see §5).

1. **Tempo.**
   - The incoming deck syncs to the outgoing one (Mixxx `sync_enabled`, outgoing = leader).
   - Half/double time is handled (e.g. 87 ↔ 174 BPM).
   - If the tempo gap is more than ±8 %, a straight blend would sound stretched. In that case the director picks
     ECHO OUT or CUT, or ramps the tempo over the blend if you chose BLEND.
2. **Phase, bar and phrase.**
   - B's chosen section starts **on a downbeat that lands on a phrase boundary of A** (16-beat grid from the Song
     Map; 32 bars when both sections allow it).
   - The trigger is sent about one beat early with Mixxx **quantize on**. Mixxx then snaps the start onto the exact
     beat in phase, and the director picks *which* beat.
   - Result: drops land on drops and phrases stay square.
3. **Length.** Blend length = the shorter of the two sections, rounded down to 8/16/32 bars. The default is 16. A
   blend never runs past A's last beat; Silent-mode style, B is muted until its in-point.
4. **Never two basslines.**
   - B starts with its low EQ killed.
   - At the middle phrase boundary of the blend there is a one-beat **bass swap**: A low off, B low on.
   - The volume and high/mid curves follow the chosen style.
5. **Never two kicks at full level.** If both sections are drop-class (full drums), the blend is shortened to
   8 bars and B's lows stay killed until the swap.
6. **Key at the actual phrases.**
   - The fit check uses the **phrase key at A's out-section vs B's in-section**, not the tracks' overall keys. This is
     what the ported Phrase Key gives us that rekordbox cannot.
   - If the keys clash, you get a ⚠ and SHIFT+SELECT offers better sections.
   - If you still link, AUTO switches to a short CUT or ECHO OUT, where key matters little.
   - An optional ±1 semitone key shift is available with key lock.
7. **Vocals.** If both sections carry vocals, you get a ⚠. AUTO then dips B's mids until A's vocal phrase ends.
8. **Energy.** Ranking in SHIFT+SELECT prefers an IN section within ±1 energy of the OUT section, or a deliberate
   step up if you are building.

Transition styles:
- **BLEND:** volume crossfade + bass swap.
- **BASS SWAP:** volumes stay up; the EQ swap does the work.
- **ECHO OUT:** A gets an echo tail over its last bar and B drops in on the next downbeat.
- **CUT:** an instant swap on a downbeat, e.g. drop into drop.
- **AUTO:** picks the style from the two section types:
  - outro → intro: BLEND 32;
  - breakdown → intro: BASS SWAP 16;
  - drop → drop: CUT;
  - a key clash or a tempo gap over 8 %: ECHO OUT.

Afterwards A is stopped. Its EQ/volume are restored for the next track, and its deck becomes the new incoming deck.
On a 4-deck setup the same works between any playing deck and any loaded deck.

## 5. Can the Pi do this without hiccups?

- **CPU:** one 50 Hz loop in the core plus a handful of control changes per beat. That is well under 1 % of one
  core, and it never touches the audio thread.
- **Timing:** the only sample-exact part (where B starts) is done by **Mixxx's quantize**, inside the engine. The
  director only has to send the command during the correct beat, a window of about 450 ms at 130 BPM. Fader/EQ
  curves sent at 50 Hz with ±20 ms jitter are inaudible.
- **Safety:**
  - if the core stalls or crashes mid-transition, Mixxx keeps playing whatever state it was in;
  - nothing is lost, and you finish by hand;
  - the director never changes master volume or anything on decks not in the transition.

## 6. What it needs

| Need | Status |
|---|---|
| Song Map (sections on a phrase grid) + phrase key + energy + vocals per track | Pi analyzer done (T0, "quick estimate" quality); PC/3090 PulseCrate export = better quality |
| Engine bridge (read beat position/BPM, set play/sync/quantize/seek/EQ/volume/filter/echo) | **Patch 0005 = decision D1**. This feature is the strongest reason to say yes |
| Exact MIDI notes of MIX POINT SELECT ◀▶, MIX POINT LINK (+ its LED), CUE/LOOP CALL ◀▶ | Pioneer's list (page 2) confirms the buttons exist on every deck; its PDF text layout is scrambled, so **confirm with `tools/capture_midi.py`** (5 min on the bench). Note: our current XML maps `9n 5E/5F` as BEAT JUMP, but the list suggests 5E/5F (press, long-press 70/71, SHIFT 61/62) may be MIX POINT SELECT. Verify before changing |
| Mapping change | The buttons go through to the core (bridge `ev:"hw"`), not to Mixxx controls |

## 7. How we prove it before a gig (no Pi needed for step 1)

1. **Offline on the PC (T-MPL0):**
   - plan transitions for 200 random track pairs from the 296 validation tracks, using the director logic;
   - render each mix to WAV with the same EQ/volume/tempo moves;
   - measure **beat clash** (onset cross-correlation of A and B during the blend), **bassline overlap** (two strong
     40-120 Hz sources at once) and **key-clash** rate.
   - Gate: 0 phase errors > 20 ms; 0 bassline overlap outside the swap beat; you listen to 10 random renders and
     approve.
2. **On the Pi (T-MPL1):**
   - 30 live transitions with Mixxx playing through the FLX-10, logging the alignment error of each start from
     Mixxx's beat distance;
   - 0 xruns.
3. **Mockup:** add the MPL panel to the touch Decks view and the HDMI aligned-Song-Map view, so you can try the
   button flow first.

## 8. Order of work

1. Capture the four button notes (bench, 5 min).
2. Director planner + offline renderer + T-MPL0 on the PC.
3. Mockup update.
4. After D1: bridge patch 0005, then the live director on the Pi (T-MPL1).

## 9. Port from PulseCrate "Automix 2.0 / Phrase" handoff (2026-12-08)

Source: `docs/RPI_DJ_AUTOMIX2_PHRASE_HANDOFF.md` + `docs/PHRASE_SYNC_LOOPING_AND_AUTOMIX2_SPEC.md`,
code `G:\PulseCrate-AI\backend\automix_planner.py`. User: "a few new features that we can port over
and use to improve our Mix Point Link & Automix".

Key idea: **Automix 2.0 = Mix Point Link with nobody pressing SELECT.** One director (`mpl.plan`),
two front doors: MPL (DJ picks sections) and Automix (planner picks sections + next track from queue
or Smart Match). Same automation, same rules, same tests.

| Feature | Verdict | Where it goes |
|---|---|---|
| Phrase Sync (`compute_phrase_sync_offset`) | TAKE. New live tool for hand mixing: SHIFT+SYNC on the FLX-10 = beat sync + jump the incoming deck so both hit the next phrase together. | core `phrase.py`; button TBD after MIDI capture |
| Phrase Meter ("BAR 5/8 · 8 bars → DROP") | TAKE. Cheap, big help on the 7" deck view and HDMI. | UI deck view |
| Phrase Loop 4/8/16 + Section Loop + exit loop on jump outside | TAKE. | CUE/GRID tab + FLX-10 loop pads (phrase-loop mode) |
| `camelot_compatibility` (0–100 + relation name + ±1/2 st key shift) | TAKE, replaces our yes/no key fit. Key shift = Mixxx `pitch_adjust` on the incoming deck (keylock on). | `mpl.fit_score`, browser key pill |
| `score_deck_b_candidates` "Smart Match" | TAKE as a BROWSE sort. Uses mix-out key → mix-in key, BPM, energy lift. | browser sort list |
| Tempo Blend (sync during mix, ramp back to native BPM over 8 bars after) | TAKE. Our plan left B at A's tempo forever. | `mpl.plan` tempo_mode |
| VOCAL CUT style (A mids down before B's vocal enters) | TAKE as a 6th style; AUTO picks it on vocal-on-vocal. | `mpl.automation` |
| DRUM SWAP | Live = same as BASS SWAP (no stems on the Pi). Name only. | – |
| `plan_automix_transition` section picking | MERGE into `mpl.plan` auto-pick (it is simpler than ours: no key check in style choice, no phrase snap of the out start). | `mpl.py` |
| Offline renderer (`render_transition_or_mashup_wav`) | SKIP on the Pi. Our `t_mpl0.py` already does this on the PC. | – |

Fixes needed when porting (found reading the code):
1. **Round the phrase-sync jump to whole beats** (better: whole bars). The handoff jumps by
   `delta_beats` as a float after `beatsync`; 7.98 beats would knock the beats 2 % off again.
2. **Don't drive the crossfader.** The DJ's hardware crossfader fights it. We automate channel
   volume + EQ with soft takeover (§4), crossfader stays where the DJ put it.
3. **Echo Out needs its own effect unit** (e.g. unit 4), not unit 1, which the FLX-10 FX section uses.
4. **Phrase sync needs a correct downbeat.** It anchors on section starts; on `pi-quick` tracks
   these come from our downbeat, which T-MPL0 found off by whole beats on ~50 % of tracks
   (fix in progress, `features._phrase_phase`).
5. `loop_start_position` units: samples ×2 (interleaved) in Mixxx 2.4; check on the Pi's build.
6. The handoff assumes HDMI 1920×1080 landscape; ours is 1080×1920 portrait. Its "Automix overlap
   strip" goes in the portrait HDMI view as a vertical pair of Song Maps.
7. Copy the functions, don't import the module: `automix_planner.py` imports numpy, scipy,
   soundfile and PulseCrate's config at the top.

## 10. Handoff v2: 4-stem / 3-stem Neural Mix profiles (2026-12-08)

User: "it's now updated with true 4-stems, 3-stems, and with NEURAL_MIX_PROFILES to improve our Mix
Point Link algorithms/mechanism further". New in `automix_planner.py`: `NEURAL_MIX_PROFILES` (7 djay-style
profiles, per stem a fall point/width for A and rise point/width for B), `build_stem_envelopes`
(4-stem or 3-stem curves + "clash guard" from per-bar stem RMS), `plan_automix_queue`, stem-routed echo.

**Blocker for live stems:** Mixxx stem decks (`.stem.mp4`, per-stem volume) arrive in **Mixxx 2.6**
(beta May 2025; changelog still marked unreleased). Our runtime contract is pinned to **Mixxx 2.5.0**
(`docs/DECISION-DEBIAN-MIXXX-BASELINE.md`, "no beta/nightly"). The handoff's "Mixxx 2.5+ native
stems" is wrong. Live stems = a separate track: 2.6 candidate qualification + Pi test of two stem
decks (BLUEPRINT already lists that gate) + full-length stem files (PulseCrate only keeps 42 s
previews) packed as NI stem.mp4 on the 3090 (~5x the MP3 size).

**What we take now, without stems (works on Mixxx 2.5):**
1. **Profile format = our automation format.** One table of per-part fall/rise points drives both
   EQ (today) and stem volumes (later). Our 5 styles become profiles; add VOCAL SUSTAIN, HARMONIC
   SUSTAIN, DRUM CUT, VOCAL CUT. EQ mapping: low <- bass curve, mid <- vocals curve when A or B
   has vocals in the window, else other, high <- drums (hats). On EQ only, ~4 of the 7 sound different;
   the menu shows only the ones that do.
2. **Clash guard from stored data, not live audio.** On the PC, Demucs is already run per track:
   save **per-bar activity of vocals / bass / drums / other** into analysis.db (4 bytes per bar,
   ~1 KB per track). The Pi director then times the moves to the actual bar where B's singer comes in,
   using the EQ. `pi-quick` tracks: per-bar vocal activity from our stem-free vocal detector
   (lower trust: it over-calls).
3. **Echo Out on the vocals only** falls out naturally with stems later (stem volumes come
   before deck FX). With EQ: low cut on A before the echo, so the echo carries mids and highs only.

**Fixes to the profiles before use:**
- **Key gate on the "sustain" profiles.** VOCAL SUSTAIN holds A's vocal to 78 % while B's chords
  enter at 48 %; HARMONIC SUSTAIN overlaps both chord parts from 44 % to 80 %. Their auto-pick never
  checks the key: only allow them when keys fit at the actual phrase (graded score >= 84).
  Key clash -> ECHO OUT, DRUM CUT or VOCAL CUT (least harmonic overlap).
- **`bass_swap` alias.** Their alias maps it to `nm_drum_swap` (B drums in at 24 %). Our BASS SWAP
  stays a bass-only swap at the midpoint downbeat.
- **Bar-locked points.** Fall/rise points are fractions of the window. Snap every point to a bar
  line, and the hard cuts (DRUM CUT, ECHO OUT, bass swap) to the downbeat of a bar, so 0.45 of 8 bars
  (3.6 bars) never lands mid-bar.
- **Clash guard threshold is absolute** (vocal RMS > 0.032). Use a level relative to each
  stem's own loudness, or the stored per-bar flags above.
- **B vocals already singing at bar 1.** The guard then mutes B's vocal stem for ~18 % of the mix,
  cutting a singer mid-line. Better: rank a different B section (an instrumental one) instead.
- **Bass "energy ceiling" never triggers** (cos/sin curves always sum to power 1). Harmless; drop it.
- **Auto pick:** add drop -> drop = DRUM CUT and key clash -> ECHO OUT, which their picker lacks.

**Update, same day: `docs/research/mixxx-stems-rpi5-flx10.md`** (other agent) proposes Option 1:
build a pinned Mixxx 2.6 for arm64 off-device (we already must build for patch 0005), carry 0002 + 0005
onto it, pre-render `.stem.mp4` on the 3090, map the FLX-10 ACTIVE PART VOCAL / INST / DRUMS buttons
(confirmed in Pioneer's MIDI list) to stem mutes. User: "so we can proceed to next steps" -> adopted as
the stems path, gated by bench test V7; 2.5.0 + 0002 stays the known-good fallback image.
Corrections to that doc:
- `main` is now the 2.7 development line; pin the **2.6 release branch/tag**, not `main`.
- Check against the pinned source: CMake option name for stems, `[ChannelN_StemM]` keys (per-stem
  quick effect is most likely its own `[QuickEffectRack1_[ChannelN_StemM]]` group, not a `quick_fx` key).
- **Keylock cost is the real Pi risk**: the time-stretcher runs on all 8 channels of a stem deck
  (4 stereo stems), ~4x the stereo cost. V7 must run two stem decks with keylock ON at +-6 % tempo.
  The "< 5 % CPU" figure is unmeasured.
- Size: AAC 256 kbps x 5 streams = ~38 MB per 4-min track (not 25). 296 tracks ~11 GB.
- V7 must also check the FLX-10 mapping + audio on the 2.6 build, not only stems.
Director consequence: **one profile table, two output adapters**: stem volumes when
`[ChannelN],stem_count == 4`, EQ otherwise (MP3s, `pi-quick` tracks, the 2.5 fallback). So porting
does not wait for V7.

**T-MPL0 gets a stem arm (PC only):** for each listening pair, render 3 versions of the same transition:
EQ (what the Pi does today), 3-stem and 4-stem (Demucs on the 3090 for the two overlap windows).
If the stem versions are clearly better on your ears, that is the evidence to qualify Mixxx 2.6.
