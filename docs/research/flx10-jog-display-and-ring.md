# FLX-10 on-jog (center) displays and jog rings: how to drive them, and what it costs the Pi

2026-12-07. Sources: Pioneer/AlphaTheta *DDJ-FLX10 MIDI Message List E1* (page 7, "Illumination Control
for JOG display"; copy in the Loui1979 repo), openDJ PRs #849/#873 and issue #848 (Rust DJ app, GPL-2.0+),
Loui1979/MIXXX-FLX10 `HID/README.md` (Unlicense), our own mapping `controllers/flx10/Pioneer-DDJ-FLX10-script.js`
and earlier notes in `docs/phase1/`. The Mixxx forum threads returned 403 and were not read.

## 1. There are two ways to drive the center displays

| | **Path A: MIDI ch 16 readouts** | **Path B: HID display mode (waveforms)** |
|---|---|---|
| What the screen shows | Rotating digital marker, cue-point needle, BPM, playing speed (%), time (elapsed/remaining), key (Classic or Camelot) + key shift, MASTER / SYNC / MASTER TEMPO flags | Everything in A **plus a scrolling colour waveform** (3-band RGB, like rekordbox), time to ms, length at tempo |
| Not possible | Waveform, artwork, hot-cue labels, track name | Artwork (`xx33`), hot-cue labels (`xx39`), beat grid (`xx2f`) not done by anyone yet. Loui1979/Veezuhz report "only 2 of 5 display modes" reachable |
| Transport | Short MIDI messages on the existing MIDI port | 128-byte HID output reports on USB **interface 5** (`2B73:0041`), byte 0 = deck (0x10/0x20/0x30/0x40), byte 1 = kind |
| Unlock | None beyond the normal SysEx keepalive | SysEx session start + `ENTER_HID` (`F0 00 40 05 00 00 04 01 00 03 01 F7`) + per-deck init + keepalive every 200-340 ms. Without it the screens ignore HID |
| Proven on hardware | Yes (official, in Pioneer's list; our mapping implements it) | Static waveform shown in Mixxx 2.7 (forum); openDJ's full version merged 2026-11-19 but **not yet tried on a real FLX-10** |
| Conflicts | Must be **paused while HID mode runs**. Our earlier test: "ch16 MIDI Deck Info fuses the LCD". openDJ does the same pause | See §3 (audio) |

Official MIDI-OUT (page 7 of the list), all on channel 16 (`BF` CC / `9F` note) except key:

| Item | Message | Value |
|---|---|---|
| Digital marker D1-4 | `BF 10-13` MSB / `BF 30-33` LSB | 0-359 degrees (max MSB 0x02, LSB 0x67) |
| BPM D1-4 | `BF 14-17` / `BF 34-37` | BPM x10, 0.0-999.9 |
| Playing speed D1-4 | `BF 18-1B` / `BF 38-3B` | -100.0 to +100.0 % |
| Cue point D1-4 | `BF 1C-1F` / `BF 3C-3F` | degrees; `7F 7F` hides it |
| Time min / sec D1-4 | `BF 42,44,46,48` / `BF 43,45,47,49` | 0-99 |
| Time mode D1-4 | `9F 14-17` | elapsed 0x00, remaining 0x7F |
| Key | `Bn 49` (deck channel) | 0x00-0x18 |
| Key shift | `Bn 4A` | 0x01-0x0C = -12..-1, 0x0D = 0, 0x0E-0x19 = +1..+12 |
| Key format | `9F 5B` | Classic 0x00, Camelot 0x7F |
| MASTER TEMPO / MASTER / SYNC | `9F 20-23` / `9F 18-1B` / `9F 1C-1F` | off 0x00, on 0x7F |
| **Jog ring illumination D1-4** | **`BF 09-0C`** | **OFF 0x00, WHITE 0x01 (that is all)** |
| Show/hide jog info D1-4 | `9F 5D-60` | show 0x00, hide 0x7F |

## 2. The jog rings

- Over MIDI the ring has **two states only: off or white** (`BF 09-0C`, 0x00 / 0x01). Our mapping already has
  `setJogRing(deck, 'on'|'off'|'flash')`, flashing with a 300 ms timer.
- The multicolour ring (stem / track-part colours) that rekordbox shows is **not** in the MIDI list. If it can be
  driven at all, it is via the HID state report, and nobody has published that yet. Brightness (OFF/1/2/3) is a
  utility setting, not live.
- The ACTIVE PART buttons (vocal/inst/drums) are separate LEDs, `9n 0D/0E/0F` (openDJ #849).
- What we can do with white on/off/flash, all cheap:
  - **on** = deck playing, **off** = stopped/empty;
  - **slow flash** in the last 30 s of the track (Mixxx `end_of_track`), the classic "time to mix" warning;
  - **fast flash** when an analysis-derived event is near: e.g. 8 bars before the Mix Out auto cue or the next drop
    from the Song Map. This is a nice use of the ported analysis and costs nothing.

## 3. The audio question (decides whether Path B is usable at all)

- **Loui1979's daemon** takes the whole USB device with libusb, because its mode switch uses 7 vendor control
  transfers on ep0 that "do not survive a kernel-driver rebind". Result: "the FLX10 is **not** available as a
  soundcard while the daemon owns it". That is a dealbreaker for us: the FLX-10 *is* our sound card.
- **openDJ** says those 7 transfers "are for audio, not the screens", and that the screens only need the SysEx
  above plus HID reports on interface 5 through hidapi/hidraw, which on Linux opens **only interface 5** and leaves
  snd-usb-audio (audio) and the MIDI interface alone. If true, audio + MIDI + waveform screens coexist. openDJ has
  not tested it on hardware.
- **We have the hardware, so this is a cheap, decisive test (revives T13).** See §5.

## 4. Cost on the Pi 5 (2 GB) during a gig

| Load | Path A (MIDI) | Path B (HID waveform) |
|---|---|---|
| Steady traffic | Marker + time per playing deck. Throttled to 30 Hz and sent on change: ~4 decks x 30 x 2-4 msgs ≈ 500 msgs/s x 4 bytes = **2 KB/s** | State report 200 Hz x 128 B = **25.6 KB/s per loaded deck** (~100 KB/s for 4) + waveform trickle 8 reports/s |
| Burst | None | Waveform upload on each track load: 7 min x 150 entries / 19 per report ≈ 3,300 reports ≈ **425 KB**, ~2 s at 8 reports per 5 ms |
| CPU | Negligible (< 0.5 % of one core) **if throttled**. Unthrottled, Mixxx fires `playposition` per audio buffer and the JS sends ~4 x 2 messages each time | Waveform data comes from analysis we already have. Writing reports: < 1 % of one core in C/Rust, ~2-3 % in Python |
| USB | Tiny | Interrupt reports reserve bandwidth separately from isochronous audio; ~100 KB/s is < 1 % of USB 2.0 high speed. The FLX-10 is the only device on its port |
| Memory | 0 | ~1 MB per deck (waveform cache) |
| Risk to audio | None | **Not CPU or bandwidth.** The risks are firmware: the screen mode crashing or "fusing", and whether audio survives (§3). |

**Main rule for gig safety: do not put the HID writer inside Mixxx.**
- Mixxx's controller scripts run on the controller thread. openDJ notes Mixxx's 32-report output queue is too small
  for a waveform upload, so uploads would stall the script that also handles jogs and pads.
- Put it in our own small daemon (`rpi-dj-jogd`) with its own process:
  - it opens `/dev/hidrawN` for interface 5 only;
  - it gets deck state from our engine bridge (already planned for the custom UI), not by parsing Mixxx;
  - it runs at normal priority (not real-time) on a core away from the audio thread.
- If it stalls or crashes, the worst case is a frozen jog picture. Audio and jog control keep running, and systemd
  restarts it.

Path A stays in the Mixxx mapping (it already exists). It must be throttled:
- send the marker only on a 1-degree change, time on a 1-second change, BPM on a 0.1 change;
- cap at 30 Hz per deck.
Today `enableJogDisplay` is `false` because of the HID experiment, so Path A is currently off. Turning it back on
with throttling is a quick, safe win.

## 5. Proposed bench test T13b (about 1 hour, needs the Pi + FLX-10)

1. Stock state: FLX-10 audio playing through Mixxx, MIDI working. `ls /dev/hidraw*`. Check that interface 5 has
   a hidraw node (`udevadm info`) and that snd-usb-audio is still bound to the audio interfaces.
2. Send the screen SysEx (session start, ENTER_HID, deck inits, keepalive) from the mapping. Keep MIDI jog readouts
   off.
3. From a small Python script, write openDJ-format `xx27` state reports to the hidraw node at 200 Hz, then one test
   waveform upload.
4. Pass = waveform shows on the jog screen **and** audio keeps playing with **0 xruns** for 60 min, **and** the
   screens recover after unplug/replug and after Mixxx restarts.
5. Fail = fall back to Path A (MIDI readouts + white ring), which already covers BPM, time, key, marker and
   sync/master on the jog.

## 6. Recommendation

- **Now:** enable Path A with throttling, plus ring logic (on / end-of-track flash / mix-out flash from the auto
  cues). It costs essentially nothing and is safe.
- **Next bench session:** run T13b. If it passes, build `rpi-dj-jogd` (Path B) as a separate, restartable process.
  Waveforms on the jog are then a free bonus: their data is the same waveform Mixxx/our analysis already has.
- **Do not** use the Loui1979 whole-device daemon. It removes the FLX-10 sound card.
