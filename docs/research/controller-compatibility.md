# Controller compatibility research

Research date: 2026-09-23. Author: Codex research workstream. Scope: DDJ-FLX4 and DDJ-FLX10 with Mixxx on Raspberry Pi 5 Linux. No hardware was available or tested; no implementation code was written.

## Decision

The user has selected **FLX10 first, FLX4 next**. FLX4 is the better documented reference, but FLX10 is the actual first acceptance target. A working controller mapping does not establish working USB audio, and working audio does not establish complete display or proprietary feature support. The evidence supports attempting FLX10 integration, but not promising appliance-grade compatibility yet. Begin with the user's 2 GB Pi 5; evaluate the available 1 GB board and optional four-deck/stem workloads separately.

“Confirmed” below means documented by the cited upstream source, not independently reproduced on our Pi. Community repository claims are explicitly weaker evidence. Current web pages can lag their repositories; pin source commits and firmware during Phase 2.

## DDJ-FLX4: documented baseline

Mixxx's versioned controller manual documents Linux-compatible USB audio/MIDI class compliance; the mapping was developed against firmware 1.02. Its audio configuration is master channels 1–2 and headphones 3–4. Library browsing/loading, transport, jog control, looping, hot cues, beat jumps, samplers, mixer controls, LEDs/meters and mapped effects provide a useful two-deck foundation. Master level and master cue include hardware behavior. Microphone input does not return to the computer for recording/broadcasting. Smart CFX, Smart Fader and secondary keyboard/pad-FX/key-shift modes are not implemented in the documented mapping. These are specific scope exclusions, not evidence of general incompatibility. [Mixxx 2.5 FLX4 manual](https://manual.mixxx.org/2.5/en/hardware/controllers/pioneer_ddj_flx4)

Architecture implication: prefer Mixxx internal mixing and one controller audio device carrying independent master/cue stereo pairs. Do not advertise microphone-inclusive recording or Rekordbox feature equivalence. Verify USB power, controller firmware, actual installed mapping version and simultaneous master/cue playback on Pi 5 before accepting the baseline. Class compliance is a strong starting point, not a latency or reliability benchmark.

## DDJ-FLX10: split the compatibility problem

Follow-up: the [DDJ-1000 Pi investigation](ddj1000-transfer-to-flx10.md) adds an important related implementation. Study its separate audio quirk, HID bridge and mapping, but do not reuse DDJ-1000 channel counts or initialization bytes for FLX10 without captures. It also contains conflicting audio documentation that remains unresolved.

