# T0 validation: stem-free analyzer vs PulseCrate-AI (stem-based)

Generated 2026-12-08 02:20 by `analysis/validate_t0.py report`. Tracks analysed: **296 / 296**.

Reference = PulseCrate-AI results in `G:\PulseCrate-AI\data\pulsecrate.db` (Demucs 4-stem on RTX 3090, plus its
own rules). It is a *stronger pipeline*, not human-checked truth, so these numbers measure how close we get
to it without stems. Settings with a fitted value (vocal scale/gate, energy calibration) were fitted on half A
(156 tracks) and are scored on half B (140 tracks) only. BPM and key use no fitted values, so all tracks count.

## Gates (plans/TRACKSENSE-PORT.md section 6)

| Check | Result | Gate | |
|---|---|---|---|
| Longest key same or compatible (relative / ±1) | 96.3 % | ≥ 85 % | PASS |
| First AND last key exact | 88.5 % | ≥ 80 % | PASS |
| Section boundaries within 1 bar (F1, half B) | 66.6 % (P 64 / R 69) | ≥ 70 % | FAIL |
| Cues Mix In / 1st Drop / Mix Out within 1 bar (half B) | 70.0 % | ≥ 75 % | FAIL |
| Energy rank correlation after calibration (half B, Spearman) | 0.64 | ≥ 0.80 | FAIL |
| Vocal-or-not per 2 s (half B, balanced accuracy) | 78.1 % | ≥ 80 % | FAIL |

## Details

- **BPM** (all): exact 291, half/double/3:2 0, wrong 5.
- **Longest key** exact 93.9 % (n=296); compatible 96.3 % (n=296).
- **First key** exact 93.6 % (n=296), compatible 95.9 % (n=296). **Last key** exact 93.2 % (n=296), compatible 95.9 % (n=296).
- **Key change flag**: PulseCrate 112 tracks, ours 114, both 103.
- **Section type per 2 s** (coarse classes intro/build/drop/vocal/break/outro/trim, half B): 68.3 %.
- **Cues within 1 bar** (half B): Mix In 93.6 % (n=140), 1st Drop 60.6 % (n=137), Mix Out 36.7 % (n=60).
- **Vocals** (half B): PulseCrate vocal share 25.7 %, ours 43.6 %, plain agreement 74.5 %.
- **Vocal lead-in pickups** (all): PulseCrate 211, ours 400.
- **Energy** (half B): mean abs difference 0.56, within ±1.0: 83.6 %. Raw score rank correlation before calibration (all): 0.12. Method chosen on half A: **ridge** (Spearman on A: formula 0.14, ridge blend 0.60).
- **Sub-score rank correlation with PulseCrate** (all): kick_punch 0.10, bass_bounce 0.16, drop_impact -0.04, vocal_drag_pct 0.43.
- **Fitted params** (`analysis/t0_params.json`): `{"voc_scale": 1.4, "voc_ref": 0.3474, "energy_a": 0.3612, "energy_b": 40.8104}`; vocal fit score on A 80.1 %.

## Speed and memory (this PC, not the Pi)

- Per track: median 8.6 s, p90 10.5 s, max 15.0 s (median 1.65 s per minute of audio), with several workers in parallel.
- Median per stage (s): decode 0.42, beats 1.63, key 1.12, vocals 4.92, phrases 0.40.
- Peak working set of one worker process: 458 MB (includes Python + librosa/numba JIT).
- Pi 5 cores are roughly 3-5x slower than this PC's per core; T1 must measure on the Pi with Mixxx playing.
