# RPi-DJ — Live Handoff (read this first after any crash)

**Rule:** this file is updated after every meaningful action. The last entry in
"Action log" is the last thing done. Resume from "Next action".

- Project folder: `E:\_Projects\RPi-DJ` (not a git repo)
- Pi: Raspberry Pi 5, `rpi@192.168.0.159` as of 2026-12-08, wired LAN (DHCP, may change; `rpi-dj.local` now resolves from Windows; this profile's key is installed), service user `dj` (uid 1001), Sway compositor
- Controller: Pioneer DDJ-FLX10 (`2b73:0041`), sleeps after ~10 min idle
- Displays: official 7" DSI touchscreen (`DSI-2`, 800x480) + HDMI monitor (`HDMI-A-1`, 1920x1080)
- Full history of earlier work: `docs/ORCHESTRATION-PROGRESS.md` (older handoff: `docs/ORCHESTRATION-HANDOFF.md`, superseded by this file)
- Claude Code transcripts older than 30 days are auto-deleted; this file and the memory folder are the durable record

## Current direction (decided 2026-12-07)

**Pivot:** stop using/patching the stock Mixxx UI. Design our own UI from scratch.
Goal: make FLX-10 + Pi 5 behave like a Pioneer standalone unit (XDJ-AZ / Opus Quad
class). The small touchscreen carries the controls that standalone units have and
the FLX-10 lacks (because the FLX-10 expects a laptop screen to do them).

## Live Pi state (verified 2026-12-08 11:30 after a cold reboot)

- Boots unattended into the NEW standalone UI: 7" DSI-2 = "RPi-DJ Touch" (ws 2), HDMI = "RPi-DJ Browser" (ws 1),
  Mixxx hidden on ws 3 (SYSTEM tab > HDMI SCREEN > MIXXX shows it). Old portrait_browser no longer started.
- Processes: rpi-dj-core.service (systemd, /opt/rpi-dj/core) · ui_resident.sh -> `python3 -m rpidj_ui` (/opt/rpi-dj/ui,
  log /tmp/rpidj-ui.log) · mixxx_resident.py -> Mixxx (profile /var/lib/rpi-dj/profiles/2gb/mixxx).
- Library: 296 PulseCrate-analysed tracks in /srv/rpi-dj-music, /var/lib/rpi-dj/library/library.json, our grids+keys
  imported into mixxxdb, 297 feature pkls for MIX/LINK.
- Audio: FLX-10 = card 2, Master ch 0-1, Headphones ch 2-3 (soundconfig restored before every Mixxx start).
- RAM after boot 1.18 GB used / 2.0 GB; ~1.31 GB with two decks loaded.
- Rollback of the UI switch: /etc/rpi-dj/sway.conf.bak-20261208-111856 + `systemctl disable --now rpi-dj-core`.

## Open decisions

1. ~~Audio engine~~ DECIDED 2026-12-07: keep Mixxx running hidden as the audio
   engine; our own UI drives it. No more Mixxx UI/skin/C++ patch work.
2. Review of the gap analysis priorities and the 800x480 layout (awaiting user).
3. Can our stack drive the FLX-10 on-jog displays? MIDI readouts + white ring: yes, cheap.
   Waveforms: only if bench test T13b shows audio survives (see
   `docs/research/flx10-jog-display-and-ring.md`).
4. Library metadata source: DECIDED by user 2026-12-07: fully standalone, "a PC or
   Mac is not need to ingest any music files prior". All analysis on the Pi. PulseCrate-AI
   features (Fluid Key, Song Map sections, Auto Cues A-H, Energy 1-10) get ported to a new
   on-device `rpi-dj-analyzer`. Plan: `plans/TRACKSENSE-PORT.md`. Reading rekordbox
   `export.pdb` from sticks stays an optional extra (not decided).
5. PulseCrate port open questions P1-P3 (USB `.rpi-dj/` sidecar? pause analysis while
   playing? which extra scores to show?), see plan §7.

## Next action (2026-12-08 15:50)

1. Hardware walk-through still TODO (first flxmon run caught nothing): start
   `sudo -u dj nohup python3 /opt/rpi-dj/flxmon.py 1500 /tmp/flxmon.log &` when the user is at the FLX-10, then
   coverage check (seen MIDI vs XML + script handlers), fix gaps. User to report jog screens + audio by ear.
2. User to try SYSTEM > 14″ HDMI ROTATION after physically turning the monitor (pick 90° or 270°, whichever is upright).
3. Older checklist items 3-4 below (browse knob live, MIX NOW with FLX-10).

## Older checklist (morning test by the user)

1. Touch the FLX-10 to wake it. Expected: the supervisor restarts Mixxx once (~30 s, screens stay up); top bar dot
   turns green "FLX-10". If not: `journalctl`/`ps` for mixxx_resident, check `/proc/asound/card2`.
2. Audio: load two tracks (BROWSE tab > LOAD D1/D2, or turn the FLX-10 Browse knob + press it), play on the FLX-10:
   Master out + headphone cue must work. (Mixxx now loads the full FLX-10 mapping; jogs/pads were dead before.)
3. FLX-10 Browse knob: turn scrolls OUR browser (HDMI + touch BROWSE), press left/right loads to deck 1/2 (deck layer
   button flips to 3/4), BACK = all tracks, VIEW = next list. Live-untested (parser + routing tested offline).
4. MIX NOW button (top bar) with one deck playing and the other loaded+paused -> phrase-aligned automatic mix.
5. Report anything odd; fixes go in core/ (server.py, engine.py), ui/rpidj_ui/app.py, controllers/flx10/.
Known gaps: deck cards show sections/waveform only for library tracks; 4-deck view is read-only; Mixxx's own
waveforms are off (hidden anyway). Optional later: PulseCrate stems, jog-screen readouts (T13b), rekordbox USBs.

## Action log

- 2026-12-07 — Recovered lost session context: last session was `e5aff01c`
  (Sep 30 – Oct 2, 2026) in this folder; transcripts gone (30-day cleanup).
- 2026-12-07 — User decided the pivot above. Created this file + memory.
  Starting deep-dive research: Pioneer standalone units vs FLX-10 control gap.
  Output will be `docs/research/standalone-gap-analysis.md`.
- 2026-12-07 — Research done; wrote `docs/research/standalone-gap-analysis.md`
  (FLX-10 inventory, P1/P2/P3 gap tables vs CDJ-3000/3000X, XDJ-AZ, Opus Quad,
  XDJ-RX3; 5-tab 800x480 touch layout proposal; open questions). Key finding:
  FLX-10 hardware covers transport/loops/pads/FX/mixer; the gaps are the
  laptop-screen functions (library search/filter/playlist bank, deck info and
  needle search, memory cues, settings, power, USB eject).
- 2026-12-07 — User decided: Mixxx = hidden engine. User asked for the clickable
  800x480 touch mockup.
- 2026-12-07 — Mockup built and published (private) at
  https://claude.ai/artifact/ETr3Fw5WNRoDFgJKjcmxhZ (artifact slug
  `6d065ca6-130d-4892-b8e7-5f041c79463c`). Source of truth kept locally at
  `ui/touch-mockup/project/Main.dc.html` + `canvas.json`. Five tabs: DECKS
  (needle waveform, time mode, tempo range, MT, memory/delete, beat-jump size,
  load lock; 2/4-deck view), BROWSE (source, playlist bank, search keyboard,
  filters, sort, tag, history), CUE/GRID, MIXER (curves, talk-over, preview,
  record), SYSTEM (lock all, auto standby, brightness, rotation, USB eject,
  standby, hold-2s shutdown). Needle search only works on a paused deck.
- 2026-12-07 — Wrote `plans/STANDALONE-UI-ARCHITECTURE.md`: hidden Mixxx +
  engine bridge socket (patch 0005, built off-device in arm64 container) +
  rpi-dj-core (Python) + rpi-dj-ui (one PyQt6 Qt Quick process, two windows);
  FLX-10 browse controls forwarded via JS mapping; memory cues = hotcues 9–36;
  systemd user units; 2 GB RAM budget; phases 0–7 with gates. Retires patches
  0001/0003/0004 and portrait_browser.py.
