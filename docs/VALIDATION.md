# Hardware and appliance validation plan

Status: proposed future experiments, **none executed**. Date: 2026-09-23.

## User hardware and workload order

Qualify FLX10 first on the available 2 GB Pi 5 with the user's 7-inch touchscreen. Then assess four ordinary decks, precomputed stems as a separate workload, the 1 GB board, and FLX4 support. Verify panel identity/resolution before choosing a skin. Record memory high-water marks, available memory, pressure, swap I/O and OOM events alongside audio tests. A run depending on disruptive paging is not a pass. Do not extrapolate 2 GB results to 1 GB or ordinary-track results to stems.

## Reproducible evidence record

Each run must identify tester, date, controller model/firmware, USB topology/cables/power, Pi revision/RAM, cooling, display/interface/resolution/orientation, storage, OS image checksum, kernel, graphics stack, Mixxx version and commit, mapping revision, skin revision, audio backend/rate/buffer, keylock/waveform settings, tracks/codecs, and ambient conditions. Save observations, logs and captured output with pass/fail and reproduction steps.

Use controlled recordings and test tones at safe output levels for channel identification. Measure physical outputs; software meters alone cannot certify routing. Timing measurements must state instrumentation and uncertainty. Report median, p95 and worst case where applicable.

## Proposed quality targets

These are design goals, not published Pi benchmarks or guaranteed device capabilities. Revise with the user after initial measurements.

| Area | Provisional acceptance target | Method |
|---|---|---|
| Audio continuity | Zero observed underruns/dropouts in 4-hour representative set | Continuous capture plus logs; repeat with browsing and storage activity |
| Control latency | p95 control-to-audio change at or below 20 ms; characterize stricter scratching needs separately | Timestamped trigger/audio capture; distinguish USB/input, engine and conversion latency |
| Cold startup | Ready to browse and play within 45 seconds on reference hardware | 10 power-on trials; readiness includes correct audio route |
| Track loading | p95 playable within 2 seconds for pre-analyzed reference tracks | 100 loads across defined codecs/durations while another deck plays |
| Library search | p95 results within 500 ms for 10,000-track reference library | Representative text searches during playback; test larger real collection separately |
| Touch responsiveness | Visible acknowledgement within 100 ms in normal workflow | Recorded touch/UI interaction; no requirement that every modal operation completes in 100 ms |
| Touch ergonomics | Essential actions usable without mouse/keyboard; targets initially about 9 mm physical size | On-device usability trial, not pixel count alone |
| Power/thermal | No undervoltage or thermal throttling during representative sustained load | Record platform status and temperature throughout test |
| Persistence | Cues/settings survive 20 clean shutdown cycles | Compare prepared data before/after; separately test fault recovery |
| Reconnect | Recoverable through local UI without reboot in 20 disconnect/reconnect trials | Verify mapping, audio routing and no unsolicited playback |

Buffer size is not end-to-end latency. Begin with a conservative buffer and reduce only while reliability holds. Mixxx documents the responsiveness/reliability tradeoff and warns that short tests miss intermittent glitches. [Audio preferences](https://manual.mixxx.org/2.5/en/chapters/preferences/sound_hardware.html)

## Ordered gates

| Gate | Experiment | Pass evidence | Failure response |
|---|---|---|---|
| G0: identity | Enumerate USB, control endpoints and audio capabilities on the selected kernel | Reproducible device/firmware/interface record | Investigate driver/mode requirements before UI work |
| G1: routing | Send distinct signals to all relevant outputs; test main, cue, cue/master blend and gains | Verified physical channel map and mixer mode | Block that controller; evaluate documented alternatives without claiming equivalence |
| G2: controls | Exercise each required button, encoder, jog, fader, LED and feedback state | Per-control table, accurate jog direction/touch/release and no stuck state | Fix mapping in future phase or explicitly reduce supported feature set |
| G3: playback | Two decks, keylock, tempo changes, cues, loops and selected effects | Continuous physical audio capture, stable control response | Tune buffer/settings and repeat affected measurements |
| G4: interface | Boot, browse, search, load, perform, configure and shut down using touch/controller only | Video/checklist of complete workflow | Skin/dialog/input changes before appliance acceptance |
| G5: persistence/media | Import, missing files, duplicate names, safe removal, reboot and full-disk condition | No silent substitution/corruption; clear errors and recovery | Correct lifecycle design before release |
| G6: reliability | Long set with temperature logging, browse/search and representative I/O | Meets agreed audio, latency and thermal targets | Profile workload; do not solve by hiding errors |
| G7: recovery | USB removal, app crash, failed update and controlled power-loss tests using disposable data | Local recovery, usable backup/rollback and safe playback state | Block release until recovery is understood |
| G8: reproducible image | Build/install pinned image twice; compare manifest and resulting behavior | Dependency/patch inventory and repeatable acceptance results | Fix build provenance before publishing |

Do G0–G3 separately for each controller. FLX10 additionally needs its initialization handshake checked after reconnect/power cycle, software versus hardware mixing confirmed, and two-deck versus four-deck routing verified. Jog-screen experiments cannot delay or obscure basic playback qualification.

## Workload matrix

First measure ordinary two-deck playback. Then add one factor at a time: keylock, effects, higher waveform detail, search, cold track loads, background analysis and recording. Four decks and precomputed stem playback are separate profiles. Real-time separation is a separate feasibility experiment, never assumed equivalent to playing already separated audio.

Test MP3, FLAC and WAV reference files, then actual user formats; include long tracks, variable bitrate, Unicode paths, large artwork and damaged files. Record build-dependent decoding support. Test realistic removable filesystems and storage speed without declaring every USB drive supported.

For imported DJ metadata, use known playlists and tracks with verified BPM, beatgrid, cue positions, labels, colors, loops and Unicode. Compare each field and quantify timing offsets. Preserve fixtures and original exports. A parser opening a database is not a successful migration.

## Release blockers

Dual-display profile: test independently rotated 15-inch library plus 7-inch performance UI; per-screen touch mapping; shared controller selection and deck loading; portrait/landscape transitions; screen removal/reconnection; dialog/keyboard recovery; and unchanged controller audio routing during HDMI hotplug. Repeat memory and long-set tests with visible library previews and realistic scrolling. Single-screen fallback must remain usable. Detailed workflow in [dual-display assessment](research/dual-display-workflow.md).

Wrong main/cue routing; repeatable dropouts in the agreed workload; unreliable jog release; silent data corruption; unexplained profile migration; unsafe automatic playback after reconnect; inability to recover a failed image; absent redistribution provenance. Unimplemented optional features should be clearly labeled rather than represented as working.
