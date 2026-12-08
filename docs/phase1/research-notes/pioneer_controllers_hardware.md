# Pioneer DJ DDJ-FLX10 / DDJ-FLX4 — hardware, USB/MIDI/audio protocol and Linux (RPi 5) compatibility

Research date: 2026-09-23. Note: mixxx.discourse.group blocks automated fetching (robots.txt / "Crawler is not allowed"), and pioneerdj.com MIDI-message-list PDF links now 302-redirect to support.alphatheta.com, so the official PDFs could NOT be read directly. The detailed protocol facts below come from Linux kernel source, Mixxx mapping source code, and open GitHub reverse-engineering repos. Claims marked UNVERIFIED need bench confirmation.

## 1. USB enumeration, class compliance, IDs, audio format, ALSA support

### Takeaway
Both controllers use USB vendor ID 0x2B73 (Pioneer DJ / AlphaTheta). The DDJ-FLX4 is 2B73:0045 and the DDJ-FLX10 is 2B73:0041. Neither has an entry in the Linux snd-usb-audio quirks tables, unlike older Pioneer controllers (DDJ-SX3/RB/RR/SR2/800), which use vendor-specific interfaces. Neither needs a special kernel driver. The FLX4 is documented as USB-Audio and USB-MIDI class compliant and runs on stock snd-usb-audio. The FLX10 enumerates under snd-usb-audio, but on Linux its audio clock/PCM may not come up until a vendor control-transfer "unlock" is sent (see §2).