| Layer | Evidence and present assessment |
|---|---|
| MIDI control | Manufacturer explicitly documents use with other MIDI-compatible software and provides MIDI messages. This supports developing mappings, not complete automatic support. [Pioneer software information](https://www.pioneerdj.com/en/support/software-information/controller/ddj-flx10/) |
| Upstream Mixxx mapping | PR #15789 was open in the retrieved page, targeted branch 2.6 and milestone 2.6.1. Do not equate an open PR or milestone with released support. [Upstream PR](https://github.com/mixxxdj/mixxx/pull/15789) |
| Community MIDI mapping | marco-zis describes an adaptation from DDJ-1000 providing basic functions and needing more testing; repository displays GPL-3.0. Useful candidate, not a certified Pi profile. [Mapping repository](https://github.com/marco-zis/Mixxx-mapping-for-DDJ-FLX10) |
| Additional mapping work | Loui1979 separates MIDI controls from HID screens; README targets Mixxx 2.6+ and mentions 2.7 nightly usage. Repository displays Unlicense, but imported material has separate provenance that must be checked before redistribution. [Repository](https://github.com/Loui1979/MIXXX-FLX10) |
| USB audio | Vendor provides Windows audio driver and a Mac Setting Utility. No Linux support guarantee was found in the reviewed manufacturer pages. This does **not** prove Linux audio impossible, nor prove all channels usable. [Driver/utility downloads](https://www.pioneerdj.com/en-us/support/software/ddj-flx10/) |
| Initialization | Veezuhz reports Linux jog screens stuck at “no audio driver” until a reverse-engineered vendor unlock, repeated on reconnect. Its non-HID mapping is described as the most stable version. This is experimental integration evidence; the display message alone cannot diagnose ALSA audio. [Author README](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping) |
| Jog displays | An experimental HID extension exposes waveforms/BPM/time via Mixxx plus a Python companion. Author reports static-waveform versus time-drift tradeoffs, fixed timing offset, waveform reset, developer-log dependence and unlock after plug-in. Full Rekordbox-equivalent displays remain unproven. [Screen implementation notes](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/README-SCREEN.md) |
| LEDs, meters, scratching | Loui1979's August 2026 status document claims four decks, scratch/jog behavior, pad colors, rings, meters and browsing, but simultaneously lists missing stems and partial effects. Treat “production ready” labels as author claims requiring bench evidence. [Implementation status](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/IMPLEMENTATION_STATUS.md) |

### Audio and mixer architecture must be measured

The manufacturer's hardware diagram identifies PC-A/PC-B/line/phono choices, master/booth/headphone controls and external input paths. It establishes that these physical functions exist; it does not establish Linux USB channel numbering or prove that four independent Mixxx deck outputs can enter the hardware mixer over USB. [Official hardware diagram](https://www.pioneerdj.com/-/media/pioneerdj/software-info/controller/ddj-flx10/ddj-flx10_hardwarediagram_rekordbox_e1.pdf/)

For Phase 2, assess internal mixing to master/cue first. Evaluate external mixing separately only after discovering and testing the actual USB stream/channel topology. Avoid double-applying gain/EQ/faders in software and hardware. Also distinguish external analog mixing from host-deck USB routing: proving the former does not prove the latter. Record master, booth, headphone, microphone and recording paths independently. A class-compliant external interface could be a fallback, but changes cabling and product behavior and must not silently substitute for promised controller outputs.

### Stems and proprietary features

Pioneer advertises three groups—vocals, drums and instruments—with part isolation/effect selection, multiple jog display modes, Mix Point Link and Rekordbox lighting. Those are application-specific behaviors, not capabilities inherited by receiving their buttons' MIDI messages. [Manufacturer feature description](https://www.pioneerdj.com/en/product/dj-controllers/ddj-flx10/)

Define a separate feature contract for Mixxx stems: supported file/preparation format, stem-group ordering, grouping bass with instruments where needed, controls, LEDs and CPU/storage cost. Live separation on Pi 5 must not be promised without measurement. The community status document's proposed stem controls have not been validated here. Beat FX labels likewise do not establish algorithm equivalence: Veezuhz's README maps selector positions to configured Mixxx effect-chain presets, including approximations. [Community effects setup](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping)

### Firmware and provenance caveats

The older retrieved driver page showed firmware 1.13; a newer official July 2025 announcement explicitly requires 1.14 for djay Pro compatibility. Therefore do not label 1.13 “latest.” Record the exact connected firmware, consult the current product support portal and test that version. A current definitive firmware inventory was not established. [Official 1.14 announcement](https://www.pioneerdj.com/en/news/2025/ddj-flx10-now-compatible-with-djay-pro/)

A generic Mixxx hardware guide explains class-compliant devices and the need for independent cue/master outputs, but model-specific descriptors and vendor initialization can matter. Claims that Windows ASIO drivers alone establish non-class-compliance are insufficient. [Mixxx hardware compatibility guide](https://github.com/mixxxdj/mixxx/wiki/Hardware-Compatibility)

Before importing any FLX10 work, inventory actual file headers/licenses and origins, especially vendored snapshots. Repository-level license labels alone do not resolve every file. Prefer upstreamable changes; keep experimental HID helpers optional and isolated from the playback-critical process. The research recipes use elevated processes and log/database coupling; appliance integration should instead assess least-privilege device access and a stable data interface. This is a proposed engineering requirement, not an existing implementation.

## Hardware validation gates for Phase 2

The following are proposed acceptance criteria, not completed tests.

| Gate | Required evidence | Pass condition / consequence |
|---|---|---|
| C1: Identity and enumeration | Pi model/RAM, OS image, kernel, firmware, USB topology, device descriptors, ALSA PCM capabilities and MIDI/HID endpoints, cold-boot logs | Reproducible detection; retain descriptors and logs in the evidence pack. |
| C2: Independent audio paths | Channel-by-channel low-level test followed by Mixxx; headphones/master isolation; gain, booth and recording behavior | Correct stereo channel map and silent cue isolation. FLX10 stays experimental until passed. |
| C3: Input and feedback map | Every button/encoder/fader, shift layer, jog touch/release, scratch versus bend, deck switching, LED/meter feedback | No stuck notes, wrong-deck actions or misleading play/cue states; explicit list of unsupported controls. |
| C4: Initialization and recovery | Repeated controller/Pi power orders, USB A/B where relevant, reconnect and app restart with/without HID extension | Deterministic ready state without manual terminal use; failure leaves audible playback safe or clearly stopped. |
| C5: Real-time audio | Two-deck baseline then four-deck stress; waveforms, effects, library browse and thermal load; observed underruns and measured control/audio latency | Agreed latency target and sustained session duration met without audible glitches. Set numeric thresholds before tests. |
| C6: Displays | Track changes, long tracks, seek/scratch, tempo change, deck switching, reconnect, helper crash | Correct stable display or explicit fallback to touchscreen; screen helper failure cannot stop audio. |
| C7: Persistence | Cold boot after settings, library, output and mapping selection; unplugged controller boot | Consistent safe route, no unwanted playback, preserved user settings. |
| C8: Feature contracts | Stems, microphones, analog inputs, recording, effects and DMX separately | Only independently passed features enter supported product claims. |

Record each result with operator, date, hardware serial alias, firmware, image hash, mapping commit, sample-rate/buffer settings and attached logs. Build separate FLX4 and FLX10 profiles rather than one optimistic “Pioneer compatible” label.

## Research limitations and follow-up

No Pi 5 or either controller was exercised. The Mixxx Discourse thread and official interactive FLX10 manual could not be fetched; no claims here depend on inaccessible contents. Search returned conflicting casual statements about FLX10 Linux audio; these were deliberately not promoted to confirmed facts. Next evidence needed is descriptor/audio testing, current mapping source review at pinned commits, current manual routing details and reproducible long-session results.
