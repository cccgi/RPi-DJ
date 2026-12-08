# How the DDJ-FLX10 jog screens are driven — and who does the rendering

2026-12-08. Question from the user: do DJ apps (rekordbox, Serato, djay Pro) render the waveform and stream it
to the jog screens in real time, or can the FLX-10 render it itself (offloading the Pi 5)?

Sources: Veezuhz `Mixxx_FLX10_Controller_Mapping` — "DDJ-FLX10 Screen Protocol" folder
(`screen-protocol.md`, `FLX10-SCREEN-PROTOCOL-FINDINGS.md` dated 2026-05-24/29, `flx10_rekordbox_proto.py`,
`flx10_prerender_waveform.py`), USB captures of rekordbox / Serato / VirtualDJ on Windows (USBPcap); Pioneer
DDJ-FLX10 manual (display modes); Pioneer / Algoriddim announcements for djay Pro (firmware 1.14, July 2025);
our own tests on the Pi (2026-12-08). Earlier note: `flx10-jog-display-and-ring.md`.

## Answer in one paragraph

**Neither extreme.** The apps do not stream pixels, and the FLX-10 never sees the music file. The host
computes the track's waveform once (it already has it from analysis), packs it into a compact colour-height
format and uploads it over USB HID when a track is loaded; from then on it only sends the **playhead
position** (a few bytes, ~200 times a second). The **FLX-10 firmware does all the drawing**: pixels, zoom,
scrolling, colours, the rotating marker, the text. So the expensive part (rendering + scrolling at display
frame rate) is *already* offloaded to the controller. What stays on the host — waveform analysis — is something
our PulseCrate/Mixxx analysis has already done, so on the Pi the waveform costs almost nothing extra.

## Evidence

| Observation | What it shows |
|---|---|
| rekordbox sends `xx 2E` "waveform detail" **once per track load**, ~52 KB per deck (169-256 x 128-byte HID reports), then `xx 2F` finalize | Whole-track waveform data is uploaded at load, not streamed |
| Format = **PWV5** (Pioneer's own analysis format, same as on CDJ USB sticks): 2 bytes per column, 5-bit height + 3-bit R/G/B, **150 columns per second of audio** | It is *data*, not pixels: ~300 B per second of track, 54 KB for 3 min |
| Serato: `xx 36` waveform entries (19 PWV5 entries per report) + `xx 27` per-deck state with the playhead at `[5..7]` as BE24 = seconds x 128, at **200 Hz** | The firmware scrolls the stored waveform to the position it is told |
| Veezuhz got **scrolling, in-sync, scrub-responsive waveforms** on Linux by uploading Mixxx's own analysis (downsampled 441 -> 150 fps) + the 200 Hz position ping + a 20 Hz `xx 36` keep-alive trickle | Proven on a real FLX-10 under Linux; the host never renders a single pixel |
| The FLX-10 receives audio only as a PCM stream over USB; it has no file access, no storage, no USB-stick input | It *cannot* analyse a file; and a full-track overview appears instantly at load, which needs the whole track -> must come from the host |
| The MIDI ch16 readouts (BPM x10, time mm:ss, marker degrees, key) are numbers drawn by the firmware | Same principle: host sends values, controller renders |
| djay Pro (5.4+, firmware 1.14, Mac/Windows only) and Serato also drive the screens; djay users report "Not Loaded" glitches | Each app implements the same host-uploads-data model; the controller does the drawing |

## What this means for the Pi 5

- Waveform **data** = already in our analysis (PulseCrate waveform / Mixxx analysis). Converting to PWV5 is a
  one-off per track (< 100 ms) and can be cached on disk.
- Steady load per playing deck: 200 x 128 B = 25.6 KB/s position reports + a 20 Hz trickle. CPU < 1 % (C) to
  ~2-3 % (Python) of one core. Memory ~50 KB per loaded track. USB: < 1 % of high-speed bandwidth.
- **Nothing to gain by "offloading more"**: the controller already does the rendering; the Pi does none.
- The real costs are elsewhere:
  1. **HID mode takes over the text fields.** When the screens are in HID/waveform mode, the firmware takes
     BPM / time from `xx 27` instead of our MIDI ch16 values. Veezuhz got only placeholder text there (the
     duration/BPM byte encoding of `xx 27` is not decoded yet). So: waveform mode = real waveform but, until we
     decode those bytes, wrong/placeholder BPM & time on the jog. (Our 2026-12-08 bug was exactly this: an old
     HID "enter" SysEx left the screens in HID mode -> only time showed.)
  2. **Firmware state gate**: rendering needs the Serato-flavour SysEx handshake (`03 01` + `50 31` keepalive)
     and an active audio stream (Mixxx always streams, so fine).
  3. **Coexistence with audio**: the working tool claims **only USB interface 5** (HID) and leaves
     snd-usb-audio (interfaces 0-2) and MIDI (4) alone, while audio streams. Expected to coexist; must be proven
     on our Pi with real playback (bench test T13b, 60 min, 0 dropouts).
  4. Their SysEx path uses `amidi` on the raw MIDI device, which Mixxx holds -> on our Pi the handshake must be
     sent by our Mixxx script (switch), the HID side by a separate `rpi-dj-jogd` process (never inside Mixxx).

## Plan (agreed order: readouts first, then the waveform bench test)

1. DONE 2026-12-08: MIDI readouts restored (HID-mode SysEx removed, 2 s full refresh).
2. Bench test T13b on the Pi with the user watching the screens:
   a. `apt install python3-usb`; script flag `enableSeratoScreenHandshake` sends `03 01` + `50 31` keepalive;
   b. jogd prototype: claim interface 5 only, Serato init order `xx 27 -> 30 -> 39 -> 33 -> 35 -> 36 -> 2f`,
      PWV5 from our analysis, 200 Hz `xx 27` position from core (core already polls playposition), 20 Hz trickle;
   c. pass = scrolling waveform on both jogs AND 60 min playback with 0 overloads AND MIDI/jogs/pads unaffected.
3. If it passes: decode `xx 27` BPM/duration bytes (correlate captures of known tracks) so the text is real too;
   make waveform mode a SYSTEM-tab choice (JOG SCREEN: INFO / WAVEFORM).
