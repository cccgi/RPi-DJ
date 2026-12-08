# Phase 0 verification (plan STANDALONE-UI-ARCHITECTURE §7) — results 2026-12-08

Pi 5 2 GB, Debian 13, Mixxx 2.5.0 (`/usr/bin/mixxx.rpi-dj-patched`, only patch 0002 RPI_DJ_SILENT_SOUND active),
profile `/var/lib/rpi-dj/profiles/2gb/mixxx`. Checked live through the RPi-DJ-Bridge (`E|group|key` existence probe).

| Gate | Result |
|---|---|
| **V1** control names | All exist: `hotcue_36_*`, `beats_translate_earlier/later/curpos`, `rateRange`, `keylock`, `beatjump_size`, `[PreviewDeck1]`, `[Recording] toggle_recording`, `[Mixer Profile] xFaderCurve/xFaderMode`, `[Library] clear_search/sort_column/sort_order`, `[Playlist] SelectTrackKnob/SelectPlaylist`, `[Master] duckStrength`, `[Microphone] talkover` (group is `[Microphone]`, not `[Microphone1]`), `[Master] maximize_library`. Crossfader curve: `xFaderCurve` 0.6–1000 (default 1.0) + `xFaderMode` (0 additive, 1 constant power). Channel fader curve: not exposed as a control (Q4 stays open; FLX-10 hardware handles it). |
| **V2** Mixxx CPU/RAM | Mixxx hidden on workspace 3 with `[Waveform] WaveformType 0, FrameRate 15`: 0.91 GB RSS fresh, ~1.0 GB with two decks loaded; idle CPU ~10 % of one core (silent sound device thread + llvmpipe). Was 0.99 GB fresh / 1.33 GB after load tests with default waveforms. |
| **V3** `slotLoadLocationToPlayer` | Not needed: D1 = patch-free. Chosen-track load solved without C++ (core/rpidj_core/loader.py, 10/10 correct). |
| **V4** RAM baseline | After a cold boot, everything running (sway 122 MB, Mixxx 0.90 GB, UI 87 MB, core 35 MB): system used 1.18 GB of 2.0 GB, 0.83 GB available. With two decks loaded: 1.31 GB used. Under the 1.6 GB ceiling. No swap configured. |
| **V5** PyQt6 under Sway | PyQt6 6.9 + QtNetwork present; `python3-pyqt6.qtquick` absent. Chosen Qt Widgets + QPainter (rendering is llvmpipe/software; Widgets are far cheaper than Qt Quick there). Two top-level windows from one process placed by Sway `for_window [title=...]` rules: works. |
| **V6** read `mixxxdb.sqlite` while Mixxx runs | Works read-only (`file:...?mode=ro` URI), used by core's library to map Mixxx track ids/durations. |

Other findings during phase 0–2:
- Mixxx matches the sound device by **name only** (`DDJ-FLX10: USB Audio`, no `hw:` suffix in `name`); a wrong name makes
  Mixxx rewrite `soundconfig.xml` empty. The supervisor now restores it from `/etc/rpi-dj/mixxx-soundconfig.xml` before
  every start.
- Mixxx's log is buffered (flushed on exit/critical only): not usable for live debugging.
- Mixxx does not rewrite `mixxx.cfg` when it exits on SIGTERM, so config edits made while it is stopped stick.
- Raw-MIDI (virmidi) buffer is 4 KB: bursts of SysEx must be chunked (core sends watches 16 at a time + ping).