### Cited Findings
- DDJ-FLX4 USB ID 2b73:0045, listed as "AlphaTheta / USB sound / DDJ-FLX4" in the Linux hardware database. Other Pioneer IDs there: DDJ-400 = 2b73:0026, DDJ-200 = 2b73:002a, DDJ-SB2 = 2b73:0001, DDJ-SB3 = 2b73:0019, DDJ-RB = 2b73:000e, DDJ-SX3 = 2b73:0023, XDJ-RX2 = 2b73:001d, DJM-S3 = 2b73:001f, DJM-A9 = 2b73:003c — [linux-hardware.org search vendor 2b73](https://linux-hardware.org/?view=search&vendorid=2b73)
- DDJ-FLX10 USB ID 2B73:0041. Hard-coded in the Linux unlock script (`VID = 0x2B73`, `PID = 0x0041`) — [Veezuhz flx10_unlock_v2.py](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py). The same VID:PID and MIDI port name "DDJ-FLX10" are given in the [mixar issue #291](https://github.com/geovannimp/mixar/issues/291)
- "The Pioneer DDJ-FLX4 is USB audio and MIDI class compliant and works with Linux, Windows, and macOS without needing to install any drivers." Mixxx audio routing: Master = outputs 1-2, Headphones = outputs 3-4 (a 4-channel output device). The mapping was made on firmware 1.02 — [Mixxx manual: Pioneer DDJ-FLX4](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4)
- Linux kernel `sound/usb/quirks-table.h` (torvalds master, fetched 2026-09-23) has explicit Pioneer entries only for DDJ-SX3 (0x0023, "12 channels out, 10 channels in @ 44.1 fixed", vendor class), DJM-250MK2 (0x0017), DDJ-RB (0x000e, 4 out/2 dummy in @ 44.1), DDJ-RR (0x000d), DDJ-SR2 (0x001e), DJM-900NXS2 (0x000a), DDJ-800 (0x0029, 6 out/6 in @ 44.1), DJM-A9 (0x003c), DJM-V10 (0x0034), DJM-S11 (0x0037), DJM-750 (08e4:017f), DJM-750MK2 (0x001b), DJM-850 (08e4:0163), DJM-450 (0x0013). There is no FLX4 (0x0045) or FLX10 (0x0041) entry. `quirks.c` has one AlphaTheta flag entry (EUPHONIA 0x0047). `implicit.c` has generic Pioneer implicit-feedback handling for VID 0x2b73/0x08e4 interfaces that are vendor-class (`is_pioneer_implicit_fb`) — [quirks-table.h](https://github.com/torvalds/linux/blob/master/sound/usb/quirks-table.h), [implicit.c](https://github.com/torvalds/linux/blob/master/sound/usb/implicit.c), [mixer_quirks.c](https://github.com/torvalds/linux/blob/master/sound/usb/mixer_quirks.c)
- DDJ-FLX10 sound card: "24 bit/44.1 kHz", S/N 110 dB, distortion < 0.002 % (USB), 20–20000 Hz — [Pioneer NZ DDJ-FLX10 specifications](https://pioneernz.co.nz/pages/specifications-ddj-flx10)
- FLX10 on Linux: Veezuhz writes that the jog wheels showed only "no audio driver", and the unlock script says that after unlocking and re-probing, "the Clock Source query should return valid sample rates and PCM substreams should get created." That implies the PCM streams can be missing or broken before the unlock — [flx10_unlock_v2.py](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py), [Veezuhz README](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/README.md)
- The FLX10's audio interfaces are bound by `snd-usb-audio` (the script unbinds and rebinds "snd-usb-audio" from the device's audio interfaces), so the device uses standard UAC class descriptors rather than a vendor-specific interface that needs a quirk — [flx10_unlock_v2.py](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py)

### Inferences
- The "Clock Source" query language points to USB Audio Class 2.0 on the FLX10. Class 2.0 is also likely for the FLX4, because snd-usb-audio handles it with no quirk.
- Since neither device has a quirk, snd-usb-audio's generic class path (kernel ≥5.x, including RPi OS kernels) should expose them. RPi 5 kernels should behave like x86 here.
- The FLX10's 44.1 kHz fixed rate means Mixxx should run at 44.1 kHz on that card, or rely on ALSA/PipeWire resampling.

### Gaps
- Exact channel counts for FLX10 USB audio (outputs: likely master + headphones cue, possibly booth; inputs for record/DVS/mic) were not confirmed. Neither the official manual PDF nor any `lsusb -v` / `/proc/asound/cardX/stream0` dump for 0041 was reachable. Take a lsusb -v and stream0 dump on the bench.
- FLX4 sample rate and bit depth were not confirmed from a primary source (retailer and Scribd pages failed to load). UNVERIFIED: commonly cited as 24-bit/48 kHz.
- Whether the FLX4 exposes any capture (input) channels was not confirmed. It has no mic or line inputs, per the product class; the rekordbox/Serato "record" feature is software-side.

## 2. Vendor handshake / keepalive / "PC mode"

### Takeaway
The FLX4 needs a periodic SysEx keepalive and query, and without it the controller drops back to its "no software connected" state. The FLX10 needs three layers. First, a 7-command vendor control-transfer unlock on ep0, so the jog LCDs stop showing "no audio driver" and the audio clock works on Linux. Second, SysEx "enter HID" plus a keepalive. Third, a proprietary HID/bulk protocol to draw waveforms on the jog screens.

### Cited Findings
- FLX4 keepalive, sent every 200 ms by the Mixxx mapping: `F0 00 40 05 00 00 04 05 00 50 02 F7` ("This was reverse engineered with Wireshark"). The same message also queries the current control positions at init ("the query seems to double as a keep alive message"). Timer: `engine.beginTimer(200, sendKeepAlive)` — [Mixxx Pioneer-DDJ-FLX4-script.js](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4-script.js)
- FLX10 Linux unlock: unbind snd-usb-audio, then send 7 vendor OUT control transfers `bmRequestType=0x40, bRequest=3` with (wValue, wIndex) = (0x0100,0xC028), (0x0000,0xC029), (0x0200,0xC013), (0x0000,0xC02B), (0x0100,0xC026), (0x0000,0xC01D), (0x0100,0xC027), then rebind snd-usb-audio. Must run as root. It must be repeated on every replug. It was reverse-engineered from the Windows "Pioneer settings utility" handshake — [flx10_unlock_v2.py](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py), [Veezuhz README](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/README.md)
- FLX10 SysEx (Pioneer manufacturer ID `00 40 05`, family prefix `00 00 04 01`):
  - ENTER_HID `F0 00 40 05 00 00 04 01 00 03 01 F7`
  - Serato-style keepalive `F0 00 40 05 00 00 04 01 00 50 31 F7`; rekordbox/VDJ variant `… 00 50 00 F7`, sent on a 200 ms timer
  - Per-deck init `F0 00 40 05 00 00 04 01 00 <11..14> 00 00 02 0E 0E 05 F7` (deck 1..4)
  - Session-start SysEx using a different manufacturer ID `00 20 7F`: `F0 00 20 7F 01 02 01 01 22 0F 0C 06 08 04 0A 02 02 05 00 00 0E 0A 0E 03 04 F7`
  - Long "mode config" SysEx that differs between rekordbox and VirtualDJ
  - Source code comments say: "These two SysEx messages on MIDI OUT are the gate that unlocks the FLX10's HID screen rendering. Without them … writes to interface 5 are silently rejected by the firmware."

  — [Veezuhz Pioneer-DDJ-FLX10-scripts.js v1.0.5](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)
- The same author reports a wall: "firmware exposes only 2 of 5 display modes despite us sending every visible byte from packet captures … The Pioneer Driver Setting Utility runs continuously on Windows during real use, and there's likely a kernel-level / firmware-level handshake we can't see in USBPcap captures" (dated 2026-05-24) — [Pioneer-DDJ-FLX10-scripts.js](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)
- Loui1979 relay approach: "The FLX10's jog LCDs only accept waveform data in HID display mode. Entering that mode is a set of 7 vendor control transfers on ep0 (captured from rekordbox). The catch: the mode does not survive a kernel-driver rebind, so the daemon must own the whole device via libusb." The daemon therefore exposes a virtual ALSA MIDI port for Mixxx and bridges MIDI (ep2 in, ep3 out), with an ep3 keepalive and ep5 screen packets. As a result, "the FLX10 is not available as a soundcard while the daemon owns it"; an isochronous-audio relay is still a TODO. It replays 324 verbatim rekordbox connect frames for display init — [Loui1979 MIXXX-FLX10 HID/README.md](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)

### Inferences
- For a product, the FLX10 is the hard case. Full jog-screen waveforms currently force a choice between (a) FLX10 audio + MIDI + basic MIDI-driven jog display and (b) waveform screens with no FLX10 audio. A production design would need a custom userspace USB driver that also handles isochronous audio, or a kernel patch/quirk that sends the vendor unlock before binding. (Hypothesis: a small kernel quirk in snd-usb-audio's `quirks.c` boot-quirk path could send the 7 control transfers at probe, removing the unbind/rebind dance.)
- The FLX4 is simple: class-compliant, plus a 200 ms SysEx keepalive from whatever MIDI host software is running.

### Gaps
- No official Pioneer documentation of the keepalive/handshake exists. Everything here is reverse-engineered, and some of it is dated May 2026, so it is fresh and unstable.
- It is unknown whether firmware 1.14 (July 2025) changed any of this.

## 3. Official MIDI message lists — structure

### Takeaway
Pioneer publishes MIDI Message List PDFs, e.g. `ddj-flx10_midi_message_list_j1.pdf`, but the pioneerdj.com media links now redirect to the AlphaTheta help center, and I could not retrieve the PDF text. The structure below is reconstructed from the Mixxx and community mappings, which follow the official lists.

### Cited Findings
- Official FLX10 list URL (now 302 → support.alphatheta.com): https://www.pioneerdj.com/-/media/pioneerdj/software-info/controller/ddj-flx10/ddj-flx10_midi_message_list_j1.pdf — found via web search. Loui1979's repo says its "MIXXX-FLX10 INDEX" folder holds "manuals, MIDI message list, spreadsheets" — [Loui1979/MIXXX-FLX10](https://github.com/Loui1979/MIXXX-FLX10). A third party re-transcribed the FLX10 catalog "from its own official PDF" — [guillain/DJ-MIDI-Studio PR #45](https://github.com/guillain/DJ-MIDI-Studio/pull/45). The pestrela/ddj repo has a "1 MIDI codes" folder of DDJ lists — [pestrela/ddj](https://github.com/pestrela/ddj/tree/main/1%20MIDI%20codes)
- FLX4 channel layout, taken from the Mixxx XML status-byte usage:
  - Deck buttons: 0x90 (deck 1) and 0x91 (deck 2)
  - Deck CCs: 0xB0 and 0xB1
  - Effects: 0x94 (BeatFX), 0x95
  - Browser/global: 0x96 notes, 0xB6 CCs (BROWSE rotate = 0xB6 CC 0x40; Shift+BROWSE = 0xB6 CC 0x64)
  - Pads: 0x97/0x99 (deck 1/2 pads) and 0x98/0x9A (shift pads)
  - Tempo fader is a 14-bit MSB/LSB pair; the XML uses `<fourteen-bit-msb/>` / `<fourteen-bit-lsb/>`
  - LED output uses the same status bytes. VU meter out = CC 0x02 on 0xB0/0xB1 (value 0–127)
  - "Track loaded" animation = Note 0x9F 0x00/0x01 0x7F

  — [Pioneer-DDJ-FLX4.midi.xml](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4.midi.xml), [Pioneer-DDJ-FLX4-script.js](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4-script.js)
- FLX4 pad modes handled by Mixxx: Hot Cue, Beat Loop, Beat Jump, Sampler, Keyshift, and stems via "Keyboard mode" pads. Not implemented: Pad FX1/FX2, Keyboard mode (pitch), Smart CFX, Smart Fader — [Pioneer-DDJ-FLX4-script.js header](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4-script.js)
- FLX10 layout (Veezuhz/Zim mapping):
  - Deck N buttons: 0x90+(N−1). Deck CCs: 0xB0+(N−1)
  - VU meters: CC 0x02 on 0xB0..0xB3
  - Hot-cue pads: 0x97/0x99/0x9B/0x9D for decks 1–4, pad P = note P−1
  - Browser: 0xB6 (Shift+rotary CC 0x64)
  - Jog-ring view buttons: 0x90 note 0x01 (left) and 0x09 (right)
  - BEAT FX channel select: notes 0x10–0x13 on 0x93
  - A 14-position BEAT FX selector

  — [Pioneer-DDJ-FLX10-scripts.js](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js), [Veezuhz README](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/README.md)
- FLX10 jog-display MIDI output, all on MIDI channel 16 (0xBF CC / 0x9F Note):
  - Rotating marker (0–359°, 14-bit): MSB CC 0x10–0x13 / LSB 0x30–0x33 (decks 1–4)
  - BPM×10: MSB 0x14–0x17 / LSB 0x34–0x37
  - Tempo %: (rate×100+100)×10, MSB 0x18–0x1B / LSB 0x38–0x3B
  - Time min/sec: CC 0x42/0x43, 0x44/0x45, 0x46/0x47, 0x48/0x49
  - Elapsed/remaining flag: Note 0x9F 0x14–0x17
  - Caveat: in HID mode, HID packet "xx 27" overrides the MIDI BPM ("HID-blank-byte overrides MIDI")

  — [Pioneer-DDJ-FLX10-scripts.js](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)
- FLX10 jog-screen HID packet types, reverse-engineered:
  - `xx27` state/time/BPM
  - `xx30` length
  - `xx35` entry count
  - `xx36` waveform
  - `xx3d` jog page
  - `xx39` hotcue
  - `xx33` album art
  - `xx2f` beatgrid
  - `xx21` deck state (rekordbox/VDJ mode)

  Waveform format is "PWV5 = 16-bit LE per entry: 5-bit height + 3-bit each low/mid/high band", downsampled at 150 fps — [Loui1979 HID/README.md](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)

### Inferences
- Both controllers follow the long-standing DDJ-400/DDJ-1000 layout: a per-deck channel, pads on 0x97+ with odd/even channels for normal/shift, CC 0x02 VU. That is why the FLX4 mapping derives from the DDJ-400 mapping and the FLX10 mapping from a DDJ-1000 mapping.
- "PWV5" matches rekordbox's ANLZ color waveform tag name, which suggests the jog screen consumes rekordbox-format waveform data.

### Gaps
- I did not read the official PDF text, so I could not confirm official jog-rotation encoding (relative, centered at 0x40), touch notes, 14-bit channel-fader/EQ assignments, or the full pad-mode note maps. Obtain the PDFs from the AlphaTheta help center manually.
- The FLX10 Track Separation/stems control MIDI assignments were not confirmed.

## 4. DDJ-FLX10 specifics

### Takeaway
The FLX10 is a 4-channel, 4-deck controller. It needs a 12 V/3 A AC adapter (not bus powered) and has 2 USB-C ports. Its sound card is 24-bit/44.1 kHz. It has 2 line + 2 phono/line inputs (DVS-capable), 2 mics, master XLR + RCA, booth TRS, dual headphone jacks, and DMX out. Its 206 mm jogs carry on-jog LCDs driven partly by MIDI (ch16) and fully (waveform) by a proprietary HID-mode protocol.

### Cited Findings
- Power "DC 12 V, 3 000 mA". Ports and I/O:
  - "2 USB C ports"
  - Line in 2× RCA; Phono/Line in 2× RCA
  - Mic 1 XLR/¼" TRS combo + 1 additional ¼" TRS
  - Master out XLR + RCA; Booth ¼" TRS
  - Headphones ¼" + 3.5 mm
  - DMX via XLR 3-pin
  - 4 channels/decks, 16 hot cues per channel, sampler "16 slot x 4 bank", jog wheel 206 mm, weight 6.7 kg

  — [Pioneer NZ DDJ-FLX10 specifications](https://pioneernz.co.nz/pages/specifications-ddj-flx10)
- "The DDJ-FLX10 isn't USB bus powered. Ensure to connect the supplied AC adapter to the unit." — [AlphaTheta Help Center](https://support.alphatheta.com/en-US/articles/16752264950809?product=16715825715481)
- The jog display shows deck info plus a scrolling waveform, time, BPM, rotating marker, and key/hotcue indicators. The jog-page mode cycling is host-driven: "The FLX10 firmware does NOT cycle modes on its own from these buttons; rekordbox drives the cycle by sending an HID xx 3D packet." — [Pioneer-DDJ-FLX10-scripts.js](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js), [Loui1979 HID/README.md](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)
- USB endpoints seen by the relay daemon: ep2 = MIDI in (controls), ep3 = MIDI out (LEDs/VU/SysEx) plus keepalive, ep4 read (HID session), ep5 = jog-screen packets. The HID screen interface is "interface 5" per the Veezuhz script comments — [Loui1979 HID/README.md](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md), [Pioneer-DDJ-FLX10-scripts.js](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)
- VirtualDJ's FLX10 setup offers a preset "if speakers are connected to the Master Output of the DDJ-FLX10" and tells users to install Pioneer drivers on Windows/macOS. VDJ requires a Pro licence (10-minute limit otherwise) — [VirtualDJ DDJ-FLX10 Setup](https://virtualdj.com/manuals/hardware/pioneer/ddjflx10/setup.html)

### Inferences
- There are 2 USB-C ports because the FLX10 supports two computers (two-PC switchover), as on other Pioneer 4-channel units. UNVERIFIED for the FLX10 specifically.
- The FLX10 has physical inputs (phono/line, mic), so its mixer almost certainly runs these through the internal DSP to master without a PC. Whether a full "stand-alone mixer mode" exists (all 4 channels mixing external sources with no USB host) was not confirmed from a primary source.
- The RPi can't power the FLX10. The FLX10 has its own 12 V supply, so it puts negligible load on the Pi's USB current budget.

### Gaps
- USB audio output map (master 1/2, headphones 3/4, booth separate?) and inputs (how many capture channels for DVS/external/mic) were not confirmed.
- The Track Separation (stems) hardware controls exist on the FLX10 per marketing, but I did not verify their MIDI mapping.
- Stand-alone mixer mode behaviour was not confirmed.

## 5. DDJ-FLX4 specifics

### Takeaway
The FLX4 is a 2-deck, USB-audio/MIDI class-compliant controller with a 4-output USB audio interface (Master 1-2, Headphones 3-4) and full Mixxx support in the upstream repo. It needs a 200 ms SysEx keepalive. Smart CFX and Smart Fader are software-side features that Mixxx does not implement.

### Cited Findings
- 2-deck controller; "USB audio and MIDI class compliant"; Master outputs 1-2, Headphones outputs 3-4; firmware 1.02 used for the mapping — [Mixxx manual DDJ-FLX4](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4)
- The upstream Mixxx mapping (author Robert904, based on the DDJ-400 mapping, `mixxxVersion="2.6"`) ships in mixxxdj/mixxx `res/controllers/`. It implements mixer, jogs (vinyl/scratch + outer nudge), hot cue/beat loop/beat jump/sampler/keyshift pads, BeatFX on Effect Unit 1, and stems via pads. "Not implemented yet: Smart CFX, Smart fader" — [Pioneer-DDJ-FLX4.midi.xml](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4.midi.xml), [Pioneer-DDJ-FLX4-script.js](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4-script.js)
- Dimensions 482 × 59.2 × 272.8 mm, 2.1 kg — [pioneerdj.com FLX4 specs](https://www.pioneerdj.com/en/product/controller/ddj-flx4/black/specs/)
- Linux user threads exist about FLX4 on Fedora and Linux Mint, including "on board sound card freezes Mixxx" and "MIXXX is not recognizing soundcard as viable audio output". Contents were not readable (forum blocks crawlers) — [Fedora thread](https://mixxx.discourse.group/t/help-wanted-for-setting-up-ddj-flx4-on-fedora-linux/33573), [Mint thread](https://mixxx.discourse.group/t/linux-mint-22-1-cinnamon-ddj-flx4-on-board-sound-card-freezes-mixxx/31147), [soundcard thread](https://mixxx.discourse.group/t/pioneer-ddj-flx4-mixxx-is-not-recognizing-soundcard-as-viable-audio-output-issue-problem/27607)

### Inferences
- The FLX4 is USB bus-powered via USB-C. This is widely stated by retailers, but I could not load a primary spec page with power figures, so treat it as UNVERIFIED. The absence of any DC jack in the spec set points the same way.
- On the FLX4, headphone cueing is done by the host software sending the cue mix to USB outputs 3-4. There's no hardware cue bus independent of the PC, so Mixxx's headphone output must be assigned to channels 3-4.
- Mixxx does not support the "4 deck" switching, beyond what the mapping code shows (2-deck only).

### Gaps
- FLX4 bus-power current draw, sample rate and bit depth were not found from a primary source.
- Whether the FLX4 has any stand-alone mixer mode (audio through with no host) is unknown. It has no external inputs, so this is likely moot.

## 6. Firmware updates

### Takeaway
FLX10 firmware is distributed as a Windows .exe and a separate macOS updater. The latest is v1.14 (29 Jul 2025, adds djay Pro Mac/Win support). No Linux updater exists, so a Windows/macOS machine is needed for updates.

### Cited Findings
- DDJ-FLX10 firmware v1.14, released July 29, 2025: "Algoriddim's djay Pro for Mac and djay Pro for Windows are now supported." Delivered as `DDJ-FLX10_v114_WIN.zip` → `DDJ-FLX10_v114.exe`; a macOS version is separate — [AlphaTheta Help Center: DDJ-FLX10 Firmware for Windows](https://support.alphatheta.com/en-US/articles/16716323677721?product=16715825715481); update guide PDF: [DDJ-FLX10_update_manual_e_10.pdf](https://downloads.support.alphatheta.com/firmwares/dj-controllers/DDJ-FLX10/DDJ-FLX10_update_manual_e_10.pdf)
- v1.13: auto-off time changed to 20 minutes when Power Management is on (EU Ecodesign), and "Auto Standby" was renamed "Power Management" — [Pioneer DJ news: FLX10 firmware 1.13](https://www.pioneerdj.com/en/news/2024/ddj-flx10-firmware-update-113/). There is also a 1.12 news post — [Pioneer DJ news 2023](https://www.pioneerdj.com/en-us/news/2023/ddj-flx10-firmware-update-ver-112/)
- The FLX4 Mixxx mapping was built on FLX4 firmware 1.02 — [Mixxx manual](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4)

### Inferences
- The FLX10's 20-minute auto power-off (Power Management) could switch the unit off in a standalone RPi build during idle. Disable it in the controller's utility settings mode (Pioneer "utilities" setting; method UNVERIFIED).
- The flashing protocol is not open, so plan firmware updates as a factory/service step on a Windows/macOS machine.

### Gaps
- The latest FLX4 firmware version and its changelog were not retrieved.
- Whether v1.14 altered the SysEx/HID handshake is unknown.

## 7. Linux software support and reverse-engineering repos

### Takeaway
Mixxx upstream supports the FLX4 (and the DDJ-400/SB3) but not the FLX10. FLX10 support lives in active 2026 community repos (Veezuhz, Loui1979), in a draft mixxxdj CI run, and in an open request in the "mixar" project. VirtualDJ, djay, rekordbox and Serato have no Linux builds.

### Cited Findings
- Upstream mixxxdj/mixxx `res/controllers/` (main, 2026-09-23 check): `Pioneer-DDJ-FLX4.midi.xml`, `Pioneer-DDJ-400.midi.xml` and `Pioneer-DDJ-SB3.midi.xml` exist (HTTP 200). No `Pioneer-DDJ-FLX10.midi.xml` exists (404). Mixxx manual pages exist for the FLX4 and DDJ-SB3; none for the FLX10/FLX6/REV1/DDJ-1000 in 2.5/2.6 — direct fetch of [raw.githubusercontent.com/mixxxdj/mixxx/main/res/controllers/](https://github.com/mixxxdj/mixxx/tree/main/res/controllers) and [manual.mixxx.org](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4)
- A mixxxdj GitHub Actions run titled "Pioneer ddj flx10 mapping" exists, which suggests an in-progress PR (status unknown) — [mixxxdj/mixxx actions run 20494868440](https://github.com/mixxxdj/mixxx/actions/runs/20494868440)
- Community FLX10 Mixxx mapping v1.0.x by Marc Zischka (Zim) with Victor Pineda (Veezuhz), adapted from Arnold Kalambani's DDJ-1000 mapping. It includes the non-HID (MIDI only, "most stable") version plus HID screen work — [Veezuhz/Mixxx_FLX10_Controller_Mapping](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping)
- Loui1979/MIXXX-FLX10: a MIDI mapping for Mixxx 2.6+/2.7 nightly, plus a Python libusb relay daemon (pyusb + python-rtmidi) that owns the device and drives the jog screens. Status at fetch time: mode switch, screens, MIDI relay and LED/VU work; the live waveform hardware test and the FLX10-as-soundcard path are pending — [Loui1979/MIXXX-FLX10](https://github.com/Loui1979/MIXXX-FLX10), [HID/README.md](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)
- Mixxx forum threads: "Pioneer DDJ-FLX10 (Good scratch and JOG displays) Mixxx 2.6", "DDJ FLX10 HID mapping (static wave forms show)", "Pioneer DDJ-FLX-10". Content was not fetchable — [thread 33085](https://mixxx.discourse.group/t/pioneer-ddj-flx10-good-scratch-and-jog-displays-mixxx-2-6/33085), [thread 33783](https://mixxx.discourse.group/t/ddj-flx10-hid-mapping-static-wave-forms-show/33783), [thread 28683](https://mixxx.discourse.group/t/pioneer-ddj-flx-10/28683)
- The mixar issue (opened 2026-09-06) requests native FLX10 jog-display output. It calls the protocol "proprietary", and notes the existing experimental implementation "has no declared license and is reference material only; do not copy its code without compatible licensing" — [geovannimp/mixar#291](https://github.com/geovannimp/mixar/issues/291)
- Other Pioneer Linux RE repos: [tildearrow/mixxx-pioneer-ddj-sx2](https://github.com/tildearrow/mixxx-pioneer-ddj-sx2), [ardje/Mixxx-Pioneer-DDJ-SX3](https://github.com/ardje/Mixxx-Pioneer-DDJ-SX3), [pestrela/ddj MIDI codes](https://github.com/pestrela/ddj/tree/main/1%20MIDI%20codes). There's also a community djay FLX10 mapping — [Algoriddim forum](https://community.algoriddim.com/t/ddj-flx10-unofficial-mapping/23148)
- VirtualDJ supports the FLX10 with a Pro licence (Win/macOS only) — [VirtualDJ FLX10 setup](https://virtualdj.com/manuals/hardware/pioneer/ddjflx10/setup.html)

### Inferences
- Licensing risk: the Veezuhz FLX10 RE code has no declared license (per the mixar issue), so a commercial product should clean-room re-implement from the documented byte sequences/protocol notes, or get explicit permission.
- For an RPi product, the FLX4 is "works today". The FLX10 is "MIDI + audio work after the unlock; screens are R&D".

### Gaps
- The FLX10 mixxxdj PR number/status was not confirmed (GitHub API access was blocked in this environment).
- Traktor has no Linux build and no official FLX10/FLX4 support; not researched further.

## 8. Raspberry Pi 5 power / USB considerations

### Takeaway
Only the FLX4 draws bus power. The FLX10 is self-powered (12 V/3 A adapter).

### Cited Findings
- The FLX10 is not bus powered and needs its AC adapter (DC 12 V 3 A) — [AlphaTheta Help Center](https://support.alphatheta.com/en-US/articles/16752264950809?product=16715825715481), [Pioneer NZ specs](https://pioneernz.co.nz/pages/specifications-ddj-flx10)

### Inferences
- The Raspberry Pi 5's documented behaviour is general knowledge, not retrieved in this session (UNVERIFIED here; confirm in the RPi documentation). The downstream USB current limit is 600 mA total by default, and 1.6 A when the Pi is powered by the official 5 V/5 A PD supply (or `usb_max_current_enable=1` is set).
  - A bus-powered FLX4 (typically ≤500 mA–900 mA for this class; exact figure not found) should therefore run on the 5 A PSU.
  - Avoid 3 A supplies, which cap the USB budget at 600 mA shared across all ports.
  - For robustness, a powered USB hub or the 5 A supply is recommended.
- The FLX10 on the Pi should draw only USB signalling current. However, the Pi and the FLX10 with 12 V adapter share an audio ground through USB, so plan for ground-loop hum (common with USB-powered audio chains).

### Gaps
- Measured FLX4 bus current is not published in any source I could reach.

## 9. Related Pioneer controllers — cheap later support (brief)

### Takeaway
The DDJ-400 and DDJ-SB3 have upstream Mixxx mappings, and the FLX4 mapping derives from the DDJ-400. The DDJ-SX3/RB/RR/SR2/800 need kernel quirks (vendor-class audio), and those quirks already exist upstream. The FLX6, REV1 and DDJ-1000 have no upstream Mixxx mapping under the checked filenames.

### Cited Findings
- Upstream Mixxx mapping files present: DDJ-400, DDJ-SB3, DDJ-FLX4. Not found at `Pioneer-DDJ-<model>.midi.xml`: FLX6, FLX6-GT, REV1, DDJ-1000, DDJ-800, DDJ-SX3. Those models may exist under other filenames — UNVERIFIED — [mixxxdj/mixxx res/controllers](https://github.com/mixxxdj/mixxx/tree/main/res/controllers)
- Kernel audio quirks exist for DDJ-SX3 (12 out/10 in @ 44.1), DDJ-RB (4 out), DDJ-RR (6 out/4 in), DDJ-SR2 (4 out/6 in), DDJ-800 (6 out/6 in) — [quirks-table.h](https://github.com/torvalds/linux/blob/master/sound/usb/quirks-table.h)
- USB IDs: DDJ-400 2b73:0026, DDJ-SB3 2b73:0019, DDJ-200 2b73:002a — [linux-hardware.org](https://linux-hardware.org/?view=search&vendorid=2b73)
- A DDJ-1000 Mixxx mapping (Arnold Kalambani) exists as a community mapping and was the basis for the FLX10 script — [Pioneer-DDJ-FLX10-scripts.js header](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)

### Inferences
- The DDJ-400 shares the FLX4's MIDI layout and keepalive family, so it's the cheapest add-on. The FLX6 and REV1 likely follow the same Pioneer DDJ MIDI conventions but would need new mappings.

### Gaps
- USB IDs for the FLX6, REV1 and DDJ-1000 were not found in this pass, nor was their class-compliance status.
