# An FLX10 standalone unit on Raspberry Pi 5 and Mixxx

The open-source parts needed to turn a Pioneer DDJ controller and a Raspberry Pi 5 into a laptop-free, rekordbox-free standalone unit already exist. What is missing is the integration layer and the FLX10's USB behaviour. **Mixxx is the only open-source engine mature enough to build on.** It is GPL-2.0-or-later and actively developed (last commit 2026-09-22). It ships an official DDJ-FLX4 mapping and already reads rekordbox USB exports, including playlists, beatgrids, hot cues, memory cues and loops. Three Pi projects already show the appliance pattern works: fayaaz/mixxx-pi-gen (a pi-gen image with a sway kiosk), ghztomash/StandaloneMixxx (Pi 5 with DDJ-FLX4) and xsploit/PiFlex (Pi 5 with a 10" Touch Display 2 and a DDJ-FLX6, reading rekordbox USBs). None of the three supports the DDJ-FLX10, and none publishes latency or xrun measurements. **The FLX4 works on Linux today:** it is class-compliant and only needs a 200 ms SysEx keepalive. **The FLX10 is the hard case.** Upstream Mixxx has no mapping for it. Linux needs a reverse-engineered, root-only "unlock" at every connect. The only jog-screen waveform implementation takes the whole USB device away from the kernel, so **the FLX10 stops working as a sound card while its screens are driven**. The key community code also has no declared license. The recommended blueprint therefore keeps upstream Mixxx as unmodified as possible and builds the appliance around it in eight layers. Following the owner decisions below, the MVP is an **FLX10 unit**: MIDI plus audio, with the jog screens showing only the MIDI-driven BPM, time and position readouts, and beat-matching waveforms on the 7" touchscreen. FLX4 support follows as a cheap add-on, and jog-screen waveforms are shelved. (The research alone favoured the FLX4 as the lower-risk start; the owner has an FLX10 on hand, which decides it.) Everything below is Phase 1 design; no code has been written. Status tags used throughout: **[V]** verified fact with a source, **[R]** recommendation or design choice, **[U]** unverified inference that needs a bench test or a primary source.

## Owner decisions (2026-09-23)

These decisions from the project owner (Frank) override anything later in this document that conflicts with them:

- **D1 — FLX10 jog-screen waveforms are nice-to-have and shelved.** Beat-matching waveforms live on the touchscreen. The FLX10 ships with MIDI-driven jog readouts (Option A). T13 becomes an optional research spike, and Phase 5 is parked until the core product is done.
- **D2 — The reference display is the 7" Raspberry Pi Touch Display 2** (720x1280 native portrait, used as 1280x720 landscape, 5-point touch, 2-lane DSI). It is the main waveform and browsing surface. The 10" panel is an optional later upgrade.
- **D3 — Frank is the bench operator** and runs every T-series test. Agents write the scripts and result templates and analyse the logs he commits.
- **D4 — This is a private research project with no public release planned.** The project isn't distributed, so GPL source obligations don't apply yet. The community FLX10 code may be studied and adapted for private use. The clean-room process and the renaming are deferred and only come back if the project ever goes public (see the licensing section).
- **D5 — FLX10 first.** The FLX10 is the hardware on hand, so it is the MVP controller and the only one on the Phase 2 bench. The FLX4 moves to a later add-on phase; it needs little work because Mixxx already ships its mapping.

## Mixxx is the only viable engine, and three Pi projects already prove the pattern

The landscape splits into one serious engine, several Pi-specific integration projects built on it, and a set of format and protocol libraries. Mixxx's stable line is **2.5.6 (released March 2026, described as "the last 2.5 release")** ([Mixxx news](https://mixxx.org/news/2026-03-27-mixxx-2_5_6-released/)). **2.6 has been in beta since 11 May 2025** and is still listed as "Unreleased" in the changelog on main ([CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [2.6 beta announcement](https://mixxx.org/news/2025-05-11-mixxx-2_6_beta-released/)). The download page says 2.6 is not intended for live use and offers 2.7 only as alpha snapshots ([mixxx.org/download](https://mixxx.org/download/)). The 2.6 features that matter here are:

- playback of pre-separated STEM files
- a controller screen renderer with an OpenGL ES path
- a QGLES2 build option for Unix
- MIDI Through available outside developer mode
- `--rescan-library`
- stems and Key Shift for the FLX4

([CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)). There are **no official Linux arm64 binaries**. Debian trixie packages Mixxx 2.5.0 and sid packages 2.5.6, so any 2.6/2.7 build must be compiled by the project ([sources.debian.org](https://sources.debian.org/src/mixxx/), [mixxx.org/download](https://mixxx.org/download/)).

The alternatives do not compete. xwax only does timecode vinyl, and Mixxx already vendors its code. Giada is a loop machine. OpenDJ (JUCE, GPLv3) describes itself as "early development, but it mixes" ([OpenDJ](https://github.com/s4turns/opendj), [Mixxx lib/xwax](https://github.com/mixxxdj/mixxx/tree/main/lib/xwax)). No Rust or other native DJ engine of any maturity turned up. A commercial Mixxx image, DJPI, sells for €39.90–€79.90 per Pi. It claims 80+ mappings, boot into Mixxx in about 60 s, and VNC/web control, but it offers no dedicated touch UI ([djpi.app](https://djpi.app/)). It shows there is demand, but it cannot be built on.

| Project | What it is | Status (Sept 2026) | Suitability for this blueprint |
|---|---|---|---|
| [mixxxdj/mixxx](https://github.com/mixxxdj/mixxx) | C++/Qt6 DJ engine, library, mappings, GPL-2.0+ | Very active; 2.5.6 stable, 2.6 beta, 2.7 alpha | **Core engine [R]** |
| [fayaaz/mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen) | pi-gen image: 64-bit Trixie, Mixxx 2.5, sway autostart, `preempt=full`, performance governor, "working OpenGL waveforms" | Nightly with Mixxx 2.5.6+ as of Aug 2026 ([releases](https://github.com/fayaaz/mixxx-pi-gen/releases)) | Fastest bench bring-up image; source of recipes. Not hardened: default password, writable root, desktop extras |
| [xsploit/PiFlex](https://github.com/xsploit/PiFlex) | Pi 5 appliance: rpi-image-gen, direct ALSA, optional PREEMPT_RT, sway kiosk, rekordbox USB (incl. PWV6/7 waveforms), rollback updates; app is BiteDJ (a Mixxx fork) | About 80 commits, 1 star; its own zero-xrun acceptance gate is stated as a requirement a release "must still pass", with no passing results published ([OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)) | **Best reference architecture [R]**; too young to depend on |
| [ghztomash/StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx) | Guide: Pi 5, HyperPixel 800x480, FLX4/FLX2, LateNightMini skin, RT limits, custom Mixxx 2.7 fork with rekordbox waveform overviews and cover art | Last commit 2026-08-15; no license file | Proof that Pi 5 + FLX4 works; ideas only unless the author adds a license |
| [EmperorJack/mixxx-pi-config](https://github.com/EmperorJack/mixxx-pi-config), [bvobart/pi-dj](https://github.com/bvobart/pi-dj) | Pi 4 configs | Dormant (2023, 2024); no license files | Historical reference |
| [schmic/mixxx-touchqml-skin](https://github.com/schmic/mixxx-touchqml-skin) | Experimental touch-first QML skin, 1024x600–1920x1080 | Active, 1 star; transport/mixer/pad modes unfinished | Watch; candidate base for a later touch UI |
| [Veezuhz FLX10 mapping](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping), [Loui1979/MIXXX-FLX10](https://github.com/Loui1979/MIXXX-FLX10) | Community FLX10 MIDI mappings, Linux unlock script, libusb jog-screen daemon | Active 2026; Veezuhz code reported as having **no declared license** ([mixar #291](https://github.com/geovannimp/mixar/issues/291)) | **Fork base for the FLX10 mapping and unlock** (private use, D4) |
| rekordbox format libs: [rekordcrate](https://github.com/holzhaus/rekordcrate) (MPL-2.0), [crate-digger](https://github.com/Deep-Symmetry/crate-digger) (EPL-2.0), [pyrekordbox](https://github.com/dylanljones/pyrekordbox) (MIT), [rekordbox-pdb](https://github.com/fragmede/rekordbox-pdb) (MIT, read+write) | Parsers for export.pdb/ANLZ; pyrekordbox also handles encrypted Device Library Plus | All active 2025–26 | Needed only beyond what Mixxx already reads |
| Pro DJ Link: [beat-link](https://github.com/Deep-Symmetry/beat-link), [prolink-connect](https://github.com/EvanPurkhiser/prolink-connect) | Join CDJ networks | Active | Out of scope for v1 |

The earlier Pi builds keep hitting the same problems, and those problems should shape the design. DJ TechTools' 2020 Pi 4 + DDJ-400 build found the waveform renderer "easily one of the most CPU-hungry parts of Mixxx, apart from the audio stretching". It also found that BPM/key analysis slowed the system, and that Samba shares stuttered where local USB storage did not ([DJTT](https://djtechtools.com/2020/11/05/building-a-standalone-ddj-400-with-a-raspberry-pi-and-mixxx/)). A 2020 Pi 3 build reached **under 20 ms latency with no underruns** without an RT kernel or JACK. It had to switch controllers because the Pi could not supply enough USB current ([Mixxx news](https://mixxx.org/news/2020-08-22-portable-mixxx-setup/)). Pi 4-era GLSL waveform failures ([Mixxx Discourse](https://mixxx.discourse.group/t/raspberry-pi-4-opengl-waveform/20206)) look fixed on Pi 5 under Wayland: mixxx-pi-gen v1.2 moved Mixxx onto native qt6-wayland and claims working OpenGL waveforms ([releases](https://github.com/fayaaz/mixxx-pi-gen/releases)). That still needs a bench test at the 7" panel's 1280x720 **[U]**. The most important gap: **no source publishes Pi 5 Mixxx latency, xrun, CPU, thermal or analysis-speed numbers**, so the Phase 2 bench suite below is the first real evidence this project will have.

## The FLX4 works today; the FLX10 forces a trade between audio and jog screens

The two controllers need very different amounts of work, and that difference sets the order of the roadmap.

**DDJ-FLX4 (USB 2B73:0045).** It is "USB audio and MIDI class compliant" and presents a 4-channel output: **Master on 1-2, Headphones on 3-4** ([Mixxx manual](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4), [linux-hardware.org](https://linux-hardware.org/?view=search&vendorid=2b73)). The upstream mapping has shipped since Mixxx 2.4.0. It was derived from the DDJ-400 mapping and built against FLX4 firmware 1.02. Supported: jog scratch/nudge, hot cues, beat loop, beat jump, sampler and Effect Unit 1. 2.6 adds stems and Key Shift. **Not implemented: Smart CFX, Smart Fader, Pad FX and Keyboard mode** ([Mixxx manual 2.6](https://manual.mixxx.org/2.6/en/hardware/controllers/pioneer_ddj_flx4)). The only vendor-specific behaviour is a keepalive, `F0 00 40 05 00 00 04 05 00 50 02 F7`, which the mapping sends every 200 ms; without it the controller returns to its "no software" state ([FLX4 script](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4-script.js)). That keepalive already lives in the mapping, so no separate daemon is needed. The one hardware risk is power. The FLX4 is believed to be USB bus-powered **[U]**, and **a Pi 5 limits downstream USB to 600 mA unless it runs on a 5 V/5 A supply, which raises the limit to 1.6 A** ([Raspberry Pi docs](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/raspberry-pi/power-supplies.adoc)). The 10" Touch Display 2 also draws its power from the Pi ([Raspberry Pi news](https://www.raspberrypi.com/news/a-new-10-raspberry-pi-touch-display-2-available-now-at-80/)).

**DDJ-FLX10 (USB 2B73:0041).** It is a 4-deck controller with its own **12 V/3 A adapter (not bus-powered)**. Its sound card is fixed at **24-bit/44.1 kHz**. It has phono/line and mic inputs, booth out and DMX ([Pioneer NZ specs](https://pioneernz.co.nz/pages/specifications-ddj-flx10), [AlphaTheta Help](https://support.alphatheta.com/en-US/articles/16752264950809?product=16715825715481)). Neither controller has a snd-usb-audio quirk entry, so both go through the generic class driver ([quirks-table.h](https://github.com/torvalds/linux/blob/master/sound/usb/quirks-table.h)). On Linux, though, the FLX10 needs three vendor-specific layers:

1. **Unlock.** Unbind snd-usb-audio, send seven vendor control transfers (`bmRequestType=0x40, bRequest=3`, wIndex 0xC028…0xC027), then rebind. This runs as root, has to be repeated on every replug, and was reverse-engineered from the Windows settings utility. Without it the jogs show "no audio driver" and the audio clock may not come up ([flx10_unlock_v2.py](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py)).
2. **SysEx session.** An "enter HID" message, a 200 ms keepalive and per-deck init messages. MIDI channel 16 CCs drive the jog screens' rotating marker, BPM, tempo and time ([FLX10 scripts](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)).
3. **HID waveform protocol.** A proprietary protocol on interface 5 using packet types xx27/xx36/xx3d. It carries PWV5-encoded waveforms at 150 fps.

The third layer causes the conflict. In Loui1979's words, HID display mode "does not survive a kernel-driver rebind, so the daemon must own the whole device via libusb". As a result **"the FLX10 is not available as a soundcard while the daemon owns it"**, and live waveform upload was still awaiting a hardware test ([HID README](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)). The Veezuhz author also reported in May 2026 that the firmware "exposes only 2 of 5 display modes despite us sending every visible byte from packet captures" ([FLX10 scripts](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)).

So today an FLX10 build has to choose. **Option A** keeps FLX10 audio and MIDI, and the jog screens show only the MIDI-driven readouts (marker, BPM, tempo, time). **Option B** gets waveform jog screens but needs an external audio interface. The FLX10's 20-minute auto power-off in firmware 1.13+ ([Pioneer DJ news](https://www.pioneerdj.com/en/news/2024/ddj-flx10-firmware-update-113/)) is a smaller trap for a unit that sits idle between sets. Firmware updates need a Windows or macOS machine ([AlphaTheta](https://support.alphatheta.com/en-US/articles/16716323677721?product=16715825715481)), so firmware versions have to be pinned in a compatibility matrix.

One hypothesis could remove the trade-off: a snd-usb-audio boot quirk that sends the seven transfers at probe time, before the class driver binds. That would make the unbind/rebind dance unnecessary and might let HID mode and audio coexist **[U]**. It is the single most valuable FLX10 experiment, and test T13 below covers it.

## Reference architecture: eight layers around a lightly patched Mixxx

The design principle is **keep Mixxx close to upstream and put appliance behaviour in separate, replaceable services**. Mixxx has **no network, OSC or HTTP control API**: OSC exists only as a 2014 wiki proposal and an abandoned fork ([Osc Backend wiki](https://github.com/mixxxdj/mixxx/wiki/Osc-Backend), [mixxx_osc](https://github.com/me9umiii/mixxx_osc)). Its supported extension points are controller mappings (MIDI/HID/bulk plus JavaScript), virtual ALSA MIDI ports, command-line flags such as `--full-screen`, `--settings-path`, `--resource-path`, `--controller-debug` and `--safe-mode`, and skins ([cmdlineargs.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/util/cmdlineargs.cpp)). Loui1979's daemon already shows the out-of-process pattern: it exposes a virtual ALSA MIDI port and exchanges private `F0 7D` SysEx with the mapping ([HID README](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)). The layered architecture below is a **[R]** proposal.

```
┌──────────────────────────────────────────────────────────────────────────┐
│ L7 Touch UI     Mixxx touch skin (in-process)  +  System shell strip     │
│                 (eject / shutdown / Wi-Fi / update)  +  wvkbd keyboard   │
├──────────────────────────────────────────────────────────────────────────┤
│ L4 Mixxx engine pinned upstream tag + small patch queue; --full-screen,  │
│                 --settings-path=/data/mixxx; ALSA hw: direct             │
├───────────────────────────────┬──────────────────────────────────────────┤
│ L5 Controller layer           │ L6 Library / media layer                 │
│  mappings (FLX4, FLX10)       │  udisks2 automount /media/<label>        │
│  flx10-unlock (udev→systemd)  │  Mixxx rekordbox feature (export.pdb)    │
│  keepalive (in mapping JS)    │  OneLibrary bridge (later)               │
│  jog-screen daemon (R&D)      │  analysis scheduler, safe eject          │
├───────────────────────────────┴──────────────────────────────────────────┤
│ L3 Display/kiosk  sway (or cage) Wayland, Qt6 wayland, no fcitx5, KMS    │
├──────────────────────────────────────────────────────────────────────────┤
│ L2 Kernel/audio   linux-image-rpi-2712, preempt=full, IRQ/CPU affinity,  │
│                   performance governor, RT limits, udev card names       │
├──────────────────────────────────────────────────────────────────────────┤
│ L1 Image/OS       rpi-image-gen Trixie minbase, read-only root +         │
│                   /data partition                                        │
│ L8 Update/hardening  signed app bundles + rollback → A/B later; no USB   │
│                   autorun; SSH off                                       │
└──────────────────────────────────────────────────────────────────────────┘
```

**L1 Image/OS.** Build with Raspberry Pi's declarative rpi-image-gen on a Debian 13 minbase, as PiFlex does, rather than the desktop-oriented pi-gen ([rpi-image-gen](https://github.com/raspberrypi/rpi-image-gen), [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)). Raspberry Pi OS moved to the 6.18 LTS kernel in its 2026-06-18 release ([Phoronix](https://www.phoronix.com/news/Raspberry-Pi-OS-2026-06-18)).

**L2 Kernel/audio.** Start from mixxx-pi-gen's proven baseline: stock kernel, `preempt=full`, performance governor ([mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen)). Add PiFlex's direct-ALSA setup with CPU/IRQ affinity and no PulseAudio or PipeWire server. Keep PREEMPT_RT, which has been mainline since 6.12 but has no official Pi package found, as a contingency. Avoid `threadirqs` until it has been tested, because it caused kernel panics on Pi 3 ([mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen)).

**L3 Display/kiosk.** Use sway with Qt6 on Wayland, the path both appliance projects use. Keep fcitx5 out of the kiosk: Mixxx issue #17113 is a SIGSEGV inside fcitx5-qt teardown on Wayland ([issue #17113](https://github.com/mixxxdj/mixxx/issues/17113)). **Per owner decision D2, the reference panel is the Touch Display 2 7" (720x1280 native portrait, run as 1280x720 landscape, 5-point touch, 2-lane DSI, $60)** (research notes; Raspberry Pi product news Nov 2024). At about a third of the 10" panel's pixels, it also lightens the GPU load for scrolling waveforms. The layout has to be dense: waveforms across the top, with a compact library (roughly 6–8 rows) below that expands to full screen for browsing. The browse knob stays the main way to navigate. The **10" panel (1200x1920, 10-point touch, $80, Pi 5 only, 4-lane DSI)** ([Raspberry Pi news](https://www.raspberrypi.com/news/a-new-10-raspberry-pi-touch-display-2-available-now-at-80/)) is an optional upgrade. It is closer to the XDJ-AZ's 10.1" browser, which shows 13 rows ([AlphaTheta](https://alphatheta.com/en/product/all-in-one-dj-system/xdj-az/black/)).

**L5 Controller layer and L6 Library layer.** These are covered by the decisions below.

**L7 Touch UI.** Split it in two. DJ functions stay inside Mixxx as a touch-tuned legacy skin, because the QML "3.0" UI is still flagged "highly unstable" ([cmdlineargs.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/util/cmdlineargs.cpp)). Appliance functions such as eject, shutdown, Wi-Fi and updates go in a small, separate shell strip, much like the waybar buttons mixxx-pi-gen and mixxx-pi-config already use ([mixxx-pi-config](https://github.com/EmperorJack/mixxx-pi-config)).

**L8 Update/hardening.** Take PiFlex's rollback updater but add signatures, since that project itself notes "Checksums detect corruption, not publisher authenticity" ([PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)). Also, Engine OS shipped a hidden launcher that accepts unsigned ZIP payloads, which is a direct warning against any USB autorun ([RandomCPU](https://randomcpu.com/denon-engine-os-test-app-launcher/)).

### Architecture decision records (proposed)

Each entry is a **[R]** recommendation. The "Evidence" column separates cited facts from inferences. Settle each ADR in `docs/adr/` before Phase 2 code starts, and reopen it if a bench test contradicts it.

| ADR | Decision | Alternatives considered | Rationale & evidence | Risk |
|---|---|---|---|---|
| 001 Engine | Mixxx as the only audio/DJ engine, used in-process, with a **thin patch queue** on a pinned upstream tag (no deep fork) | BiteDJ/PiFlex fork; OpenDJ; write a new engine | Only mature option [V]. BiteDJ has 1 maintainer and 1 star [V]. A deep fork repeats StandaloneMixxx's custom-2.7 maintenance burden | Patches that aren't upstreamed pile up. Mitigation: upstream every generic fix |
| 002 Mixxx version | **FLX10 MVP on a pinned 2.6 branch commit built from source** (D5), because the community FLX10 mappings target 2.6+. Backport the hidden-`.PIONEER` fix ([#16895](https://github.com/mixxxdj/mixxx/pull/16895)) if it isn't already in. Fall back to porting the mapping to 2.5.x only if the 2.6 build fails the T3 soak. Move to the 2.6 final release when it ships | 2.5.x stable with a back-ported mapping; 2.7 alpha | 2.6 is "not intended for live use" [V]. The FLX10 community mapping targets 2.6+ [V]. FLX4 stems and Key Shift are 2.6-only [V]. 2.6 has been in beta for about 16 months, so waiting for it carries schedule risk [V] | Running a beta in a live setting; the T3 and a 4-hour soak are the gate [U] |
| 003 Image builder | rpi-image-gen, Trixie minbase, declarative layers. Use the mixxx-pi-gen image as-is for Phase 2 benching only | pi-gen fork of mixxx-pi-gen; Yocto/Buildroot (Engine OS uses Yocto scarthgap ([deathcamel58](https://deathcamel58.github.io/denon-reverse-engineering/engine-os.html))) | rpi-image-gen is the official lean builder and PiFlex has already used it for a DJ appliance [V]. Yocto would mean writing recipes for Mixxx and Qt6 at high cost [R] | rpi-image-gen is young (Mar 2025) with fewer examples |
| 004 Kernel | Stock `linux-image-rpi-2712` + `preempt=full` + performance governor + IRQ/CPU pinning. Build PREEMPT_RT **only if T3 fails** | Custom RT kernel from day one | mixxx-pi-gen ships this baseline [V]. The 2020 Pi 3 build had no underruns without RT [V]. A custom kernel loses apt kernel updates [R] | No Pi 5 cyclictest/xrun data exists [V gap] |
| 005 Audio path | Mixxx → PortAudio/ALSA `hw:` on the controller's own interface, one 4-channel device, no PipeWire/JACK. **44.1 kHz on FLX10** | PipeWire (a Mixxx GSoC 2026 project); JACK | PiFlex uses direct ALSA [V]. FLX10 is fixed at 44.1 kHz [V]. The Mixxx manual gives FLX4 master/HP as outputs 1-2/3-4 [V] | FLX10 channel layout unknown (T2); hot-replug handling |
| 006 Display stack | sway kiosk (cage as fallback), Qt6 Wayland, wvkbd, no fcitx5; **7" Touch Display 2 at 1280x720 landscape as reference panel (D2)**; 10" optional | Qt EGLFS without a compositor; X11; labwc | sway is proven by both appliance projects [V]. EGLFS is undocumented for Mixxx's multi-window dialogs [U]. fcitx5 crash [V]. 7" chosen by owner | Tight layout for 4 decks on the FLX10; the on-screen keyboard covers half the screen; total 5 V budget |
| 007 DJ touch UI | MVP: in-process **legacy XML skin** built from LateNight/LateNightMini for 1280x720 touch (7"). QML touch skin is an R&D track | QML LateNightQML / touchqml-skin now; separate Flutter/Slint/Chromium app over a MIDI bridge | QML UI is "highly unstable" [V]; touchqml skin is unfinished [V]. With no network API, a separate app would have to proxy every control through MIDI [V] | Legacy skins are mouse-first; touch hit targets and multitouch in Mixxx widgets are unmeasured (T15) |
| 008 System shell | Separate small Qt/QML app (or a waybar-style strip) for eject, shutdown, Wi-Fi, updates and controller status. Talks to the OS via D-Bus (udisks2, logind, NetworkManager/iwd) and **never** to Mixxx internals | Put the functions inside Mixxx (fork); a desktop | Keeps the Mixxx patch queue small [R]. waybar button precedent [V] | Handing focus between the shell and full-screen Mixxx under sway |
| 009 FLX4 controller | Upstream mapping as-is for MVP. Extensions (browse workflow, Smart CFX approximation) go in an overlay mapping, submitted upstream | Adopt ghztomash FLX-Mixxx wholesale | Upstream is maintained and GPL [V]. FLX-Mixxx has useful ideas, but its license was not checked [U] | Firmware newer than 1.02 is untested |
| 010 FLX10 unlock | `flx10-init` service triggered by udev on 2B73:0041, adapted from the Veezuhz unlock script (private use, D4). It holds Mixxx back until the device is ready, then rebinds. An in-kernel boot quirk is an optional long-term fix | Run the script by hand after every replug | Unlock is needed on every replug and is root-only [V]. Veezuhz code is unlicensed [V per mixar], which is acceptable while the project stays private (D4). A kernel quirk is a hypothesis [U] | Future firmware may change the handshake |
| 011 FLX10 jog screens | **Accepted (D1): MIDI-only jog readouts (Option A), keeping FLX10 audio. Waveforms go on the 7" touchscreen.** Waveform jog screens are **shelved**; T13 is an optional spike to run only when there is spare time | Libusb daemon with an external audio interface | Daemon ownership removes the FLX10 sound card [V]. Live waveform upload not yet hardware-tested [V]. Firmware exposes only 2 of 5 modes [V]. Owner rates it nice-to-have | Low |
| 012 Library | Mixxx's built-in rekordbox feature for legacy `export.pdb` USBs. Mixxx DB and settings on `/data`. Background pre-analysis when decks are idle. OneLibrary via a later bridge or upstream contribution | Build our own library; import rekordbox waveforms now | Mixxx already reads playlists, beatgrids and cues [V] but not rekordbox waveforms [V]. OneLibrary is not supported (community source, [gist](https://gist.github.com/0xdevalias/b803476793b56f7c45e6361799168eb0)) [U] | Analysis cost on Pi 5 is unmeasured (T6) |
| 013 Storage & hardening | Custom read-only root (overlayroot or dm-verity later) + journaled ext4/f2fs `/data`. **Do not use raspi-config's overlay toggle** | raspi-config overlay; writable root | raspi-config overlay also makes extra partitions read-only on Trixie ([#288](https://github.com/rpi-distro/raspi-config/issues/288)) [V]. Engine OS 5.x uses a read-only root with overlays [V] | SD wear; data partition corruption on power cut (T9) |
| 014 Updates | Phase 3: app bundles with rollback; signing optional while private (D4) (extend the PiFlex pattern). Phase 6: A/B OS (RAUC/SWUpdate) | Apt upgrades in the field; no updates | PiFlex's checksum-only design lacks authenticity [V] | Key management; bricking on a bad update |
| 015 Power | Official 27 W (5 V/5 A) PSU for the Pi. The FLX10 runs on its own 12 V/3 A adapter, so it adds no USB load; power only matters again for the bus-powered FLX4 | Powered hub | 600 mA vs 1.6 A USB budget [V]; FLX10 self-powered [V] | 7" panel + USB SSD on the Pi supply (T7) |

## Reuse most of the stack and build the glue

Most of the code already exists. The work that is genuinely new is the controller-specific services, the appliance shell, the image, and test infrastructure. License entries come from each repo's own LICENSE/COPYING file (checked 2026-09-23 by shallow clone); "not verified" or "not checked" means the research did not confirm it. A repo with no license file should be treated as all rights reserved.

| Component | Repo / source | Decision | License | Notes |
|---|---|---|---|---|
| DJ engine | [mixxxdj/mixxx](https://github.com/mixxxdj/mixxx) | **Extend** (pinned tag + patch queue) | GPL-2.0+ | Upstream each patch; cross-compile arm64 in CI because on-device builds "can take a long time" ([StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx)) |
| Image builder | [raspberrypi/rpi-image-gen](https://github.com/raspberrypi/rpi-image-gen) | **Reuse as-is** (our config layers on top) | (not verified) | Our `os/` layers are new code |
| Mixxx-on-Pi recipes | [fayaaz/mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen) | **Reuse as reference**; image used as-is for Phase 2 bench | not verified | Port its kiosk, governor and preempt settings into rpi-image-gen layers |
| Appliance patterns | [xsploit/PiFlex](https://github.com/xsploit/PiFlex) `os/`, `docs/` | **Reference; selective reuse** | GPL-2.0+ | Acceptance gates, storage design, rollback updater |
| RT kernel scripts | [remusmp/rpi-rt-kernel](https://github.com/remusmp/rpi-rt-kernel), [by/RT-Kernel](https://github.com/by/RT-Kernel) | **Reuse only if T3 fails** | not verified | Contingency |
| Kiosk compositor | sway, wvkbd (Debian packages) | **Reuse as-is** | MIT / GPL | Config is new |
| FLX4 mapping | Mixxx `res/controllers/Pioneer-DDJ-FLX4*` | **Reuse as-is → extend** | GPL-2.0+ | Keepalive already included |
| FLX4 mapping ideas | [ghztomash/FLX-Mixxx](https://github.com/ghztomash/FLX-Mixxx) | **Reference** | not checked | Adopt only after the license is confirmed |
| FLX10 mapping | [Veezuhz](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping), [Loui1979](https://github.com/Loui1979/MIXXX-FLX10) | **Fork / extend** for private use (D4). Fill in the gaps (4-deck switching, stems, mixer) against the FLX4/DDJ-400 structure. Also write down the protocol in `docs/specs/protocols/` as we learn it | Veezuhz: none declared; Loui1979: not checked | The MIDI layout follows the DDJ-1000 lineage ([FLX10 scripts](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/Pioneer-DDJ-FLX10-scripts.js)). Re-check licensing if the project goes public |
| FLX10 unlock | Veezuhz `flx10_unlock_v2.py` | **Extend** into a udev-triggered systemd service | as above | Root, udev-triggered |
| FLX10 jog-screen daemon | Loui1979 HID design | **Shelved** (D1) | — | Optional spike only |
| rekordbox USB import | Mixxx `src/library/rekordbox` | **Reuse as-is** | GPL-2.0+ | Kaitai-generated parser ([lib/rekordbox-metadata](https://github.com/mixxxdj/mixxx/tree/main/lib/rekordbox-metadata)) |
| rekordbox waveforms / cover art in library | ghztomash/mixxx fork; PiFlex | **Extend Mixxx** (clean re-implementation, upstream PR) | fork licenses GPL-derived | Phase 5+ |
| OneLibrary bridge | [pyrekordbox](https://github.com/dylanljones/pyrekordbox) (MIT) prototype → C++ in Mixxx | **Build new** on reused library | MIT / GPL | Tracks Mixxx issue #15556 (per [gist](https://gist.github.com/0xdevalias/b803476793b56f7c45e6361799168eb0)) |
| USB write-back (CDJ export) | [fragmede/rekordbox-pdb](https://github.com/fragmede/rekordbox-pdb) | **Defer** | MIT | No mature ANLZ writer verified |
| Analysis | Mixxx analysers (Queen Mary, libKeyFinder, Rubber Band) | **Reuse as-is**; build the scheduling policy | GPL | Avoid Essentia (AGPL-3.0) ([essentia](https://github.com/MTG/essentia)) |
| Offline stems | [adefossez/demucs](https://github.com/adefossez/demucs), [StemSplit/demucs-onnx](https://github.com/StemSplit/demucs-onnx) | **Defer / reuse** as an offline tool | MIT | About 21 s per minute of audio on a desktop CPU ([Mixxx GSoC](https://mixxx.org/news/2025-10-27-gsoc2025-demucs-to-onnx-dhunstack/)); on Pi, overnight at best [U] |
| Touch DJ skin | LateNight / [LateNightMini](https://github.com/ghztomash/LateNightMini) | **Fork** (XML skin) | LateNight GPL-2.0+; LateNightMini not checked | The 1280x720 (7") layout is new work |
| QML touch skin | [schmic/mixxx-touchqml-skin](https://github.com/schmic/mixxx-touchqml-skin), LateNightQML | **Watch → fork later** | GPL-2.0+ | GSoC 2026 rebuilt LateNight in QML ([mixxx.org/news](https://mixxx.org/news/)) |
| System shell | — | **Build new** (Qt6/QML) | ours | D-Bus only |
| Updater | PiFlex `apply-update.sh` pattern; RAUC later | **Build new** (signed) | ours | |
| Bench harness | — | **Build new** | ours | Scripts + result templates |

## Twelve risks, and the bench tests that settle them

Most of the major risks are unknowns only real hardware can answer, so every entry in the register below maps to a test. Likelihood and impact are **[R]** judgements.

| ID | Risk | L | I | Mitigation | Test |
|---|---|---|---|---|---|
| R1 | Xruns under waveform + analysis + keylock load on Pi 5 | M | H | ADR-004/005 tuning; analysis throttling; reduce waveform fps (Pi 4 builds used 45 fps ([mixxx-pi-config](https://github.com/EmperorJack/mixxx-pi-config))); PREEMPT_RT contingency | T3, T4, T6, T14 |
| R2 | FLX10 jog-screen waveforms cannot coexist with FLX10 audio | H | L (feature shelved, D1) | ADR-011 Option A; waveforms on the 7" screen | T13 (optional) |
| R3 | FLX10 handshake changes with firmware or is incomplete ("2 of 5 display modes") | M | M | Firmware pinning; compat matrix | T2, T12 |
| R4 | Pi undervoltage (7" panel + SSD); FLX4 USB brown-out later | L (FLX10 self-powered) | H | 27 W PSU mandatory | T7 |
| R5 | SD/data corruption on power cut mid-set | M | H | ADR-013; journaled `/data`; optional NVMe | T9 |
| R6 | Licensing contamination from unlicensed FLX10 code or captured frames | L while private | L (H only if published) | Keep reused files tagged with their source; re-check before any public release (D4) | Pre-release audit (if ever) |
| R7 | Mixxx 2.6 slips further, or 2.5 lacks features the FLX10 needs | H | M | ADR-002 dual track | CI |
| R8 | Legacy skins are poor on touch (small hit targets, drag-vs-tap) | M | M | Custom skin sizing; hardware browse knob as primary; QML R&D | T15 |
| R9 | OneLibrary-only USBs are invisible to Mixxx | M | M | Tell users to export legacy Device Library; bridge in Phase 6 | T11 |
| R10 | First-load analysis too slow for "plug in and play" | M | M | Pre-analysis on insert; reuse rekordbox beatgrids (Mixxx already does) | T6 |
| R11 | Ground-loop hum with the self-powered FLX10 sharing USB ground with the Pi **[U]** | L | M | Test; isolator if needed | T16 |
| R12 | Bus factor of the prior-art projects (PiFlex: 1 maintainer; FLX10 repos: individuals) | H | L | Depend only on upstream Mixxx and Raspberry Pi tooling | — |

### Bench test protocols for Phase 2

The pass criteria below are **proposed targets [R]** and will be calibrated after the first runs. PiFlex's gate of "two decks for at least 30 minutes at the selected latency with zero xruns" ([PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)) is adopted as the baseline. Frank runs every test (D3). The reference hardware is a Pi 5 (8 GB preferred; 4 GB recorded as a second data point), the official 27 W PSU, active cooling, a Touch Display 2 7", and each controller on its latest firmware, with the version recorded. Record all raw logs and commit them to `docs/bench/results/`.

| Test | Question | Protocol | Pass criterion |
|---|---|---|---|
| T1 FLX4 enumeration | Does the FLX4 behave as documented on the Pi 5 kernel? | Capture `lsusb -v -d 2b73:0045`, `/proc/asound/cardN/stream0` and `aplay -l`. Start Mixxx on ALSA `hw:`, set master to 1-2 and HP to 3-4, confirm the keepalive holds for 30 min | 4 output channels at a stated rate/bit depth; master and cue audible separately; no fall-back to "no software" |
| T2 FLX10 channel layout & unlock | What does the FLX10 expose before and after unlock? | Take the same dumps as T1 **before** and **after** running the unlock (adapted from the Veezuhz script). List capture channels (mic, phono/line) and any booth output. Replug ×10 | Documented output/input map committed as `docs/specs/flx10-audio.md`; the PCM opens at 44.1 kHz after 10/10 replugs, with no manual steps |
| T3 xrun soak | Is `preempt=full` enough? | 2 decks (FLX4) or 4 decks (FLX10) playing, keylock on, sync on, scrolling waveforms visible, at buffers of 23 / 11.6 / 5.8 ms (1024/512/256 frames at 44.1 kHz). Count underruns (Mixxx log, ALSA `xrun_debug`), 60 min per step | **0 xruns in 60 min at ≤ 11.6 ms**. Stretch: ≤ 5.8 ms. If it fails, repeat with the PREEMPT_RT image |
| T4 CPU & thermal | Headroom and throttling | During T3, log per-core load, `vcgencmd measure_temp` and `get_throttled` every 5 s | Peak core < 70%; no throttling flag; SoC < 80 °C with a case fan |
| T5 Waveform rendering | Can the GPU draw 2–4 scrolling waveforms at 1280x720 on the 7" panel, legibly enough for beat-matching? | Cycle Mixxx waveform types (GL, GLSL/RGB, simple) at 30/45/60 fps with 2 and 4 decks; also `--safe-mode` | ≥ 30 fps with no audio impact (T3 criterion still met); pick a default type |
| T6 Analysis throughput | How long before a new track is playable with a grid and key? | Batch-analyse 50 mixed tracks (MP3 320, FLAC, AAC) with the system idle, then again with 2 decks playing | Median ≤ 30 s per 5-min track at idle; **zero xruns** during background analysis; record tracks/hour |
| T7 Power | Is the Pi stable with the 7" panel and SSD (and later the bus-powered FLX4)? | Log `vcgencmd get_throttled` during T3 with the FLX10; when the FLX4 phase starts, measure its current with a USB meter and run T3 on (a) a 3 A PSU and (b) the 27 W PSU, with the 7" panel and a USB SSD attached; check `vcgencmd get_config usb_max_current_enable` | No undervoltage events or USB resets on the 27 W PSU; document the 3 A result as unsupported |
| T8 Hot-replug | Recovery from a cable pull | While playing, unplug and replug the controller ×20 (and the music USB where safe) | Controller and audio restored automatically within 10 s; Mixxx does not crash |
| T9 Power-cut durability | Does hardening work? | 200 hard power cuts at random points (idle, playing, analysing, writing the library); automated with a relay | 200/200 boots to ready; `/data` fsck clean; Mixxx DB intact |
| T10 Boot-to-ready | Appliance feel | Time from power-on to a controllable deck, 20 runs | ≤ 30 s median (DJPI claims about 60 s ([djpi.app](https://djpi.app/))) |
| T11 rekordbox USB fidelity | Does import match what rekordbox shows? | Export 3 USBs from rekordbox 6 and 7 (FAT32, exFAT; legacy and OneLibrary settings). Compare playlists, BPM, key, grid offset, hot cue positions and colors against rekordbox | 100% of playlists; beatgrid first-beat error ≤ 5 ms; hot cues correct in position; record OneLibrary-only behaviour |
| T12 FLX10 idle behaviour | Auto power-off and keepalive | Idle for 45 min with Power Management on and off | Unit stays on with the documented setting; session resumes without re-unlock |
| T13 FLX10 screens + audio coexistence (**optional, shelved per D1**) | Can HID display mode and snd-usb-audio coexist? | (a) Reproduce Loui1979's documented behaviour with their daemon; (b) test a patched snd-usb-audio that sends the unlock at probe; (c) check whether HID mode survives it | **Go/no-go for waveform jog screens**: pass means audio and HID waveform packets both work for 60 min with 0 xruns |
| T14 Keylock cost | Can Rubber Band keylock run on every deck? | T3 with keylock and pitch ±8% on all decks; compare SoundTouch vs Rubber Band | Pass T3 criterion with keylock on 4 decks (FLX10) or 2 decks (FLX4) |
| T15 Touch usability | Can the skin be used without a mouse? | Scripted task list: find by search, load to deck 2, set a hot cue, eject USB. 5 users × 5 runs | ≥ 95% task success; no mis-taps that affect playback |
| T16 Ground noise | Hum with the self-powered FLX10 | Measure the master output noise floor with the Pi on the same mains strip vs isolated | No audible hum at club gain; otherwise specify an isolator |

## Ship an FLX10 unit first, then add the FLX4

The research alone favoured the FLX4, which has an upstream mapping and needs no unlock. The owner has an FLX10 on hand (D5), so **the FLX10 is the MVP controller**. Two earlier decisions make that much less risky. With jog-screen waveforms shelved (D1), the audio/screen conflict drops out. And because the project is private (D4), the community mapping and unlock script can be forked rather than rewritten. What is left on the FLX10 critical path:

1. **Unlock automation** (T2, T8, T12). It must work on every replug and boot with no manual step. This is the first thing to prove on the bench.
2. **Mixxx 2.6.** It is required by the community mappings and is still beta, so a 4-hour soak gates the MVP.
3. **Four decks on a 7" screen** (T5, T15). The skin probably shows two decks' scrolling waveforms at a time, switched by the FLX10's deck select, plus overview strips for all four.
4. **Mapping completeness.** 4-deck switching, pad modes, FX, and whatever the community mapping hasn't covered.

The FLX10 is self-powered, which removes the Pi USB power risk from the MVP. Almost everything built for it carries over unchanged to the FLX4: the image, kernel tuning, kiosk, touch skin, library layer, shell and updater. The FLX4 then becomes a small add-on: its upstream mapping, a 2-deck skin variant and the power test.

**MVP definition [R]** (derived from the commercial baseline, where XDJ-AZ and Engine OS units offer touch browsing, preview, waveforms, hot cues, loops, sync, key sync and FX ([AlphaTheta](https://alphatheta.com/en/product/all-in-one-dj-system/xdj-az/black/), [Engine DJ](https://enginedj.com/software/enginedj-os))):

- Pi 5 + DDJ-FLX10 + 7" Touch Display 2, plug-and-play with no manual unlock step.
- Boots into the DJ UI within the T10 target.
- USB library browsing by rekordbox playlist and folder, with touch plus the browse knob.
- On-screen keyboard search.
- 4 decks: overview waveforms for all, scrolling waveforms for the two focused decks, and MIDI jog readouts.
- BPM, key and time display.
- Hot cues, loops, beat jump, sync, keylock and Beat FX, as far as the upstream mapping supports them.
- Headphone cue.
- Background analysis.
- Mix recording to USB.
- Safe eject and shutdown.
- Survives the T9 power-cut test.
- App updates with rollback. Signing is optional while the project is private.

Explicitly out of the MVP: streaming services (proprietary APIs), live stem separation, Pro DJ Link, lighting, and on-device playlist editing.

| Phase | Goal | Exit criteria |
|---|---|---|
| **2 — Bench & foundations** | Hardware bring-up of the FLX10 on the stock mixxx-pi-gen image with a Mixxx 2.6 build; T2 first, then T3–T6, T8, T10–T12, T14 on the FLX10; repo, CI arm64 build of the pinned Mixxx 2.6; FLX10 protocol notes compiled from the community repos | Bench results committed; ADRs 002/004/005/010 confirmed or revised; FLX10 audio channel map documented |
| **3 — FLX10 MVP appliance** | rpi-image-gen image, hardened storage, kiosk, `flx10-init` service, FLX10 mapping forked and completed (4 decks, pads, FX, mixer), 7" 4-deck touch skin v1, system shell, library/mount/analysis services, updater | MVP features pass; T3 (4 decks), T8, T9, T10, T12, T15 pass on the release image; a 4-hour real-set soak with 0 xruns |
| **4 — FLX4 add-on** | Upstream FLX4 mapping, 2-deck skin variant, udev card naming, power test (T1, T7) | T1, T3 (2 decks), T7 pass |
| **5 — FLX10 extras** | FLX10 stems pads with pre-separated STEM files; Smart CFX-style features. *Parked (D1):* waveform jog screens via T13, only if spare time allows | Per-feature tests; jog screens only if the 60-min coexistence soak passes |
| **6 — v2 features** | OneLibrary bridge, rekordbox waveform overviews in the library, playlist editing, history export, Icecast streaming, QML touch UI evaluation, A/B OS updates, offline Demucs stem tool | Per-feature ADRs |

## Four agents, five workstreams, a contract at every boundary between them

The split below is a **proposal for the user to adjust**. This report does not assume any agent is better at any task. Codex is generally presented as a coding-focused agent. Claude and Gemini are general-purpose models with long context windows. "Hermes" could refer to different model or agent deployments, and its capabilities depend on the setup. The assignments therefore balance workload; they are not based on claimed strengths. One constraint overrides everything: **agents cannot touch the hardware**. Frank is the bench operator (D3). He runs every test in the T-series from agent-written scripts and commits the raw output, and the agents interpret it. Scripts should therefore be one-command, non-interactive, and write a self-describing result file. The clean-room split in the table below is relaxed while the project is private (D4). WS-CTL may read and adapt the community FLX10 code directly, and WS-ARCH keeps a protocol notes file as documentation rather than as a legal firewall.

| Workstream | Scope (layers) | Proposed lead | Reviewer |
|---|---|---|---|
| WS-ARCH Architecture, integration & protocol spec | ADRs, contracts, compat matrix, release integration; **"dirty-room" FLX10 protocol analyst** (reads community code and captures, writes the prose spec) | Claude | Gemini |
| WS-OS Platform | L1 image, L2 kernel/audio tuning, L3 kiosk, L8 hardening/updater, bench harness scripts | Gemini | Codex |
| WS-APP Engine & UI | L4 Mixxx build/CI/patch queue, L7 touch skin and system shell | Codex | Claude |
| WS-CTL Controller | L5 FLX10 mapping (forked from community work, D4) and `flx10-init` first (D5); FLX4 in Phase 4; jog-screen daemon shelved (D1) | Hermes | Claude |
| WS-LIB Library & media | L6 mount service, rekordbox fidelity (T11), analysis scheduler, OneLibrary bridge | Claude (shared with WS-ARCH in Phases 2–3; can be moved to whichever agent has capacity) | Hermes |

The interfaces between workstreams are versioned contract files in `docs/specs/contracts/`. A contract changes only through an ADR.

| Contract | Between | Content |
|---|---|---|
| C1 Runtime environment | OS → APP | systemd unit `mixxx.service` (After=`controller-ready.target`); flags `--full-screen --settings-path /data/mixxx --resource-path …`; environment excluding `QT_IM_MODULE`; user/group and RT limits (`rtprio 95`, `memlock unlimited`, following [StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx)) |
| C2 Audio device naming | OS ↔ CTL ↔ APP | udev assigns stable ALSA card IDs (`FLX4`, `FLX10`) so Mixxx sound config can refer to them by name; per-controller channel map (from T1/T2) |
| C3 Controller readiness | CTL → OS/APP | `flx10-init` runs from udev on VID:PID and reaches `controller-ready.target` only after unlock and rebind; exit codes and log format; Mixxx restarts on replug if needed |
| C4 Mapping packaging | CTL → APP | Mapping files installed to the user controllers directory under `/data/mixxx/controllers`; naming and version header; firmware compatibility field |
| C5 Daemon IPC | CTL ↔ APP | Virtual ALSA MIDI port name; private SysEx `F0 7D <ver> <msg> …` message catalogue (deck load, position, BPM, waveform chunk), modelled on the documented Loui1979 pattern but specified independently |
| C6 Media mount | OS/LIB → APP | udisks2 mounts under `/media/<label>` (a path Mixxx's rekordbox scanner searches ([rekordboxfeature.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/library/rekordbox/rekordboxfeature.cpp))); mount options; eject never force- or lazy-unmounts (as in PiFlex's [storage design](https://github.com/xsploit/PiFlex/blob/main/docs/storage-reliability.md)) |
| C7 Shell ↔ system | APP(shell) → OS | D-Bus only: udisks2 eject, logind power, network manager; the shell does not import Mixxx code |
| C8 Update bundle | OS ↔ APP/CTL | Manifest (component, version, sha256, signature), allowlisted install paths, rollback slot |
| C9 Bench result format | all | `docs/bench/results/YYYY-MM-DD-Tnn-<hw>.md` + raw logs; hardware/firmware/image hash header |

**Proposed repository layout [R]** (a monorepo keeps the contracts and the code that implements them in the same history):

```
<project>/                    # neutral name, see licensing section
├── LICENSE                   # GPL-2.0-or-later
├── LICENSES/                 # third-party notices, source offer
├── docs/
│   ├── adr/NNNN-title.md     # one decision per file, status: proposed/accepted/superseded
│   ├── specs/contracts/      # C1–C9
│   ├── specs/protocols/      # FLX10 protocol notes (unlock, SysEx, jog MIDI)
│   ├── compat-matrix.md      # controller × firmware × Mixxx × image
│   ├── bench/protocols/      # T1–T16
│   ├── bench/results/
│   └── handoff/              # per-PR or per-sprint handoff notes
├── os/                       # rpi-image-gen config + layers, kernel config, udev, systemd
├── app/
│   ├── mixxx/                # git submodule pinned to upstream tag
│   ├── patches/              # quilt-style patch queue, each with upstream PR link
│   ├── skins/                # touch skin(s)
│   └── shell/                # system shell app
├── controllers/
│   ├── flx4/  flx10/         # mappings
│   ├── flx10-init/           # unlock service
│   └── jogd/                 # jog-screen daemon (R&D)
├── library/                  # mount/analysis services, OneLibrary bridge
├── tools/bench/              # test scripts run by the human operator
└── ci/                       # arm64 cross-build, image build, lint
```

**Collaboration conventions [R].**

- **Branching.** Trunk-based. Each workstream uses short-lived branches named `ws-<stream>/<topic>`, one agent per branch.
- **Merging.** Merges to `main` need a review from the named reviewer agent plus human approval, enforced with CODEOWNERS per directory.
- **ADRs.** Any change to a contract, a pinned version or a layer boundary needs a new ADR, even when a single agent proposes it. ADRs record which statements are verified facts and which are recommendations, using the same tags as this report.
- **Handoffs.** Every PR includes a handoff note in `docs/handoff/` covering: what changed, which contract versions it assumes, how it was tested, open questions, and the next owner.
- **Provenance (replaces the clean-room rule while private, D4).**
  - Any file adapted from a third-party repo carries a header naming the source repo and commit.
  - A `THIRD_PARTY.md` lists every reused source and its license (or "none declared").
  - This makes a later clean-room rewrite straightforward if the project ever goes public.
- **Commits and upstream work.** Use DCO sign-off on commits. Every Mixxx patch carries a link to its upstream PR, and the patch queue is reviewed monthly against upstream to drop merged items.

## GPL obligations are manageable; unlicensed FLX10 code and brand names are not

**Status per owner decision D4: the project is private research and nothing is distributed, so this section is on hold.** The GPL's source obligations are triggered by distribution, not private use. Studying and adapting publicly posted code on your own hardware is low-risk, and naming doesn't matter for a private project. The analysis below stays as a checklist for the day the project goes public or is shared outside Frank's lab. That includes handing an image or unit to anyone else. *Not legal advice.*

**Mixxx is GPL-2.0-or-later** ([mixxx.org/download](https://mixxx.org/download/)). Any image that ships a modified Mixxx, mappings or skins must come with complete corresponding source, including build scripts. The simplest approach is to license the whole project GPL-2.0-or-later and publish the image build recipe **[R]**. Qt 6 modules are LGPLv3, which brings obligations such as letting users replace the library on a locked-down device; that was not researched here and needs a check before any hardened, signed image ships **[U]**. Avoid Essentia, which is AGPL-3.0 ([essentia](https://github.com/MTG/essentia)). The MIT, MPL-2.0 and EPL-2.0 rekordbox libraries can be combined with care, but pure-Python or Java components should run as separate processes and not be linked into Mixxx **[R]**.

The FLX10 work is the licensing hot spot. The mixar maintainers describe the existing experimental implementation as having **"no declared license and is reference material only; do not copy its code without compatible licensing"** ([mixar #291](https://github.com/geovannimp/mixar/issues/291)). StandaloneMixxx, mixxx-pi-config and pi-dj also have no license file. The blueprint handles this in three ways:

- The clean-room split between WS-ARCH and WS-CTL.
- Asking the Veezuhz and Loui1979 authors for a GPL-compatible license. If they grant one, the project can simply fork their code.
- Not shipping the "324 verbatim rekordbox connect frames" that the Loui1979 daemon replays ([HID README](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md)), because those bytes come from rekordbox and may raise separate IP questions.

Observing USB traffic for interoperability is the lowest-risk reverse-engineering method. The US exemption in §1201(f) is "drafted very narrowly", and EULA clauses have overridden fair use in *Blizzard v. BnetD* ([EFF](https://www.eff.org/issues/coders/reverse-engineering-faq)). So contributors should not accept rekordbox or utility EULAs that forbid reverse engineering on the machines used for captures **[R, not legal advice]**.

On naming: "Pioneer DJ", "AlphaTheta", "rekordbox", "DDJ-FLX10" and "DDJ-FLX4" should appear only nominatively ("works with DDJ-FLX4"), and never in the product name or logo. The working title "FLX-10 Mixxx" puts a Pioneer model name next to the Mixxx project name. Mixxx's own trademark policy was not found in this research, and the project now sits under the new Mixxx e.V. nonprofit ([mixxx.org/news](https://mixxx.org/news/)). The team should pick a neutral name before the repository goes public and ask Mixxx e.V. about acceptable use of "Mixxx" **[R]**.

## Conclusion

The main finding is that "replace the laptop and rekordbox" is **mostly an integration and verification problem, not an engine problem**. Mixxx already does the DJ work and even reads rekordbox USB sticks. The value this project adds sits in the layers that previous Pi builds skipped: measured real-time behaviour, power-cut-proof storage, a touch-first shell, and a clean, licensable FLX10 driver path. That changes how the four agents should spend Phase 2. Before anyone writes product code, the team needs numbers the community has never published: xruns at 5.8–11.6 ms buffers, analysis throughput, FLX10 channel layout, and whether jog screens and audio can coexist. The tests are the product's foundation, and the human bench operator is the critical path.

The owner decisions simplify the plan. With jog-screen waveforms shelved and beat-matching moved to the 7" touchscreen, the FLX10's hardest problem is off the critical path. The FLX10 becomes a strong 4-deck unit with MIDI-driven jog readouts, and its remaining work is mapping and unlock automation. Because the project is private, the team can build directly on the community FLX10 code instead of rewriting it clean-room, which removes most of Phase 4's overhead. The two things left to prove on Frank's bench are whether the Pi 5 plays glitch-free under load (T3/T4/T14) and whether a 7" screen can show 2–4 decks of beat-matching waveforms legibly and smoothly (T5/T15). T13 stays available as a side experiment. If a probe-time kernel quirk ever makes jog-screen waveforms coexist with FLX10 audio, it can be added without changing anything else.