- 2026-12-07 — User said the mockup only showed the Decks tab (canvas shows
  static pictures; clicking needs the artboard's Play button). Rebuilt: Main.dc.html
  is now a 2040x2040 board with the 7" touch (800x480) + 14" HDMI portrait browser
  (1080x1920) sharing one state, plus a simulated FLX-10 browse section (turn,
  back, view, load L/R, deck select). Seven touch-only boards
  (Touch-*.dc.html) import Main with `start-tab` / `show-hdmi=false`, so every tab
  is visible without Play. HDMI browser: breadcrumb + filter chips, load-target
  deck strip, sources tree | track list (BPM, ±% vs master, Camelot key with
  green = compatible, time, loaded-on badges), selected-track detail with
  overview waveform, footer legend. Same artifact URL. Sample library = 2 Pi test
  tracks + 14 clearly-labelled sample tracks.
- 2026-12-07: User: project must be fully standalone (no PC/Mac pre-ingest) and asked
  to study the PulseCrate-AI port handoff (`docs/PULSECRATE_TRACKSENSE_HANDOFF.md`,
  project `G:\PulseCrate-AI`). Read the engine code. Findings: Fluid Key + Auto Cue rules
  are pure DSP/Python, so they port directly. Sections, Energy and vocal lead-in depend on
  Demucs stems (GPU), so they need a stem-free rework + recalibration. Vocals are the
  hardest gap. The handoff's Tier A (pre-analyse on the 3090) is rejected per the user.
  PulseCrate's 296 analysed tracks become the validation ground truth. Wrote
  `plans/TRACKSENSE-PORT.md`.
- 2026-12-07: User answered P1-P3 "yes to all 3": (P1) write `.rpi-dj/` sidecar onto USB
  sticks: YES. (P2) pause background analysis while a deck plays: YES. (P3) show extra
  PulseCrate scores (drop impact, bass bounce, vocal drag) besides Energy: YES (in HDMI
  detail panel). User said "start T0 and update the mockup". IN PROGRESS: T0 = stem-free
  analyzer in `analysis/rpidj_analysis/`, validator `analysis/validate_t0.py`, results to
  `docs/research/t0-validation.md`; mockup gets Phrase Key / Song Map / Energy / Auto Cues.
- 2026-12-07: MOCKUP DONE + published, version `1796711936-1d63` (energy pills, Song Map band,
  live key, key-match mode, energy/key-change filters, auto-cue presets + FILL PADS + LEARN,
  System analysis progress + SAVE ANALYSIS ON USB, HDMI energy column + detail panel with
  Song Map / Phrase Key ribbon / cue letters). Local copy `ui/touch-mockup/project/`.
- 2026-12-07: T0 RUN 1 (all 296, 5 min, 10 workers): keys PASS (longest compatible 95.9 %,
  first+last exact 88.5 %), BPM 291/296 exact. FAIL: boundaries F1 68.7 (gate 70), cues 69.0
  (75; Mix Out only 33.8), Energy Spearman 0.05 (0.8), vocals 77.6 (80). Peak 1.5 GB/worker
  was librosa's tempogram. FIXES made: own autocorrelation tempo (`_global_tempo`), block-wise
  `spectral_activity` (HPSS percussive 40-120 Hz = kick, harmonic 40-200 Hz = bass, replacing
  plain band RMS that ignored kick vs bass), ridge Energy blend fitted on half A (used only if it
  wins on A). Longest track now 474 MB peak, BPM still exact. Run-1 cache kept at
  `analysis/t0_out_v1/`. RUN 2 in progress (extract + report) -> new t0-validation.md.
- 2026-12-07: T0 RUN 2 done (`docs/research/t0-validation.md`): keys PASS (unchanged), BPM 291/296.
  Energy Spearman 0.05 -> 0.65 (ridge blend; within ±1 now 85.7 %), cues 69.0 -> 71.3 (Mix In 95,
  1st Drop 63.5, Mix Out 34.4), vocals 77.6 -> 78.9 but over-calls (43.7 % vocal vs PulseCrate 25.7),
  boundaries 68.7 -> 67.5. Peak memory 1549 -> 480 MB per worker; median 9.3 s/track on PC.
- 2026-12-07: USER REFINED the analysis rule: "For the majority of preshow preps, sure I can use the
  RTX-3090 on this PC to prepare and ingest music before the gig. But we also need to prepare in case
  I need to plug another USB drive with some new contents that need to be ingested on the go, that's
  where the features we port from PulseCrate AI come in." -> two sources, one sidecar format
  (`plans/TRACKSENSE-PORT.md` §0): PulseCrate (3090, stems) exports `<usb>/.rpi-dj/analysis.db`
  pre-show; the Pi analyzer fills gaps on the go as 'pi-quick'. PC still never required.
- 2026-12-07: FLX-10 jog screens + rings researched -> `docs/research/flx10-jog-display-and-ring.md`.
  MIDI readouts (marker/BPM/time/key/sync) are cheap; jog ring is white on/off only over MIDI
  (`BF 09-0C`). HID waveform path costs little CPU but may kill FLX-10 audio (Loui1979) or may not
  (openDJ, hidraw iface 5 only, untested). NEXT on the bench: test T13b. Pioneer MIDI list text
  extracted to scratchpad only (PDF is in the Loui1979 repo).
- 2026-12-07: User asked for Mix Point Link + TrackSense ("left deck MIX POINT buttons choose the
  section to mix out from, right deck the section of the next song to mix in from, then Mixxx mixes
  seamlessly, beatmatched, no clashing beats"). Wrote `plans/MIX-POINT-LINK.md`: sections = mix points
  (no pre-gig cues), each deck's SELECT picks its own section, LINK arms, SHIFT+LINK = mix at next
  phrase, long LINK = style (AUTO/BLEND/BASS SWAP/ECHO OUT/CUT). The director runs in the core over the
  bridge (needs D1 = patch 0005). Rules: sync, phrase-aligned start via Mixxx quantize, bass swap,
  phrase-key fit check, vocal/energy checks, soft takeover. Proof: T-MPL0 offline renders on the PC,
  T-MPL1 on the Pi. OPEN: exact MIDI notes (XML maps 9n 5E/5F as beat jump, but the Pioneer list suggests
  MIX POINT SELECT) -> capture with tools/capture_midi.py. Awaiting user OK to start T-MPL0 + mockup.
- 2026-12-08: User: "yes, start the test renders and update the mockup". Built `analysis/rpidj_analysis/mpl.py`
  (director planner) + `analysis/t_mpl0.py` (offline renders, ffmpeg rubberband). Smoke test showed
  half-beat phase errors -> `analysis/diag_phase.py`. Valid reference found: PulseCrate's Demucs DRUM stems
  (`G:\PulseCrate-AI\data\stems_preview\<id>\drums.mp3`, 42 s each, all 296 tracks). Against drum-stem kicks:
  PulseCrate grid on-kick 66 % (median -33 ms, consistent = encoder/analysis offset), OUR grid 9 % on-kick,
  median -49 ms, 77 % within 20 ms of median, rest scattered. Bar line vs PulseCrate agreed only 35 %.
  FIX in `features.detect_beats`: new `_kick_phase` (HPSS kick transients, decimated, ~20 MB) and
  `_phrase_phase` (16-beat phrase start from mel novelty). Longest track: downbeat 0.034 vs PC 0.041,
  beats 3.2 s, peak 397 MB. NEXT: re-extract T0 (t0_extract), re-run diag_phase, then full
  `python t_mpl0.py run --workers 10`.
  Mockup: MPL logic added to Main.dc.html (state mplSel/mplArmed/mplRun, mplPlan/mplSelect/mplLink/mplNow,
  tick runs the mix) but NO markup yet and NOT published (live still v1796711936-1d63).
- 2026-12-08: User asked to study `docs/RPI_DJ_AUTOMIX2_PHRASE_HANDOFF.md` (PulseCrate/djay-derived Phrase Sync,
  Phrase Meter, Phrase/Section Loop, Smart Match, Tempo Blend, Vocal Cut, Automix 2.0). Verdict + 7 porting
  fixes in `plans/MIX-POINT-LINK.md` §9. Core decision: Automix 2.0 = the MPL director with auto section pick;
  one director, two front doors.
- 2026-12-08: Handoff v2 (4-stem / 3-stem NEURAL_MIX_PROFILES, build_stem_envelopes, clash guard, queue)
  reviewed -> `plans/MIX-POINT-LINK.md` §10. Live stems need Mixxx 2.6 (we are pinned to 2.5.0), so:
  take the profile format + per-bar stem activity (stored by the PC in analysis.db) now on EQ; key gate on
  sustain profiles; bar-lock all points; T-MPL0 renders EQ / 3-stem / 4-stem versions to decide on 2.6.
  User said "before we port them and run the test renders" -> waiting for their go before porting/running.
- 2026-12-08: User: "read the mixxx-stems-rpi5-flx10.md ... so we can proceed to next steps". Reviewed
  `docs/research/mixxx-stems-rpi5-flx10.md` (Option 1: pinned Mixxx 2.6 arm64 build + .stem.mp4 from the 3090 +
  FLX-10 ACTIVE PART VOCAL/INST/DRUMS buttons, confirmed in Pioneer's MIDI list). Adopted, gated by bench test V7;
  corrections in plan §10 (2.6 branch not main, keylock x4 cost on stem decks, ~38 MB/track, verify CO names).
  DONE: `mpl.py` now has PROFILES (ours + 7 PulseCrate/djay), graded `key_relation`, stem-aware auto pick,
  key gate on sustain profiles, vocal clash guard (`b_vocal_bars`), bar-snapped points, `stem_automation`
  (stem volumes) + `eq_from_stems` (same mix on EQ). Self-test: scratchpad test_mpl_profiles.py (all styles OK).
  `t_mpl0.py stems` + `analysis/stem_windows.py` (runs in C:\Users\Admin\.conda\envs\beatremake = torch 2.14
  CUDA + demucs htdemucs) render each listening pair 3 ways -> `analysis/renders/t_mpl0/stems/`.
  RUNNING: T0 re-extract with beat fix (old results kept in analysis/t0_out_prev_beatfix), then report + diag_phase.
  NEXT: `python t_mpl0.py run --workers 10`, then `python t_mpl0.py stems`.
- 2026-12-08: Re-extract result (kick-locked grid + novelty phrase): OUR grid on-kick 72.3 % (PulseCrate 66.2 %,
  before fix 9 %), half-beat 2.4 %; beat phase vs PC 91.1 %. BUT bar line vs PC fell to 26.8 % and cues fell
  (Mix In 55.7 %, 1st Drop 42.3 %, Mix Out 25.8 %). Kept as analysis/t0_out_novelty_bar. PulseCrate's own downbeat
  is a heuristic (onset+0.65 bass every 4th beat on drums+bass stems), so it is no ground truth. Tried to install
  `beat_this` (CPJKU downbeat tracker, CPU torch) into analysis/.venv as an independent reference: DENIED by the
  permission classifier -> asked the user. Now: bar = PulseCrate rule on the kick-locked grid, phrase = novelty
  among the 4 bar offsets; re-extracting (background).
- 2026-12-08: Result with PulseCrate's bar rule: bar vs PC 24.1 %, cues 42.4 % (Mix In 49.3, Drop 42.3, Out 25.9);
  run 2 (before the beat fix) had cues ~71 %, so the phrase pick or grid change moves cues. Folders now:
  t0_out_prev_beatfix (run 2), t0_out_novelty_bar, t0_out (PC bar rule + novelty phrase).
  User: "yes, go ahead and install beat_this, you have my permission to do so". Installed into analysis/.venv:
  torch 2.15.0+cpu, beat_this (GitHub main), soxr, einops, rotary-embedding-torch. New
  `analysis/ref_downbeats.py` (extract -> ref_downbeats/<id>.json; compare -> bar OK % for PulseCrate and every
  t0_out* folder). RUNNING in background (4 workers).
- 2026-12-08: Found why cues fell: grid started at the phrase start (up to 15 beats in), so phrase blocks and cues
  shifted up to 4 bars. Fix: downbeat = first bar line again; phrase offset stored as `phrase_offset_beats`
  (0/4/8/12) in the feature dict for Mix Point Link. Previous output kept as t0_out_pcbar_shifted; re-extracting
  into t0_out (background). After both finish: `ref_downbeats.py compare` scores all versions vs beat_this.
- 2026-12-08: Fixed re-extract: cues 68.5 % (Mix In 93.6, 1st Drop 59.1, Mix Out 30.5), section type 68.3 %, BPM 291/296.
- 2026-12-08: User: "go ahead and port those that we have been planning to this point". PORTED (pure logic,
  analysis/rpidj_analysis/, the future rpi-dj-core imports these): `phrase.py` (Grid, phrase_lines, phrase_meter,
  phrase_sync whole-beat + commands, phrase_nudge, phrase_loop containing the playhead, section loop,
  exit_loop_on_jump), `automix.py` (smart_match, auto_out_section, plan_next, plan_queue, bar_vocal_flags,
  bars_from), `director.py` (Director: prepare/tick/release; stems or EQ output, echo on unit 4, sync+quantize start,
  tempo-blend bpm ramp, soft takeover, never the crossfader), `mpl.py` tempo_ramp. Tests:
  tests/test_phrase_automix.py, 8/8 pass (`analysis\.venv\Scripts\python.exe -m unittest tests.test_phrase_automix`).
  beat_this RESULT (290 tracks, bar OK = within 0.25 beat): PulseCrate 26.3 % (off by whole beats 66 %);
  ours PC-rule (t0_out) 16.0 %; ours novelty bar (t0_out_novelty_bar) 44.1 %; ours before beat fix 17.4 %.
  Beat phase: ours now 92.4 %, PulseCrate 88.2 %, ours before fix 67.7 %. => The kick+bass "every 4th beat" bar
  rule (PulseCrate's AND ours) is mostly wrong; the novelty bar line is best. NEXT FIX: bar_p from the novelty
  score (as in t0_out_novelty_bar) but keep aligned = grid[bar_p:] (first bar, not phrase start, so cues stay
  right); re-extract + compare. Consider beat_this as the PC/3090 downbeat source and tell PulseCrate (its
  downbeats feed its cues/sections too).
  DONE: features.detect_beats bar line = novelty (o % 4), grid from first bar, phrase_offset_beats = o - bar.
  Previous output kept as t0_out_pcbar_fixed. RUNNING (background chain): extract -> report -> ref_downbeats compare
  -> t_mpl0 run -> t_mpl0 stems.
  MOCKUP published v1796719985-3b77 (was live 1796718286-7714; diffed first, only our changes): deck cards show
  Phrase Meter (BAR x/8 · n → NEXT), MIX OUT / MIX IN chip + Song Map highlight, LINK countdown, KEY CLASH; FLX-10
  sim panel has L/R SELECT ◀▶, SHIFT, LINK (SHIFT+LINK = mix now / stop), STYLE (AUTO, BLEND, BASS SWAP, VOCAL CUT,
  VOCAL SUSTAIN, DRUM CUT, ECHO OUT, CUT). Not done: HDMI aligned two-track view while armed.
- 2026-12-08 RESULTS (novelty bar line, t0_out): bar vs beat_this 44.1 % (PulseCrate 26.3 %), beat phase 92.4 %
  (PC 88.2 %); cues 70.0 % (Mix In 93.6, 1st Drop 61.3, Mix Out 35.0); energy 0.64; vocals 78.1 %; BPM 291/296.
  T-MPL0 (200 pairs): report docs/research/t-mpl0.md; its built-in phase metric (mix kick detection) is unreliable
  (p95 ~210 ms = half-beat ambiguity). Re-scored vs beat_this beats (scratchpad phase_vs_ref.py): median 18.7 ms,
  <=40 ms 77.3 %, >100 ms 8.2 %. Bass overlap flagged in 49/200 (not yet investigated). AUTO styles skewed to
  cut 105 / echo 68 because pairs are random tracks (key fit 30.7 %); real use picks B with Smart Match ->
  NEXT: make t_mpl0 'auto' pairs pick B from automix.smart_match top 10.
  NOTE: live sync uses MIXXX's beatgrid, not ours, unless we write our grid into Mixxx's library -> decide.
  LISTENING: analysis/renders/t_mpl0/*.mp3 + index.md (10, EQ); analysis/renders/t_mpl0/stems/ (10 pairs x
  EQ / 3-stem / 4-stem) + index.md. Demucs on 3090: 20 windows in 36 s.
- 2026-12-08 PORT REVIEW (user: "recheck all the port implementations ... got cut off at the 5-hr limit") — fixed:
  1. mpl._compress dropped every point of slow curves -> EQ fades became one straight line (all EQ mixes wrong;
     bass swap smeared). Now greedy with max-error check over all skipped points (<= 0.01).
  2. mpl.eq_from_stems grid 0.25 -> 0.05 beat (hard switches are 0.2-beat ramps).
  3. director: echo on EQ left B's low EQ at 0 forever (levels stopped at beat n; B's bass returns at n+4.5).
     Now B is driven to its last breakpoint (b_end), A only until n; final values force-sent (EPS skip).
  4. phrase.phrase_lines: a section start within 2 beats of a plain phrase line now replaces it.
  5. phrase.phrase_loop(loop_active=True) drops reloop_toggle (it would switch a running loop off).
  6. automix.bar_vocal_flags(feat, sections, thr): only bars inside has_vocals sections (instrumentals were
     flagged). automix.plan_queue: from_sec uses blend_beats / tempo_mult (A beats -> B beats).
  7. t_mpl0 renderer: mid band was x - low - high (LR phase -> bass leaked through a killed low EQ); now LR4 BP.
  8. t_mpl0: 'auto' pairs pick B from automix.smart_match top 10 (track_row: first/last section keys);
     phase metric uses beat_this beats (ref_offset), kick detection only as fallback (phase_src).
  Tests: tests/test_phrase_automix.py 9 tests OK (new: B lands on 1.0, A reset + stopped, all styles x EQ/stems,
  off-grid ticks). Bass overlap before fixes: bass_swap 12/14 (~18 beats each), echo 19x1, cut 12x1.
  9. features._phrase_phase OFF-BY-ONE: librosa.util.sync default pad=True adds a boundary at frame 0, so column k
     was beat k-1 and bar lines came out 1 beat late. Fixed (explicit idx + pad=False). A/B on 80 tracks vs
     beat_this (analysis/ab_phrase_sync.py): bar OK 43.8 % -> 71.2 %.
  b8q6esal1 stopped (stale grids). Old cache backed up to t0_out_novelty_bar_lateby1 (rollback: copy pkl back).
  RUNNING: background bowk9npe2 = validate_t0 extract (10 workers) -> report -> ref_downbeats compare ->
  t_mpl0 run -> t_mpl0 stems. On crash: rerun the same chain (extract is resumable).
  bowk9npe2: extract DONE (296 pkl, fixed bar line); chain broke at report = console UnicodeEncodeError (cp1252,
  '≥') under Git Bash -> always export PYTHONIOENCODING=utf-8. bsvqdyb3r DONE:
  RESULTS after port review + bar fix: bar vs beat_this 76.4 % (was 44.1; PulseCrate 26.3), beat phase 92.4 %;
  cues 70.0 % (Mix In 93.6 / 1st Drop 60.6 / Mix Out 36.7; unchanged -> cue/section logic, not the grid);
  T-MPL0: bass overlap 4 of 200 mixes, 4 beats (was 49 / 273); key fit at auto sections 86.4 % (was 30.7, Smart
  Match); phase vs beat_this median 15.7 ms, <=20 ms 58.8 %, worst ~200 ms = half-beat (our grid on the offbeat
  on ~8 % of tracks = the 92.4 % beat phase) -> NEXT grid work: offbeat detection.
  AUTO styles still cut 114 / echo 49 / bass_swap 18 / vocal_sustain 15 / vocal_cut 3 / blend 1: t_mpl0's
  auto_out_section uses PulseCrate's Mix Out cue section, often a drop -> drop->drop = CUT. Check vs
  automix.auto_out_section (prefers calm sections) — NEXT.
  NEW LISTENING SET (valid, replaces earlier): analysis/renders/t_mpl0/index.md (10) and
  analysis/renders/t_mpl0/stems/index.md (10 x EQ / 3-stem / 4-stem). User listening pending.
- 2026-12-08 User: "my rpi-dj is now on the network and connected to FLX-10. Go ahead and deploy these on it and
  test." 192.168.0.140 refuses SSH (stale). rpi-dj.local resolves to 192.168.0.153, BUT
  C:\Users\Admin\.ssh\config names .153 "rpi-vj3" (a different Pi?) and .137 "rpi-dj". Our key
  (C:\Users\Administrator\.ssh\id_ed25519) is refused at .153; using the Admin profile's key was blocked by the
  permission classifier -> ASKED USER for access + to confirm the IP. Also still needs D1 (how the director drives
  Mixxx 2.5: patch 0005 vs patch-free virtual-MIDI + JS mapping).
- 2026-12-08 PI ACCESS OK: rpi@192.168.0.159 (rpi-dj.local, wired LAN), our key added by user. Pi 5 Debian 13,
  kernel 6.18, Mixxx 2.5.0 patched (/usr/bin/mixxx.rpi-dj-patched) under supervisor
  /usr/local/libexec/rpi-dj/mixxx_resident.py (user dj, relaunches Mixxx 2 s after exit), FLX-10 present.
  NOTE: controllers/Pioneer-DDJ-FLX10-script.js on the Pi is 0 bytes (check later).
  DEPLOYED: apt ffmpeg python3-numpy python3-scipy python3-xxhash; ~/rpi-dj-analyzer (.venv system-site + librosa
  1.0.1/numba 0.68), rpidj_analysis, tests (9 OK on Pi), pi_bench.py, t0_params.json, bridge files, 8 test
  tracks in music/ (ids from analysis/pi_test_tracks.json), 4 staged in /srv/rpi-dj-music/mpl-test (dj-owned).
  RESULT analyzer on Pi: ~13 s per 5-min track (22x realtime, 1 core, Mixxx running), 1st track 27 s (numba
  warm-up), peak RSS 460 MB; results IDENTICAL to PC (bpm, downbeat, phrase offset, key, vocal env).
  BRIDGE (patch-free, chosen for testing): bridge/RPi-DJ-Bridge.midi.xml + .js (SysEx text S|G|P protocol via
  incomingData) + bridge/mixxx_bridge.py (raw /dev/snd/midiC<n>D0) + bridge/mixxx_test_session.sh. Mapping files
  installed in /var/lib/rpi-dj/profiles/2gb/mixxx/controllers/. mixxx.cfg NOT yet changed.
  INCIDENT: session script SIGSTOPped the 'sh -c' parent, not the python supervisor -> supervisor relaunched a
  2nd Mixxx beside the test one -> 2 GB exhausted, Pi froze, then rebooted (~09:57). Back to normal (1 Mixxx).
  Script fixed (anchored pgrep, refuses if a Mixxx is still running). After reboot: snd-virmidi not loaded,
  device perms reset.
- 2026-12-08 LIVE TEST T-MPL1 on the Pi (patch-free bridge) — PASSED for BASS SWAP and ECHO OUT:
  * Bridge: Mixxx 2.5 only passes SysEx to a script through an input <control> on status 0xF0 with
    <script-binding/> (empty <controls/> drops it) -> fixed in RPi-DJ-Bridge.midi.xml. Mixxx device name
    "VirMIDI 3-0" -> cfg key VirMIDI_3-0 (enabled in mixxx.cfg; backup mixxx.cfg.bak-mpl). Round trip 2.8 ms,
    23 reads 5.7 ms, director loop 4 ms/tick at 20 Hz, 0 timeouts.
  * Setup per session: sudo modprobe snd-virmidi midi_devs=1; chgrp audio + chmod 660 /dev/snd/midiC<n>D0
    (n = card with id VirMIDI; was 3). Not persistent yet (needs /etc/modules-load.d + udev rule).
  * BASS SWAP be5f8f55d36453b9 -> 7d0741a61386dc44 (136/138 bpm, Mixxx bpm = ours): B started on A's downbeat at
    its in-point (bar offset +0.005 beat); beat phase during the mix <= 1.5 ms all the way (Mixxx grids), our
    grids 2.3 ms median -> Mixxx's and our grids agree on these tracks; low-EQ swap at beats 31.95-32.17 (bar 9);
    A stopped + reset at 64, B at full levels. Log analysis/pi_out/live_bass_swap.jsonl.
  * ECHO OUT d84a583853318db4 -> 4cb9850c497531e0 (130/130): B in on the downbeat, B bass back at beat 4-4.5.
  * BUGS FOUND LIVE + FIXED (tests 11 OK): (1) director never finished: A's clock freezes when A stops ->
    tick(a_beat, b_beat) uses B's clock after the mix; (2) EQ adapter set a silent deck's bands to 1.0 -> B's low
    ramped 1->0 while volume ramped up (~50 ms bass leak) -> _fill_silent back-fills; (3) effect unit 4 was EMPTY
    -> Echo Out was a plain cut. Now Bridge.find_effect(4 knobs, 2 buttons) finds Echo (index 15 on this Pi),
    Director(echo_index=..) loads + enables it in prepare(). Verified live.
  * NOT TESTED: audible result. soundconfig.xml has NO outputs (Mixxx logs "RPI-DJ: no output devices
    configured; waiting silently for the FLX-10") although FLX-10 = ALSA card 0 now (was card 2 before the
    reboot). Asked user whether to set up FLX-10 audio routing.
  * Pi restored: test Mixxx quit, supervisor resumed, normal Mixxx running.
  * Also noted: controllers/Pioneer-DDJ-FLX10-script.js is 0 bytes on the Pi.
- 2026-12-08 ~10:20 OVERNIGHT RUN. User (going to bed): "start all phases now, one after another until
  completion ... you have both the PC and Rpi5 to work all morning long. Deploy the analyzed songs from
  PulseCrate AI over to the Pi5 as well so I can test them in the morning when I wake up & set up audio routing."
  Earlier the user also said "before we set up the FLX-10 audio routing and go patch-free" -> D1 = PATCH-FREE.
  WHY THE OLD UI SHOWS: new UI never built (phases 0-7 of plans/STANDALONE-UI-ARCHITECTURE.md not started);
  7" runs /usr/local/libexec/rpi-dj/portrait_browser.py, HDMI runs stock Mixxx (sway.conf).
  DONE: tools/deploy_library.py -> 296 PulseCrate tracks (4.7 GB) in /srv/rpi-dj-music/pulsecrate (dj) +
  /var/lib/rpi-dj/library/library.json (3.8 MB: PulseCrate meta/sections/cues/720-bin stem waveform + OUR grid).
  AUDIO ROOT CAUSE: Mixxx matches the sound device by NAME incl. card no. "DDJ-FLX10: USB Audio (hw:2,0)"; after
  the reboot the FLX-10 became card 0 -> no match -> silent; soundconfig.xml had also lost its device entry.
  FIX STAGED (os/pi-config/): modprobe snd_usb_audio index=2 + snd_virmidi index=3 midi_devs=1 (old conf backed
  up .bak-<ts>), modules-load snd-virmidi, udev 90-rpi-dj-virmidi.rules, soundconfig.xml (hw:2,0 Master 0-1,
  Headphones 2-3). Mixxx DB directories += /srv/rpi-dj-music, cfg [Library] RescanOnStartup 1. Backups
  $M/*.bak-20261208-103636 (M=/var/lib/rpi-dj/profiles/2gb/mixxx). Bridge: new E| (exists) command installed.
  Supervisor PAUSED + Mixxx stopped -> REBOOTING the Pi next to apply. ROLLBACK: restore the .bak files,
  rm /etc/modules-load.d/rpi-dj-bridge.conf /etc/udev/rules.d/90-rpi-dj-virmidi.rules.
  PHASE 0 so far: V1 via bridge: controls read fine but unknown controls also read 0 -> added E| check (verify
  after reboot). V5: PyQt6 6.9 + Qt 6.8 QML modules installed; only python3-pyqt6.qtquick missing.
  Patch 0003 (selection feedback) is NOT in the deployed binary -> patch-free LOAD plan: Mixxx Tracks view
  sorted by duration, MoveVertical to row, LoadSelectedTrack, verify deck duration, correct + retry.
- 2026-12-08 10:50 AUDIO ROUTING FIXED + VERIFIED. card2=DDJFLX10, card3=VirMIDI (/dev/snd/midiC3D0 audio group),
  Mixxx owns hw:2,0 RUNNING 4ch S24_3LE 44.1k period 64, latency usage 2.8 %. FLX-10 + VirMIDI both wired
  to Mixxx (aconnect). Bridge E| works (unknown control -> False). Library: 304 tracks (296 + 8 test).
  REAL ROOT CAUSE (correcting the earlier note): Mixxx stores ALSA devices as name="DDJ-FLX10: USB Audio"
  (suffix stripped) + alsaHwDevice="hw:2,0" and matches by NAME ONLY; my first file had the suffixed name ->
  no match -> Mixxx kept an empty config in memory and its sound-reload rewrote the file empty.
  The original loss: Mixxx's setConfig()/exit rewrites soundconfig.xml without a device it could not open.
  PERMANENT FIX: /usr/local/libexec/rpi-dj/mixxx_resident.py (= tools/mixxx_resident.py) now copies
  /etc/rpi-dj/mixxx-soundconfig.xml (= os/pi-config/etc/rpi-dj/) over the profile soundconfig.xml before
  EVERY Mixxx start, and restarts Mixxx once if it started without the FLX-10 and the FLX-10 then appears
  (MIDI controllers are only opened at startup). Old supervisor: mixxx_resident.py.bak-20261208-103832.
  Mixxx's log is buffered (flushes on exit/critical only) -> useless for live debugging; use /proc/asound
  status + bridge. mixxx_test_session.sh: wait loop now treats a zombie as gone.
- 2026-12-08 10:52 tools/mixxx_import_analysis.py run on the Pi (Mixxx stopped; DB backup
  mixxxdb.sqlite.bak-import-20261208-105147): 296 tracks got OUR grid (BeatGrid-2.0, sub-version rpi-dj-t0,
  first beat on a bar line) + PulseCrate key (KeyMap-1.0, sub-version rpi-dj-pulsecrate). Blobs byte-identical to
  Mixxx's own. Mixxx keeps them (re-analyse prefs off). vs Mixxx's own grid on 35 tracks: BPM same 33, Tsunami
  128 (ours, right) vs 96; beat phase differs median 37 ms (ours is validated, 15.7 ms vs beat_this).
  Hot cues: Mixxx already imports PulseCrate's cues from the files' tags -> no import needed.
- 2026-12-08 10:58 FLX-10 MAPPING BUG FOUND+FIXED: profile dir had an OLD Pioneer-DDJ-FLX10.midi.xml (Sep 25 08:21)
  + a 0-byte script overriding the full /usr/share copy -> 61 script bindings (jogs, pads, ...) were dead. Moved to
  controllers/*.stale-20261208-105818; Mixxx now uses /usr/share/mixxx/controllers (== controllers/flx10).
  FLX-10 then auto-slept (USB disconnect at 10:58); it returns on touch -> supervisor restarts Mixxx once.
- 2026-12-08 11:10 PHASE 2 started: core/rpidj_core/ (deployed to /opt/rpi-dj/core, run as dj):
  link.py (threaded bridge client; new W| watch command in RPi-DJ-Bridge.js pushes changes, 40 ms batches,
  re-watch on Mixxx restart "hello"), library.py (library.json + read-only mixxxdb; ids are STRINGS (PulseCrate
  hex)), loader.py = PATCH-FREE LOAD BY PATH: sort Mixxx view by Duration (13), identify selected row via
  [PreviewDeck1] eject->LoadSelectedTrack->duration+file_bpm, SelectTrackKnob +-n (shortest way, wraps), settle
  0.5 s + 3 ms/row, re-identify, then [ChannelN] LoadSelectedTrack + verify duration. LIVE: 10/10 correct,
  mean 2.6 s. (Plan 3.2 said patch-free "cannot load a chosen track" -- disproven.)
  STILL TO DO: (1) read beat_this result (`python ref_downbeats.py compare` in analysis/, after extract finishes)
  and keep the best bar line; (2) `python t_mpl0.py run --workers 10`; (3) `python t_mpl0.py stems` (EQ/3/4-stem
  listening set); (4) mockup MPL markup + publish; (5) PulseCrate side: .stem.mp4 exporter + per-bar stem activity
  in analysis.db; (6) bench: V7 (Mixxx 2.6 build), MIDI capture of MPL buttons, T13b.
- 2026-12-08 ~12:30 PHASE 2 DONE: core engine.py + browser.py + server.py (newline JSON on /run/rpi-dj/ui.sock,
  0660, state push <=10 Hz). Watch burst overran the 4 KB raw-MIDI buffer -> link.py sends watches in chunks of
  16 + ping, re-watches every 30 s. Socket-tested: snapshot, browse_load (2.2 s), range/jump/memory set+delete.
  Core runs (for now) via nohup as dj: `cd /opt/rpi-dj/core && python3 -m rpidj_core` (log /tmp/rpidj-core.log).
  297 feature pkls copied to /var/lib/rpi-dj/library/features/ for MIX/LINK; analyzer code at /opt/rpi-dj/analysis.
  API rule: "id" = request id; a track id travels as "track" (track/waveform/tag ops).
- 2026-12-08 ~13:00 PHASE 4 UI written: ui/rpidj_ui/app.py (PyQt6 Widgets+QPainter, one process: "RPi-DJ Touch"
  800x480 + "RPi-DJ Browser" 1920x1080), deployed /opt/rpi-dj/ui. Offscreen check: `cd /opt/rpi-dj/ui &&
  QT_QPA_PLATFORM=offscreen python3 shots.py /tmp/uishots` (PNG per tab). DECKS/BROWSE/CUE/SYSTEM render OK with
  live data. NEXT: phase 6 sway integration (UI on screens), then phase 5 FLX-10 browse forwarding.
- 2026-12-08 11:19 (Pi clock; earlier "~12:30/~13:00" entries are really ~11:10-11:15) PHASE 6 LIVE:
  rpi-dj-core.service (systemd, User=dj, Restart=always, MemoryMax=300M) enabled+active (nohup copy killed).
  /etc/rpi-dj/sway.conf replaced (backup sway.conf.bak-20261208-111856; source os/pi-config/etc/rpi-dj/sway.conf):
  ws1 HDMI = "RPi-DJ Browser", ws2 DSI-2 = "RPi-DJ Touch", ws3 HDMI = Mixxx; exec ui_resident.sh
  (/usr/local/libexec/rpi-dj/, restarts the UI, log /tmp/rpidj-ui.log); portrait_browser exec commented out.
  `swaymsg reload` worked (SWAYSOCK=/run/user/1001/sway-ipc.1001.808.sock, run as dj). grim screenshots confirm
  both screens show the new UI. ROLLBACK: copy the .bak over sway.conf, swaymsg reload, systemctl disable --now
  rpi-dj-core. NEXT: phase 5 FLX-10 browse forwarding.
- 2026-12-08 11:23 PHASE 5 DONE (offline-tested; live knob test needs the FLX-10 awake): core/rpidj_core/flxinput.py
  reads the FLX-10 sequencer port via `aseqdump` (same proven path as portrait_browser) -> server._flx: knob turn =
  browser cursor, LEFT/RIGHT press = browse_load to the side's layer deck (layer toggles 0x92/0x93 #114 flip 1<->3,
  2<->4; state "flx_layer"), BACK = clear search/filters + ALL, VIEW = next source. Mapping: new
  DDJFLX10.EXTERNAL_BROWSER = true makes browseRotate (was direct XML MoveVertical) / loadLeft / loadRight /
  browserBack / browserView no-ops (set false to get the old Mixxx-library behaviour). Installed to
  /usr/share/mixxx/controllers + /srv/rpi-dj/controllers/flx10 (backups *.bak-20261208-112137); Mixxx picks it up
  at its next start (the supervisor restarts Mixxx when the FLX-10 wakes). Killed the orphan aseqdump (pid 920)
  left by portrait_browser. UI kill -> ui_resident.sh relaunched it in <6 s.
- 2026-12-08 11:31 PHASE 7 (partial): Mixxx RSS 1.33 GB after load tests / 0.99 GB fresh. Added to mixxx.cfg
  (backup mixxx.cfg.bak-20261208-1126xx): [Waveform] WaveformType 0, FrameRate 15 (Mixxx hidden; our UI draws
  waveforms) -> 0.91 GB fresh, ~1.0 GB with 2 decks; system used 1.31 GB of 2.0 (target <1.6). Mixxx does NOT
  rewrite mixxx.cfg on SIGTERM exit, so edits stick. kill -9 core: Mixxx pid unchanged, systemd restarted core
  in <6 s; UI shows "reconnecting" then resumes. Library search now folds accents ("nhuong" finds "Nhường").
  Decks 1/2 reloaded via core (4.3/3.7 s). NEXT: reboot test (everything must come up unattended).
- 2026-12-08 11:30 REBOOT TEST PASSED: cold boot -> core, Mixxx, UI all up unattended, windows on the right
  workspaces (grim screenshots). Plan 3.2/8 updated (D1 = patch-free, chosen-track load works). Wrote
  docs/research/phase0-verification.md (V1-V6 results). ALL PHASES 0-7 DONE except the FLX-10-awake live tests
  listed in "Next action".
- 2026-12-08 11:40 MIX NOW END-TO-END TEST PASSED on the live engine (Mixxx silent device, FLX-10 asleep): new core
  deck cmd "play" (toggle / 0 / 1). Loaded ATP-TINO REMIX (140, 5A) -> deck 1, Mối Tình Không Tên (140, 6A) -> deck 2,
  played deck 1 from 25 %, `mix a=1 b=2 mode=now` -> BASS SWAP 16 bars, armed at A 89.8 s / B 123.45 s; B started
  exactly on A's phrase line (offset held at 33.6 s), progress 0->1 over 27 s (= 16 bars @140), then deck 1 stopped,
  "Mix done · Deck 2 is on". Both decks stopped afterwards. Watch script: /tmp/mixwatch.py on the Pi.
  SESSION END STATE: all phases done; only the FLX-10-awake checks in "Next action" remain.
- 2026-12-08 14:58 FLX-10 AWAKE. Found the FLX-10 controller SCRIPT NEVER RAN: Mixxx log "Uncaught exception ...
  script.js:1193 Invalid status or midino passed to midi.makeInputHandler status=151,midino=0" -> every
  DDJFLX10.* function "Invalid script function" (jogs, pads, browse, load all dead; only plain XML bindings worked).
  Fix: pad loop starts at midino 1; pad 1 (0x00) on statuses 0x97-0x9E bound in the XML instead (8 <control>s).
  Verified with a node harness that mimics Mixxx's strict check (scratchpad flxtest.js): init OK, 252 handlers.
  Deployed to /usr/share/mixxx/controllers + /srv/rpi-dj/controllers/flx10 (backups *.bak-20261208-145908); Mixxx
  restarted by SIGTERM (supervisor relaunch) -> 0 "Uncaught" in log.
- 2026-12-08 15:05 Jog-centre displays ON (USER_CONFIG.enableJogDisplay true, MIDI path A ch16); _outShort now
  de-duplicates 0xBF jog-display CCs (send on change only). New core op `co_get` (diagnostic raw control read, server.py;
  backup server.py.bak-<ts>). New tools/flxmon.py (installed /opt/rpi-dj/flxmon.py): logs raw FLX-10 MIDI next to the
  Mixxx controls that change. AUDIO VERIFIED IN MIXXX: deck 1 played -> [Channel1] VuMeter 0.45-0.84, [Master]
  VuMeterL 0.29-0.44, ALSA hw:2,0 RUNNING S24_3LE owned by Mixxx; latency usage 3-6 %; overload count 22 (startup?).
  NOTE: master VU control is [Master] VuMeterL ([Main] vu_meter_left also works; [Main] VuMeterL reads 0).
  Decks now: D1 "Mối Tình Không Tên x Kẻ Viết Ngôn Tình" (paused), D2 "ANH ĐAU TỪ LÚC EM ĐI" (paused).
  15:07 flxmon running for 25 min on the Pi -> /tmp/flxmon.log + /tmp/flxmon.log.json; the user is moving every
  control. NEXT: read the log, list MIDI messages with no mapping (compare against XML + script handlers), check
  jog displays/user's eyes + ears report, check overload count growth.
- 2026-12-08 15:23 FLX-10 auto-standby (kernel "USB disconnect"; USB autosuspend is OFF, power/control=on, so it is the
  FLX-10's own standby) -> back 15:34, but MIXXX DID NOT RE-RECOGNISE IT. Root causes (2):
  (1) mixxx_resident.py restarted Mixxx on FLX-10 arrival ONLY if Mixxx had *started* without it; Mixxx never re-opens
      a controller that disappeared. Fix: restart on EVERY absent->present edge; presence now = lsusb AND
      /proc/asound/DDJFLX10 exists (card check also catches driver drops that keep the device in lsusb).
  (2) core flxinput: aseqdump does NOT exit when the port dies (subscription silently dropped). Fix: subscribed(pid)
      watchdog via `aconnect -l` every 2 s, kill+re-spawn after 2 misses.
  Deployed (backups *.bak-20261208-153805), supervisor restarted cleanly (kill supervisor -> SIGTERM Mixxx -> wait ->
  `swaymsg exec` new supervisor; never two Mixxx). VERIFIED by simulated standby (echo 1-2 > /sys/bus/usb/drivers/usb/
  unbind, 8 s, bind): Mixxx relaunched once, FLX-10 MIDI -> Mixxx 128:3 + core 129:0, PCM RUNNING, core log
  "flx-input: subscription lost, reconnecting". Scripts /tmp/restart.sh, /tmp/hotplug.sh on the Pi.
  GOTCHA: `pkill -f <pattern>` over ssh kills your own ssh shell when the pattern is in the command line -> use a script.
  flxmon 15:07-15:32 recorded ZERO MIDI (user had not moved controls before the standby) -> walk-through still TODO.
- 2026-12-08 15:50 14" HDMI PORTRAIT: the approved mockup had the HDMI browser PORTRAIT (1080x1920) + SYSTEM "HDMI
  BROWSER ROTATION" 90/270; overnight build had shipped landscape only. Added: SYSTEM tab row "14″ HDMI ROTATION"
  LANDSCAPE / PORTRAIT 90° / PORTRAIT 270° -> `swaymsg output HDMI-A-1 transform normal|90|270`, saved in
  ~dj/.local/state/rpi-dj/hdmi-rotation, re-applied when the UI starts. HdmiBrowser switches layout on resize
  (height > width: detail panel 560 px on top, list below, footer full width). TrackList refetches on resize.
  Verified offscreen (ui/shots.py now also saves hdmi_portrait.png) AND live: transform 90 -> browser 1080x1920 portrait
  layout (grim shot), reverted to landscape. UI backup app.py.bak-20261208-15xxxx.
- 2026-12-08 16:20 ROOT CAUSE "plays but silent + jogs show NO AUDIO DRIVER": the FLX-10 needs a VENDOR UNLOCK on
  every USB appearance (boot/replug/wake): unbind snd-usb-audio, 7 vendor OUT control transfers (0x40, bRequest 3,
  (0x0100,0xC028)(0,0xC029)(0x0200,0xC013)(0,0xC02B)(0x0100,0xC026)(0,0xC01D)(0x0100,0xC027)), rebind. Without it ALSA
  looks perfect (PCM RUNNING, VU moving) but nothing comes out. It was documented in our research (Veezuhz
  flx10_unlock_v2.py) but NEVER deployed. Fix chain (all installed + verified):
    tools/flx10_unlock.py -> /usr/local/libexec/rpi-dj/ (no pyusb: usbdevfs ioctl 0xC0185500); writes
      /run/rpi-dj/flx10-ready = "<busnum>-<devnum>" of the unlocked device.
    os/pi-config/etc/udev/rules.d/91-rpi-dj-flx10.rules (usb_device add 2b73:0041 -> SYSTEMD_WANTS)
    os/pi-config/etc/systemd/system/rpi-dj-flx10-unlock.service (oneshot, Restart=on-failure)
    mixxx_resident.py: arrival = NEW ready token (not just "on USB"); waits <=20 s for a pending unlock before a start.
    engine.py snapshot "flx_audio"; UI top badge "● FLX-10 NO AUDIO" (red) + SYSTEM line when connected-but-locked.
  Verified: manual unlock 7/7 OK; `udevadm trigger --action=add` on 1-2 -> service unlocked in 1 s -> Mixxx restarted
  exactly once -> MIDI (Mixxx + core) + PCM RUNNING; snapshot flx_audio True; DSI badge green.
  NOT YET CONFIRMED BY EAR/EYE: user to check jogs no longer say NO AUDIO DRIVER and audio is audible.
  16:25 USER CONFIRMED: jog screens work, audio audible.
- 2026-12-08 16:40 CLICKS/POPS root causes: (a) canonical soundconfig latency="1" = 64-frame period / 128 buffer
  (1.45 ms), overload count 356; (b) no RT scheduling (dj rtprio limit 0, all Mixxx threads SCHED_OTHER).
  Fix: /etc/rpi-dj/mixxx-soundconfig.xml latency="4" (512-frame period, 11.6 ms; index n -> 2^(n+5) frames);
  /etc/security/limits.d/95-rpi-dj-audio.conf (@audio rtprio 90, memlock unlimited, nice -15; PAM at login, i.e.
  from next boot) + `prlimit` on the running supervisor so Mixxx inherits it now. Verified: hw_params period 512,
  Mixxx audio thread class FF (SCHED_FIFO), 60 s playback 0 overloads, max latency usage 3.4 %. Temp 62.6 C,
  throttled=0x80000 (soft temp limit occurred since boot) -> active cooling recommended. Index 3 (5.8 ms) would also fit.
- 2026-12-08 16:40 LEDs ALWAYS LIT root cause: Mixxx 2.5 output default minimum is 0.0 and the LED is on when
  value >= min, so EVERY output without <minimum> was always on. Our XML also had pfl LEDs for CH1/2 only, CH1 cue
  LED on 0x48 (should be 0x0C), and QuickEffect enabled on 0x1C (that note is the KEY LOCK LED). Rewrote <outputs>:
  CH1-4 x play_indicator 0x0B, cue_indicator 0x0C, pfl 0x54, keylock 0x1C, quantize 0x35, reverse 0x15,
  sync_key 0x65, all <minimum>0.5</minimum> (notes from Veezuhz "most stable" mapping). Deployed, Mixxx restarted.
  New core diag op `co_set` [[group,key,value],...]. NOTE: Mixxx's MIDI output port can't be sniffed with aseqdump.
  OPEN: jog screens show only the time; BPM/key/marker (path A) not visible -> investigate the ch16 messages.
  Jog WAVEFORM = path B (HID interface 5) -> bench test T13b first (docs/research/flx10-jog-display-and-ring.md §5).
  16:50 USER CONFIRMED cue LEDs fixed.
- 2026-12-08 17:05 JOG READOUTS (only time showed) ROOT CAUSE: script sent the HID-experiment "LATE" SysEx
  (GLOBAL_B/GLOBAL_C/MODE_CONFIG/ENTER_HID) 5 s after init -> jog screens switch to HID waveform mode and ignore
  ch16 MIDI readouts. Fix in script: USER_CONFIG.enableHidScreenMode=false (LATE block skipped; sends the inverse
  F0 00 40 05 00 00 04 01 00 03 00 F7 once to leave HID mode), enableHidDaemonIpc=false (log spam), new
  _jogRefreshAll timer every jogRefreshMs=2000 (re-sends visibility/time mode/marker/BPM/speed/time/flags/key/cue,
  64 msgs). Deployed; Mixxx restarted; D1+D2 loaded. AWAITING USER: do BPM/key/marker show now? (if not: power-cycle
  the FLX-10 once to clear HID mode).
- 2026-12-08 17:20 AUDIO BUFFER SETTING (SYSTEM tab, 2.9/5.8/11.6/23.2 ms = Mixxx latency index 2-5): core op
  `audio_buffer` -> engine.set_audio_buffer: refuses while any deck plays, writes /var/lib/rpi-dj/audio-buffer, stores
  loaded decks (track + position), SIGTERMs Mixxx; supervisor restore_sound_config() rewrites latency="N" from that
  file before each start; core reloads decks on Mixxx hello ("Decks restored"). Patch-free: the 0002 sound-reload
  patch reuses the in-memory config, so a restart is the only way. Snapshot "audio" {buffer, ms, latency_ms, usage,
  overloads} polled every 3 s. Verified live: 11.6 -> 5.8 ms in 26 s, period 256, decks restored at the same position;
  5.8 ms 45 s play 0 overloads (max usage 4.7 %); set back to 11.6 ms. Supervisor redeployed (+prlimit rtprio again).
- 2026-12-08 17:35 DEEP RESEARCH done -> docs/research/flx10-jog-screen-how-it-is-driven.md. Answer: apps do NOT
  stream pixels and the FLX-10 never gets the file; host uploads compact PWV5 waveform DATA once per track load
  (~52 KB, 150 cols/s, 5-bit height + 3-bit RGB) and then only the playhead (xx 27, 200 Hz); the FLX-10 firmware
  renders/scrolls. Rendering is already offloaded; Pi cost ~1-3 % CPU. Proven on Linux by Veezuhz (Serato flavour:
  SysEx 03 01 + 50 31 keepalive, HID iface 5 only, init order xx27->30->39->33->35->36->2f, 20 Hz xx36 trickle).
  Catch: in HID mode jog BPM/time text comes from xx 27 (placeholder, encoding undecoded) instead of MIDI ch16.
  NEXT: user confirms BPM/key/marker readouts; then bench test T13b (needs user watching): apt python3-usb, script
  flag for Serato handshake, jogd prototype claiming iface 5, 60 min playback 0 overloads.
- 2026-12-08 17:55 PRO CLUB FX (user zip C:\Users\Admin\Downloads\Pro_Club_FX_v1.0.2_Release.zip) inspected
  (extracted only to session scratch, NOTHING installed). Plan: plans/PRO-CLUB-FX.md. Key facts: 36 LV2 effects
  in ONE Windows x86-64 Rust DLL, no source (not public) -> cannot load on the ARM64 Pi as shipped. Our Mixxx has
  LV2 (lilv). Plugin claims 20-150 MB RAM per slot vs ~600 MB free on the Pi -> memory budget is the main risk.
  FLX-10 Beat FX section (MIDI ch5) is still UNMAPPED. Routes: A = get an aarch64 build/source from the developer
  -> PC audition (throw-away profile) -> Pi bench (RSS/overload gate) -> integrate (curated list, 1 Beat-FX unit,
  core feeds bpm param, map ch5, MIXER-tab FX strip, memory guard); B = native built-in-effect fallback (~half of the 36).
  WAITING ON USER: route A/B, PC audition OK?, priority effects.
- 2026-12-08 18:30 ROUTE C (user): another agent wrote plugins/proclub_fx_arm64/ = NEW clean-room C++ LV2 (one file,
  all 36 URIs/ports identical to the original TTL; NOT the original DSP; presets byte-identical). Reviewed all of it.
  Fixed in src/proclub_fx.cpp: (1) BEAT scale wrong for 17 fx (6 different TTL scales; enigma/mobius signed -64..+64,
  reverb/pitch/robot = percentage); (2) output softClip coloured the DRY signal -> now bit-exact dry, NaN/Inf guard;
  (3) stale roll/brake/echo state on re-enable (Mixxx stops calling run) -> reset after >60 ms gap (CLOCK_MONOTONIC);
  (4) long beats clamped to 4.2 s buffer -> LFO period unclamped, delay halves to stay on grid; (5) TRANS click
  smoothing; (6) HPF/LPF/BPF ECHO + NOISE self-oscillated (resonant SVF in feedback, loop gain ~2.6) -> Q-normalised.
  Added test/fxtest.cpp (dlopen harness): Pi result PASS - all 36 bit-exact dry at level 0, no NaN over every
  beat x knob 0/.5/1 x buttons, peaks <= 1.82, CPU 0.05-0.44 % of one A76 core per instance, 1.47 MB/instance.
  Added mixxx/effects.xml (Mixxx 2.5 schema 0: 36 PC fx visible first + 11 builtins; EQ/utility builtins hidden)
  and deploy_rpidj.sh (build+test+install bundle to /usr/local/lib/lv2, presets to PROFILE/effects/defaults).
  NEXT: deploy, restart Mixxx via core audio_buffer op (keeps decks), verify LV2 discovery + RSS per loaded slot.
- 2026-12-08 17:33 DEPLOYED Pro Club FX on Pi: bundle /usr/local/lib/lv2/proclub_fx.lv2 (root), 36 presets in
  PROFILE/effects/defaults, PROFILE/effects.xml (36 PC fx visible first). Core: new op `engine_restart`
  (engine.restart_engine, shared with set_audio_buffer: refuses while playing, restores decks) - deployed, backups
  .bak-<ts>. Mixxx restarted via it (decks 1+2 restored). proclub_fx.so mapped in Mixxx (lilv path includes
  /usr/local/lib/lv2). Mixxx RSS 1059 MB; all 12 effect slots filled with PC fx = +71 MB, MemAvailable 523 MB (safe).
  OPEN: slot 1/1 after loaded_effect=1 read num_parameters=1, meta=0 (expected 4 knobs + 3 buttons; presets verified
  to match Mixxx 2.5 schema) -> re-check when the bridge is back. 17:32:01 FLX-10 USB DISCONNECT (device off/standby,
  not a crash; Mixxx alive) -> core bridge returns None until it returns; supervisor will restart Mixxx on re-arrival
  (that also empties the 12 test slots). Then: re-read slot params, listening test with user, FLX Beat FX (ch5) mapping.
- 2026-12-08 17:48 JOG WAVEFORMS + LOAD OVERRIDE (user: "install the USB library on the Pi and build a small separate
  waveform process that talks only to the screens. Then run an hour of playback with scrolling waveforms on both jogs
  ... zero audio dropouts and all controls still working" + "when the track is not outputting live ... press Load
  again, overriding the lock").
  DONE: (1) engine.load override DEPLOYED (core restarted, backup engine.py.bak-20261208-104746): playing + ON AIR
  -> always refused; playing but NOT on air -> 1st LOAD refused "press LOAD again to replace", 2nd LOAD within 4 s
  stops the deck and loads. Explicit LOAD LOCK stays absolute. (2) python3-usb installed on Pi (not actually needed:
  jogd uses /dev/hidrawN). (3) NEW tools/jogd/: rpidj_jogd.py (our own code, protocol facts from Veezuhz notes),
  rpi-dj-jogd.service (User=dj, Nice 5, CPUQuota 30%, MemoryMax 80M), 92-rpi-dj-flx10-hidraw.rules (hidraw ->
  root:dj 0660), jog_art.jpg, deploy_jogd.sh. Deployed to /opt/rpi-dj/jogd + /etc; NOT started yet.
  jogd: writes ONLY iface 1.5 hidraw (no claim/detach); deck state from core ui.sock state events (10 Hz, forward-only
  interpolation to 200 Hz xx27); waveform = Mixxx analysis/<track_analysis.id> type 1 -> PWV5 150 col/s; upload
  xx30+xx39+xx33 art+xx35x3+xx36 bulk+park+xx2f grid; 8 Hz xx36 trickle; per-minute stats line in journal.
  Offline-verified on a real analysis file (296.5 s -> 44477 cols; xx27 bytes; Camelot table).
  (4) controllers/flx10 script: NEW USER_CONFIG.jogWaveformMode (default false): true = ENTER_HID 03 01 + 50 31
  keep-alive every 340 ms, and NO ch16 MIDI jog readouts. NEXT: deploy script with jogWaveformMode=true to
  /usr/share/mixxx/controllers + /srv/rpi-dj/controllers/flx10 (.bak), engine_restart, start jogd, check audio +
  screens, then the 60-min run. ROLLBACK: systemctl stop rpi-dj-jogd; redeploy script with false; engine_restart.
- 2026-12-08 17:50 (Pi clock) JOG WAVEFORM MODE LIVE: mapping deployed with jogWaveformMode=true (backups
  *.bak-20261208-104818 in /usr/share/mixxx/controllers + /srv/rpi-dj/controllers/flx10), Mixxx restarted via
  engine_restart, log "FLX10: jog waveform mode". rpi-dj-jogd ENABLED + running: deck 1 52757 cols in 4.5 s, deck 2
  48701 cols in 5.3 s, 0 write errors, max hidraw write 77 ms, ~20 MB RSS, ~8 % CPU.
  LOAD OVERRIDE VERIFIED on Pi: playing off-air deck 2 -> 1st LOAD "press LOAD again to replace", 2nd -> replaced+stopped.
  60-MIN SOAK RUNNING since 17:50:25 as transient unit rpi-dj-jogtest (tools/jogd/jogtest.py -> /var/tmp/jogtest.py):
  decks 1+2 play, auto-reload at track end; log /var/tmp/jogtest.log (MIN lines), summary /var/tmp/jogtest.json
  (overload_delta = the dropout verdict; overloads_start=2 from the restart). Ends ~18:50:30 Pi time.
  If interrupted: read those two files; restart with `sudo systemd-run --unit=rpi-dj-jogtest --collect
  /usr/bin/python3 /var/tmp/jogtest.py 60`. USER must confirm visually: waveforms scroll on both jogs, time/BPM/key
  shown, no flash; controls (jog, pads, FX, LOAD) still work.
- 2026-12-08 18:01 (Pi clock) USER CHANGE OF PLAN: (a) LOAD LOCK button gets a 3rd state "UNLOCKED"; (b) the 1-h test
  must use Automix 2.0 (Phrase Sync + TrackSense sections + Crossfader FX = the djay-style transition styles in
  mpl.PROFILES, auto-chosen per pair) so the user can listen/watch. Earlier reload-soak stopped after 6 min:
  0 new overloads, jogd 1.8 % CPU, max hidraw write 3-6 ms (logs kept: /var/tmp/jogtest-reload-6min.{log,json}).
  DEPLOYED (backups *.bak-20261208-110035; core restarted, UI respawned by ui_resident.sh):
  * engine.lock is now per-deck mode "normal"|"locked"|"free"; deck cmd "lock" cycles LOAD LOCK -> LOCKED ->
    UNLOCKED(orange) -> LOAD LOCK. free = LOAD stops + replaces even an on-air deck. normal = earlier override
    (off-air 2nd press). Snapshot keeps "lock" (bool locked) + new "load_mode". UI LOAD buttons enabled unless
    locked / (normal and on air). Verified on Pi via RPC: cycle, locked refusal, free load into on-air deck.
  * BUG FIXED: echo-out effect lookup. Pro Club FX now sits first in effects.xml, so _find_effect(4,2) no longer
    found Mixxx Echo (index 37 = 4 knobs + 3 buttons) -> ECHO OUT would have been a plain cut. Now
    _effect_index("org.mixxx.effects.echo") parses PROFILE/effects.xml (fallback signature 4,3).
  * NEW continuous Automix 2.0: engine.automix_cmd(start|stop) + _automix_run thread; ops "automix" {action} and
    "automix_log"; snapshot "automix" {on,mixes,next,msg}. Loop: playing deck A -> Smart Match (12 best, not played
    in last 40, has features pkl) -> load idle deck B -> mix_start(mode="link", style="auto"); fallback MIX NOW;
    waits for done; repeat. Starts deck 1 (crossfader centre) if nothing plays. UI: AUTOMIX button in the top bar
    (green "AUTO ON · n").
  * tools/jogd/jogtest.py: mode arg "automix" (default) only starts/watches automix, logs AUTOMIX/MIX/MIN lines.
  RUNNING: rpi-dj-jogtest started 18:01:29 Pi time, ends ~19:01:30; log /var/tmp/jogtest.log, summary
  /var/tmp/jogtest.json (mixes, styles, overload_delta, automix_log). First plan: D1->D2 CUT, Drop 4 -> Drop 3 at 350 s.
- 2026-12-08 18:25 (Pi clock) USER: Automix transitions "not clean at all" -> asked for Neural Mix (3/4 stems from
  the 3090) + in-depth re-plan of Automix / Neural Mix / Crossfader FX / Phrase Sync on TrackSense sections; and a
  smaller translucent toast. Automix soak STOPPED at 18:20 (automix off; music left playing; 6 mixes: 5x CUT
  drop->drop, 1x VOCAL SUSTAIN; 0 new overloads in 19 min; jog waveforms reloaded every load).
  DIAGNOSIS: in-point = B's mid-track drop (not its intro), out-point = A's mid/late drop, _style_auto drop+drop
  -> CUT, EQ can't separate parts, planner uses Pi stem-free sections not the PC stem sections / 720-bin 4-stem
  waveform in library.json (per-bar stem activity is clean: VKEY 13 drums-only intro bars, CO DON 7 + vocal pickup),
  phrase snap 16 beats vs 8-bar Vinahouse phrases. Crate: all 140 BPM / 6A / energy 8.
  Mixxx 2.6 (stem decks) still beta per web (2.5.6 Mar 2026 = latest stable). PulseCrate keeps only 42 s stem
  previews (G:\PulseCrate-AI\data\stems_preview, 298 tracks) -> full-length stems need a new 3090 batch.
  PLAN WRITTEN: plans/AUTOMIX-NEURAL-REPLAN.md (P1 zones.py + 8-bar phrase planner + INTRO BLEND/DRUM SWAP/ECHO OUT
  recipes, no CUT in Automix, alignment meter; P2 PC listening renders a/b/c, gates G1/G2; P3 full stems +
  Mixxx 2.6 beta + V7). WAITING ON USER: 3 decisions in plan section 5.
  TOAST FIXED + DEPLOYED (ui app.py backup .bak-20261208-112337): box sized to text, centred above nav, rgba bg
  140/255, click-through (WA_TransparentForMouseEvents), 2.2 s; verified by grim screenshot. Note: deck 1's lock
  showed UN-LOCKED (not set by us; user may have pressed it).
- 2026-12-08 18:44 (Pi clock) MIXXX 2.6 BETA BUILD IN PROGRESS (user: "I thought I had approved and we had upgraded to
  the 2.6 beta ... If not, go ahead to upgrade to 2.6 beta"). Fact: Pi was still on 2.5.0 (Debian pkg + patched binary
  built on the Pi from /srv/rpi-dj/cache/sources/mixxx-2.5.0+dfsg, Oct 1); 2.6 had only been "adopted, gated by V7".
  Source: /srv/rpi-dj/cache/sources/mixxx-2.6 = branch 2.6 @ 2c754c5 (2026-12-03, MIXXX_VERSION_PRERELEASE "beta").
  Patch 0002 (silent sound) ported (hunk 5: count()==0 -> isEmpty()); saved as
  patches/mixxx/0002-rpi-dj-silent-sound-mixxx2.6.patch. cmake: Ninja Release, prefix /opt/mixxx-2.6, FFMPEG=ON STEM=ON
  LILV=ON QML=OFF OPTIMIZE=native BUILD_TESTING=OFF BUILD_BENCH=OFF ENGINEPRIME=OFF (KeyFinder absent = fine).
  !!! STATE WHILE BUILDING: mixxx_resident.py supervisor (pid 45595) is SIGSTOPPED and Mixxx is STOPPED (no audio).
  Temporary swap /var/swap-mixxxbuild 3 GB is ON. Build = transient unit mixxx26-build (ninja -j3, Nice 10), log
  /var/tmp/mixxx26-build.log ends with BUILD_EXIT=n.
  IF THE SESSION DIES: `sudo kill -CONT $(pgrep -f mixxx_resident.py | tail -1)` restores 2.5 Mixxx; after the build:
  `sudo /sbin/swapoff /var/swap-mixxxbuild`.
  NEXT: install to /opt/mixxx-2.6, back up PROFILE (2.6 migrates mixxxdb.sqlite -> 2.5 can't reopen), copy our FLX-10
  mapping into the 2.6 resource dir, point supervisor at 2.6 (keep /usr/bin/mixxx.rpi-dj-patched = 2.5 fallback),
  smoke test (audio, FLX-10, bridge, jogd, LV2 Pro Club FX), then stems need .stem.mp4 files (3090 batch).
  GAP REVIEW of the 2 updated handoff docs (other agent, 11:32 today) -> see the chat reply / next entry.

## 2026-12-08 (Pi ~19:00) — jog display research + spinning-hand glitch fixed (jogd v2 clock)
User asked: research rekordbox jog display modes + zoom (VIEW, SHIFT+jog), fix the glitching "2 spinning hands"
(or remove them), write a README with screenshots (UI, tabs, browser, jog screens, new modes), then after the 2.6
upgrade + fixes are verified push to https://github.com/cccgi/RPi-DJ.
- Research: docs/research/flx10-jog-display-modes.md (from the official manual pp.11-13, 33-45). Hands = "Digital
  Marker" (SHIFT x2 toggles it, default off) + b22 platter marker (15 steps / 1.8 s, decks 1-2 only).
- ROOT CAUSE of the glitch: jogd v1 clock re-anchored backward whenever ahead > 60 ms of the 10 Hz core feed:
  sim = ~190 backward steps / 2 min. v2 = monotonic PLL clock (slew <= 8 %, step only on seek > 350 ms):
  0 backward steps, |err| <= ~33 ms. Sim: scratchpad clocksim.py. Deployed 18:59 Pi time; backup
  /opt/rpi-dj/jogd/rpidj_jogd.py.bak-v1. Stats line now has clock=[(deck, seeks, BACKWARD, max_step_ms)].
- NEXT: hardware tests once Mixxx 2.6 is up: T-JOG1 SHIFT+PAGE mode switch local?, T-JOG2 zoom; then VIEW / SHIFT+jog
  mapping (core flxinput owns them -> jog_view/jog_zoom state -> jogd); README + screenshots; git push.

## 2026-12-08 (Pi 19:04) — VIEW = jog screen mode, SHIFT+jog = zoom (deployed, live test pending Mixxx 2.6)
- core flxinput: CC 0x1F ch0-3 (SHIFT+jog) -> ("zoom", deck, ticks). server: VIEW -> e.jog_view() (was: browser
  source cycle; sources stay on the UI tabs), zoom -> e.jog_zoom(); new op {"op":"jog","mode":""|"wave"|"art",
  "deck":n,"ticks":t}. engine: JOG_MODES ("wave"=logo centre, "art"=track's embedded cover via ffmpeg),
  JOG_ZOOMS (0.5,0.75,1,1.25,1.5) step per 12 ticks; snapshot "jog": {mode, zoom{deck: factor}}.
- jogd: renders PWV5 at 150 x zoom columns/s (cap 65000 cols, xx 35 is LE16), xx 35 = real count, re-upload
  debounced 0.6 s on zoom/mode change, cover cache per track. Offline tests pass.
- Mixxx mapping: jogInputHandler ignores 0x1F (repo only; deploys with the 2.6 install).
- Deployed core+jogd 19:03 (backups *.bak-20261208-190353). Core waits for Mixxx (bridge) before serving: normal.
- HARDWARE TESTS NEEDED (user looks at the jog screens): zoom visibly changes? (hypothesis: firmware window = fixed
  column count); cover art visible in the centre? SHIFT+PAGE firmware modes; SHIFT x2 hides Digital Marker.

## 2026-12-08 (Pi 19:55) — Mixxx 2.6 BUILD OK, switching over
- Build OK 19:23 (813/813), `ninja install` -> /opt/mixxx-2.6 (no missing libs). Temp swap removed.
- Profile backup: /var/lib/rpi-dj/profiles/2gb/mixxx.bak-2.5-20261208-195207 (2.6 migrates mixxxdb.sqlite).
- FLX-10 mapping (with SHIFT+jog ignore) installed in /usr/share/mixxx/controllers AND
  /opt/mixxx-2.6/share/mixxx/controllers (2.6 ships no FLX10 mapping). Bridge mapping lives in the profile.
- Binary indirection: /usr/local/bin/mixxx-rpi-dj (symlink) used by mixxx_resident.py + core engine.py MIXXX_BIN.
- Supervisor relaunch: kill -KILL the stopped mixxx_resident.py, then as dj:
  `SWAYSOCK=$(ls /run/user/1001/sway-ipc.*.sock) swaymsg exec "/usr/bin/python3 /usr/local/libexec/rpi-dj/mixxx_resident.py"`
- ROLLBACK to 2.5: `sudo ln -sfn /usr/bin/mixxx.rpi-dj-patched /usr/local/bin/mixxx-rpi-dj`, stop Mixxx, restore the
  profile backup over profiles/2gb/mixxx (2.5 can't read the migrated db), restart.

## 2026-12-08 (Pi 20:10) — MIXXX 2.6 LIVE + STEMS VERIFIED
- Mixxx 2.6.0-beta (git 2c754c5 + our silent-sound patch) running via /usr/local/bin/mixxx-rpi-dj -> /opt/mixxx-2.6.
  Supervisor relaunched through swaymsg exec. Core restarted with MIXXX_BIN = symlink (engine_restart verified:
  new Mixxx pid, decks reloaded). DB schema 39, 304 tracks, STEM provider registered (FFmpeg 7.1.5).
- STEMS PLAYABLE: tools/make_stem_mp4.py (5 AAC streams + moov/udta/stem JSON manifest) made
  /srv/rpi-dj-music/zz-stemtest-2IN1-VA-TEAM-2025.stem.mp4 from PulseCrate full_stems/20563e742780d2c2. Mixxx
  imported it (library id 305); loaded on deck 1: [Channel1] stem_count=4, [Channel1_Stem1..4] volume/mute work.
  library.json restored after the test (backup library.json.bak-stemtest).
- NOT YET VERIFIED (FLX-10 asleep since 18:43, USB gone): audio out through the FLX-10 on 2.6, mapping load, jogd
  waveforms/zoom/cover art, Digital Marker fix. User must wake the FLX-10.
- UI: 4-deck MiniDeck now fetches waveforms (bug fixed); HDMI hint text updated; tab request hook
  ($XDG_RUNTIME_DIR/rpidj-ui-tab). Screenshots in docs/img (privacy: 15 tracks carry phone numbers/handles ->
  screenshots use clean tracks + search "2025"). Repo github.com/cccgi/RPi-DJ is PUBLIC + empty: push only after
  verification; never include analysis caches, scratch, .testdeps, phone-number metadata.
- GOTCHA: `pkill -f`/`pgrep -f` over ssh matches the remote bash's own command line -> use "[p]attern".

## 2026-12-08 (PC 20:2x) — README + local git commit (NOT pushed)
- README.md rewritten (features, screenshots docs/img/*, jog screens, architecture, stems, hardware, layout).
  Old phase-1 README kept as links in "Research documents".
- git: repo initialised, local commit df59906 on main, remote origin = github.com/cccgi/RPi-DJ (PUBLIC, empty).
  Use `git -c safe.directory=E:/_Projects/RPi-DJ ...` (folder owned by another Windows user). core.autocrlf=false
  locally (Pi scripts must stay LF). Author = GitHub noreply address. .gitignore excludes caches, scratch,
  audio, docs/img/raw, ui/*.png (rekordbox reference shots with personal playlists).
- PUSH WAITS for the user's hardware check (FLX-10 asleep): audio on 2.6, jog waveforms, zoom, cover art, markers.
  Then: `git -c safe.directory=E:/_Projects/RPi-DJ push -u origin main`.

## 2026-12-08 (PC 20:4x) â€” NEW REQUEST (user hardware feedback)
User confirmed: SOUND PLAYS through the FLX-10 on 2.6. Still broken / asked:
1. Digital rotation markers ("hands") STILL glitch consistently -> v2 PLL clock did NOT fix it; dig deeper.
2. VIEW = browser display modes (restore), NOT jog modes. Jog modes = SHIFT + PAGE </> (pad cluster) like stock.
3. Jog screen shows waveform but NO BARS (beat grid) at all -> investigate.
4. Investigate dual-deck waveform on one jog screen (other deck's waveform for beat matching).
5. BEAT SYNC non-functional; EFFECTS non-functional. Map our FX to the Beat FX section (selector, knobs, ON/OFF).
   Refs: Serato FLX10 quickstart (Beat FX), manual DRI1822D p.50.
Push still waits until these are fixed + verified.
- FINDINGS (PC 21:xx):
  * Hands: jogd clock audit on HW = 0 backward steps, max step ~7 ms -> clock is NOT the cause. Our xx27 matches
    Veezuhz final _buildState byte-for-byte (b7/b8 ms, b21=ticks*2, b22=ticks/123%15). Marker cause = undecoded
    firmware field; plan: switchable xx27 variants in jogd (runtime file) for the user to A/B on the jog screen.
  * SYNC BUG: midi.xml binds 9n 0x58 THREE times per deck (sync_enabled twice = toggle cancels, + sync_key).
    Official list: BEAT SYNC 9n 58, long 9n 78 (leader), SHIFT 9n 5C; KEY SYNC 9n 65 (long 1A, SHIFT 64).
  * BEAT FX (ch5 0x94) unmapped: FX select notes 0x20-0x2D (14 Pioneer FX, one note per detent), CH select
    0x10-0x16 (CH1-4, MST, MIC, SP), LEVEL/DEPTH CC 02/22, ON/OFF 47 (SHIFT 43), BEAT< 4A (SHIFT 66), BEAT> 4B
    (SHIFT 6B). Pro Club FX LV2 has all 14 by name (urn:proclub:fx:low_cut_echo ... mobius_tri).
  * SHIFT+PAGE: PAGE< = 9n 01..08, PAGE> = 9n 09,7A..7F,00 (value depends on the pad mode). VIEW = 96 7A.
  * Mixxx 2.6 PREPENDS built-ins missing from Visible+Hidden lists (glitch, pitchshift, whitenoise) -> every
    loaded_effect index off by 3 (also broke Automix echo lookup). Fixed in repo effects.xml HiddenEffects.
  * 2.6 LV2: enumeration ports (BEAT) become BUTTON parameters; knobs = bpm, level, knob1, knob2.
  * Official MIDI list extracted: scratchpad midi_tables.txt (pdfplumber). Veezuhz notes: scratchpad/veez/.
- IMPLEMENTED + DEPLOYED (Pi 23:03, backups *.bak-20261208-230355):
  * VIEW (96 7A) -> HDMI browser view cycle detail | list (WIDE LIST, extra columns) | compact (core Browser.view,
    browse_set view=..., UI HdmiBrowser). SHIFT+PAGE </> -> per-deck jog mode (core jog.mode is now {deck: mode};
    jogd reads per deck, old string still accepted).
  * BEAT FX: new core/rpidj_core/beatfx.py (unit 1 slot 1, Pro Club FX by urn; selector/CH/LEVEL/BEAT/ON/SHIFT
    variants; BPM follow of the routed deck -> parameter1 = bpm/300; state /var/lib/rpi-dj/beatfx.json; worker
    queue off the event loop; re-applied ~6 s after Mixxx hello). Core op {"op":"beatfx","ev":[...]} for tests.
    MIXER tab shows the Beat FX line. Mapping output 0x94 0x47 = ON/OFF LED.
  * SYNC: XML duplicate block replaced by KEY SYNC 9n 0x65 (x4); SYNC LED outputs 9n 0x58 added.
  * Hands/bars A/B: jogd xx27 variant A-D + xx2f grid beats|dense|none (beats = Mixxx library.beats protobuf,
    bar phase from core downbeat_sec). MIXER tab buttons "JOG MARKER TEST A-D" / "JOG BEAT GRID". Default A + beats.
  * effects.xml (profile) HiddenEffects += glitch, pitchshift, whitenoise (repo copy too).
- NEXT: engine_restart (mapping + effects.xml), verify beatfx loads (state ok), user tests on HW.
- 23:04-23:09 VERIFIED ON PI (no FLX-10 attached: it was asleep/unplugged):
  * engine_restart OK; effects.xml fix works: ECHO -> loaded_effect 2 (= real list index), FLANGER 35; params 4/3.
  * beatfx op test: select/CH/BEAT/LEVEL/ON/OFF all change the right Mixxx COs (routing Master<->Channel2, beat
    index 5->6, meta 0.3, slot enabled 1/0); restored to ECHO/MASTER/1/0.5/OFF.
  * Fix: Mixxx left slot enabled=1 after loading -> beatfx now loads with enabled 0 and enforces ON/OFF every 1 s.
  * Fix: core restarted after a load did not know the tracks (track_id None -> jogd had nothing): slow loop now
    identifies loaded decks; restart_engine identifies before restore.
  * Beat grid parser verified on 4 tracks (BeatGrid-2.0, intervals = 60/BPM).
- HANDS ROOT CAUSE (likely): mapping track_marker sent BF 10/30 = playposition*359 (track progress) while firmware
  spins hands from xx27 -> snap-back twitch. Script USER_CONFIG.digitalMarker = "off" (default) | platter | track.
  Deployed to both controller dirs (bak-20261208-230842), engine restarted.
- DUAL-DECK: Waveform mode "deck for mixing" = SHIFT + MIX POINT SELECT > (9n 0x42). Plan + tests T-JOG1..4 in
  docs/research/flx10-jog-display-modes.md section 6. Needs hardware; if a host packet is required -> USBPcap of Serato.
- README updated (VIEW = browser, SHIFT+PAGE = jog mode, Beat FX table). NOT committed yet; NOT pushed.
- WAITING ON USER: hardware checks (Beat FX by ear, SYNC + LED, VIEW on HDMI, SHIFT+PAGE, hands, bars, T-JOG1/2).
- 23:14 HDMI view fixes (wide-list footer margin, compact row 40 px) deployed + screenshot-verified (3 views).
  Local commit 7b39b53 (on top of df59906). NOT pushed: push only after the user's hardware check.
  Push cmd: git -c safe.directory=E:/_Projects/RPi-DJ push -u origin main

## 2026-12-08 23:35: user hardware test results + fixes (deployed, bak-20261208-233238)
USER REPORT: Beat FX no audible effect (all 14); SYNC works; hands still glitch -> "disable for now"; no bars;
SHIFT+PAGE changes nothing on the jog screens; deck 1 screen shows 2 waveforms, deck 2 only play/remaining time;
wants rekordbox-like per-jog independent views incl. dual waveforms on both; decks 3/4 "non-functional"; VIEW OK.
FINDINGS / FIXES:
- Beat FX: beatfx.json showed the user's CH selector last sent CH 4 (nothing playing on deck 4) -> silence. Plugin DSP
  verified offline on the Pi (/tmp/fxdiff: all 14 change the audio strongly). BUG: parameter1 is NATIVE BPM (Mixxx
  ControlEffectKnob + bridge engine.setValue) - we sent bpm/300 (fixed: send bpm). New: journal logs every FX event;
  ON while routed to a non-playing deck toasts a warning. In-Mixxx silent test impossible (deck VU pre-effects,
  main VU before main effects).
- Hands: default xx27 variant C (rotation bytes frozen) = disabled. Likely real cause: b22 (step every 123.2 ticks)
  vs b21 (wraps every 128 ticks) drift -> variant E = b22 as the carry of b21. Test later via MIXER tab.
- Display modes: NOT in the MIDI list (ch16 has marker/BPM/time/cue/sync/show-hide only) and not decoded in the
  Veezuhz notes -> the host (rekordbox) switches them over HID. Our jog "mode" only swapped the centre picture.
  Root-cause path: USB capture of rekordbox on the PC (USBPcap/Wireshark) while pressing SHIFT+PAGE per deck.
- Decks 3/4: engine fine (core load to deck 3 OK, waveform uploaded). DECK SELECT is switched inside the FLX-10,
  which reports 9n 3C 7F "deck n control On" (MIDI list p2). Core now follows that (was a blind toggle on 9x 72).
  Exact failure unknown -> passive MIDI logger flx-midilog (systemd-run, 4 h) -> /var/tmp/flx-midi.log.
- Seen: Mixxx 2.6 log "Engine thread not scheduled with SCHED_FIFO" -> check rtprio for 2.6 binary (click risk).
NEXT: user test with the logger running (sequence in the reply), then analyse /var/tmp/flx-midi.log.

## 2026-12-09 00:05: second user test analysed (deployed bak-20261209-000416)
- Decks 3/4 WORK: Mixxx got the deck 3/4 tempo moves (rate +0.46 / -0.67), core followed DECK SELECT (R -> 4).
  They were EMPTY: deck 4 never loaded; deck 3's track was lost when the FLX-10 woke (23:52) and the supervisor
  restarted Mixxx (restore only ran for core-initiated restarts). FIX: engine keeps a rolling _last_loaded
  snapshot and restores it after ANY Mixxx restart (_on_hello).
- Beat FX: the FLX-10 BEAT FX ON/OFF button NEVER reached us over MIDI (the 23:28 fx_on lines were my own test
  script). Selector/CH/BEAT do arrive. The Mobius the user heard on MST was the FLX-10's OWN on-board Beat FX
  (manual p.93: unit applies its effect to MIC/external inputs; master passes through the unit).
  Workaround: FX ON/OFF button on the touch MIXER tab. Investigation: passive loggers running 6 h:
  flx-midilog (stdbuf aseqdump, reconnecting) -> /var/tmp/flx-midi.log; flx-hidlog (hidraw0 reader, changed
  reports only) -> /var/tmp/flx-hid.log. Hypothesis: in HID screen mode ON goes over HID or is consumed locally.
- GOTCHA: `pkill -f "aseqdump -p DDJ"` over ssh kills the ssh shell itself (pattern in its own cmdline).
  aseqdump into a pipe is block-buffered: use stdbuf -oL.
NEXT: user presses BEAT FX ON at CH 1 and at MST (note times) -> read both logs.

## 2026-12-09 00:15: Beat FX ON found + wake investigation (deployed bak-20261209-001206)
- MIDI capture 00:07 (/var/tmp/flx-midi.log): BEAT FX ON/OFF = ch5 NOTE 70 (0x46) as a STATE: Note on = on,
  Note off = off (firmware keeps the toggle). NOT the MIDI list's 0x47. flxinput -> ("fx_state", bool), beatfx
  applies it absolutely. CH select sends Note off old / Note on new. At MST the unit also sends note 96 on +
  CC 80/112 (its own BPM 120.0) = on-board FX engaging. Removed our wrong 0x94 0x47 LED output from the XML.
- Wake: the FLX-10 "sleep" = POWER MANAGEMENT Off mode (manual p.157: 20 min with no audio > -24 dB; QUANTIZE
  lights; press it to cancel). It drops off USB (23:01:04, 23:48:44); returns = clean enumerations, no failed
  attempts -> the unit never tried to reconnect. Host cannot talk to it while off. Suspect: jogd streamed 600 HID
  reports/s right into the Off-mode transition. jogd now sends xx27 at 10 Hz for paused decks (600/s -> 19/s idle).
  Not proven. Isolation test: if it still won't wake, next time stop rpi-dj-jogd before the 20 min elapse.
  Workaround: Utilities mode (hold BACK) -> POWER MANAGEMENT OFF.
- Engine restart restored decks 1,2 OK.

## 2026-12-09 00:35: BEAT < > fixed (deployed bak-20261209-003428)
- BUG: one 1/16..16 index for all effects, but each LV2 'beat' port has its own scale (ttl): FLANGER/PHASER
  1/16..64, ENIGMA/MOBIUS signed -64..+64, REVERB 1..100 %, TRANS/STRETCH/ROLLs without 3/4. "1 beat" set FLANGER
  to 2, MOBIUS to -2, REVERB to 90 %. FIX: beatfx SCALES per effect, value remembered per effect (beatfx.json
  "beats"), BEAT < halves / > doubles (3/4 skipped; signed + % walk in order). Verified via co_get indices.
- FLX-10 Beat FX DISPLAY: not host-drivable as far as anyone knows: MIDI list has no output for it; the controller
  sends nothing back on BEAT presses; the DDJ-1000 Mixxx PR #17174 only lights LEDs. The panel shows the unit's
  own on-board state (it dumps note 96 + BPM CC 80/112 = 120.0 at start-up). Needs the same rekordbox USB capture.
  Values are shown as toasts + MIXER tab line.

## 2026-12-09 00:50: RE of rekordbox.app (user request: "dig into Rekordbox itself")
- Bundle E:\_Projects\DJ\rekordbox.app (macOS, universal x86_64+arm64, NOT stripped: C++ symbols intact).
- Resources/MidiMappings/DDJ-FLX10.midi.csv = rekordbox's own MIDI map (567 rows). Confirms: BeatFXState = 9446 (RO state),
  FX1BeatDown 944A / BeatUp 944B, AutoBeat (shift) 9466, TapBeat 946B, LcdBrightness BF48, DeckSelect 9n72 (RO).
- HID driver classes: djplay::HidMapDDJFLX10 (+Sub per deck): inputUnit/outputUnit/operate*/sendWholeWaveformData/
  onGridInformationChanged/on3Band*Waveform/onPadInformation/... ; display packet built by
  djplay::ControllerDisplay2Builder::setFieldMapForDDJFLX10 (45 fields: LedField id -> byte,bit,width) + setJogMode etc.
- product.db is encrypted (skip). Tools in scratchpad rbtools/: syms.py (lief symbol dump), dis.py (capstone arm64 w/ names+strings).
  Deps: pip --target scratchpad/pydeps2 capstone lief. Results: scratchpad/rb/*.txt (regenerable).
- Findings doc: docs/research/rekordbox-flx10-re.md (in progress).
- 01:10 DECODED (see docs/research/rekordbox-flx10-re.md):
  * FX panel = SysEx TEXT: F0 00 40 05 00 00 04 01 00 + type (00 0B beat text ≤5ch / 00 0C bpm*100 nibbles /
    00 0A 00 28 00 26 effect name). Packing LSB-first 8-bit chars -> 7-bit bytes. NEXT: send from core.
  * Jog HID: rekordbox dialect = 0x21 state + 0x2b..0x3e data; never 0x27/0x35/0x36 (Serato). Layouts are
    firmware-side in the rekordbox dialect -> likely why SHIFT+PAGE/dual waveform don't work with our Serato packets.
  * MIDI 9F 45 = AutoStandbySetting (host->unit), BF 44 demo/screensaver: candidates for the wake issue.
- 01:25 FX PANEL FIX DEPLOYED (core restarted; backup beatfx.py.bak-20261208-175033 [PC clock name]):
  new core/rpidj_core/flxpanel.py (SysEx via `aseqsend -p <FLX port>`, resends on wake/replug), beatfx.py calls
  panel.update(effect, beat, bpm). VALIDATED byte-identical vs Veezuhz rekordbox capture (EffectsInfo "LOW CUT ECHO",
  BpmInfo 120.00). JS constants GLOBAL_B/GLOBAL_C/MODE_CONFIG in the mapping = just these FX-panel messages (not modes);
  GLOBAL_B in JS lost one 00 (17 vs 18 bytes). Dialect switch = keep-alive 50 00 (rekordbox) vs 50 31 (Serato) + 03 01.
  FLX-10 was OFF the USB bus at 00:50 Pi time (asleep) -> panel untested on hardware. USER TEST: BEAT < > shows on panel.
- 01:35 jog formats decoded into the doc (grid 0x2f BE u32 [beat][pos24], detailed 0x2e LE u16 + LE32 count, overview 0x2c
  600 cols x 7B, 64-byte reports). NEXT (needs user/hardware): (1) user tests FX panel; (2) experiment: rekordbox
  dialect (keep-alive 50 00 + 03 01 + 0x21/0x2e/0x2f) in a jogd branch -> do SHIFT+PAGE layouts / bars appear?
  (3) wake: rekordbox sends AutoStandbySetting 9F 45 (value encoding TBD) -> could disable standby from host.

## 2026-12-09 01:50: NEW REQUEST: full hardware coverage audit vs rekordbox (+ Lighting mode doc)
User (verbatim): "dig deep and document your complete findindg, including Lightning mode traffic/data, of Rekordbox at
E:\_Projects\DJ\ folder. Ensure all hardware buttons, sliders, faders, knobs, pads, switches, Shift + button combos,
displays, etc are all mapped correctly ... Anything that is still not mapped, we can work on them now".
- NEW tools/flx10_mapping_audit.py <rekordbox csv> -> docs/research/flx10-control-coverage.md (re-run after changes).
  First run: 493 rows, 156 OK, 318 missing (192 pad rows + 126 others).
- XML BUGS found: CFX knobs bound to B017/B117/B217/B31A (real: B617-B61A + LSB B637-B63A); 9n18 xfader-B ALSO toggles
  QuickEffect enabled; Bn13 fader ALSO drives QuickEffect mix; 9n4D (SHIFT+LOOP OUT = reloop/exit) bound to
  loop_double; 9n14 (4-BEAT LOOP) bound to reloop_toggle; dead stem faders Bn18-1B and QFX params Bn11/12.
- PAD BUG: data1 = mode*16 + pad(0-15) (0 HOTCUE,1 PADFX1,2 BEATJUMP,3 SAMPLER,4 KEYBOARD,5 PADFX2,6 BEATLOOP,7 KEYSHIFT);
  script handles only 1..31 -> 6 of 8 pad modes dead. Pad mode buttons are firmware-side (notes carry the mode).
- PLAN: P1 XML fixes; P2 script (all pad modes, PAGE 9n24-33, memory cue, vinyl, search hold, sampler vol/cue,
  master cue, CFX select 9600-05, part isolator Bn08/0C/10 -> stems, active part 9n0D-0F -> stem mute, permission flags);
  P3 core (LOAD 9648/9649 = decks 3/4, Area/Tag/Related, Mix Point Link buttons, AutoStandby); P4 Lighting doc.

## 2026-12-09 02:40: coverage work DONE locally (NOT deployed yet, NOT committed yet)
Audit now: 493 rekordbox input rows -> 445 OK, 0 missing, 29 n/a (states/unit settings, reasons in coverage doc 1b).
- XML (437 -> ~480 controls, 0 duplicate bindings): CFX knob fixed to B617-1A (+LSB) via DDJFLX10.cfxKnob; removed
  wrong QFX/stem/0x29 bindings; 9n4D = reloop_toggle, 9n14 = beatloop_4_toggle, 9n70/71 = back/fwd (search);
  added SHIFT+PLAY, SHIFT+TEMPO, MASTER, MT, KEY RESET, 1/2X 2X, ACTIVE LOOP, QUANTIZE, TAP, pads modes, PAGE,
  VINYL, part isolator, fader start, grid adjust/slide, master cue, sampler cue/vol, CFX + FX PART SELECT,
  SHIFT, INPUT SELECT, PART INSTANT DOUBLES. LEDs: keylock 0x1A, reverse 0x38, + loop/slip/master/tap LEDs.
- Script: pad decoder mode=data1>>4 idx=data1&15 (8 modes), handlers registered 1..127; host pages per deck.
- Core: NEW colorfx.py (CFX -> QuickEffect Effect2 per channel); flxinput DECK_BTN (CUE CALL, MEMORY, DELETE,
  MIX POINT SELECT/EXIT/DECK/LINK/SILENT) + ch7 LOAD 3/4, Area, Tag, Related, CFX; engine cue_call, mp_select,
  mp_clear, mix_start honours picked sections; server _deck_btn/_link_pair.
- Backups: scratchpad rb/midi.xml.orig, rb/script.js.orig (pre-change copies).
NEXT: node mock test of script, deploy (mapping + core), restart core, then user hardware test list.

## 2026-12-09 03:20: DEPLOYED + committed (7ff87b6, 6e7a45e, 797104a; NOT pushed: waits for the user's hardware test)
- Mapping in all 3 dirs (/usr/share/mixxx/controllers, /opt/mixxx-2.6/share/mixxx/controllers, /srv/rpi-dj/controllers/flx10),
  backups *.bak-20261209-0250. Core engine/server/flxinput (+ new colorfx.py) deployed, backups *.bak-20261209-0250,
  rpi-dj-core restarted OK. The FLX-10 was asleep: Mixxx loads the new mapping when it reconnects.
- Mock-engine test (scratchpad rbtools/mocktest.js): 2897 handler calls, 0 errors.
- Script also sends rekordbox's "Permission flag of PAGE change" (9n21/6A/6E/75/63/6C/74/76 = 7F) at init.
- Memory cues moved to hotcues 17-36 (FLX-10 HOT CUE page 2 = hotcues 9-16).
- Research doc: section 5 Lighting (DMX universe 0 -> plugin "DDJ" -> HID 0x3d, 5 x 58 B, ch 1-289; LIGHTING_DB
  macro.db3 schema) + section 6 coverage.
HARDWARE TEST LIST (user): every pad mode (HOT CUE incl. PAGE 2 = 9-16, PAD FX1/2, BEAT JUMP + PAGE range, SAMPLER
+ bank, KEYBOARD, BEAT LOOP + PAGE, KEY SHIFT), CFX buttons + knob (FILTER default, SPACE/ECHO/CRUSH/PITCH/NOISE),
FX PART SELECT, PART ISOLATOR knobs + SHIFT+HP CUE, ACTIVE PART + SHIFT (instant doubles), CUE CALL < >, MEMORY,
DELETE, MIX POINT SELECT/LINK/SHIFT+LINK/EXIT, SHIFT+PLAY, MASTER (SHIFT+SYNC), KEY SYNC long press, SHIFT+KEY SYNC,
1/2X 2X, 4-BEAT LOOP, SHIFT+4-BEAT, QUANTIZE, SHIFT+QUANTIZE TAP, SHIFT+SLIP VINYL, GRID ADJUST/SLIDE, MASTER CUE,
SAMPLER CUE/VOLUME, LOAD on decks 3/4, SHIFT+BACK area, VIEW long press tag, SHIFT+VIEW related, BEAT FX panel text.
Rollback = restore the *.bak-20261209-0250 files + restart core / reconnect FLX-10.

## 2026-12-09 03:50: findings package written to the user's OTHER project: E:/_Projects/DJ/rekordbox-findings/
User: "None of these findings, and especially the lighting traffic data has been saved to my other project folder
E:\_Projects\DJ yet. My other AI agent expects those complete Rekordbox findings to work on it."
- README.md (index + key facts + verified-vs-static), 01-rekordbox-flx10-re.md (copy), 02-lighting-dmx.md (NEW full
  Lighting/DMX doc; copy also in docs/research/rekordbox-lighting-dmx.md), 03-flx10-control-coverage.md (copy),
  04-pad-layouts.md (all 70 Resources/pad/*.pad.csv layouts), tools/ (syms, dis, jt, audit, flxpanel, NEW dmx_report.py),
  evidence/ (disassembly listings incl. dis_dmx.txt, lighting_db_dump.txt).
- Lighting DB finding: energy 1/2/3 = phrase MOOD high/mid/low, phase = phrase index (PSSI kinds).
- FOLLOW-UP for RPi-DJ: rekordbox default pad layouts differ from my guesses: KEY SHIFT/KEYBOARD pads 1-16 =
  +4 +5 +6 +7 0 +1 +2 +3 | -4 -3 -2 -1 -8 -7 -6 -5; BEAT LOOP 16 pads = 1/64 .. 512; BEAT JUMP pairs -1 +1 -2 +2 ...
  Align after the user's hardware test. If findings change, re-sync both copies.

## 2026-12-09 04:10: PUSHED to https://github.com/cccgi/RPi-DJ (main, first push; user: "now that this project is functional, go ahead and push")
- Pre-push audit of ALL history: no email (author = noreply), no phone numbers (only hashes/UUIDs), no keys/tokens,
  no image EXIF, no rekordbox files, no blob > 1 MB.
- analysis/pi_out (per-track analysis caches with Pi paths) was tracked: removed from the whole unpushed history
  (filter-branch), files restored on disk, now in .gitignore. Local backup branch: backup-before-push-20261209.
- One commit message mangled by MSYS path conversion was fixed. LESSON: Git Bash rewrites "a:/b" style text in
  arguments; write commit messages and filters with plain words or via files (and avoid backslash escapes in heredocs).
