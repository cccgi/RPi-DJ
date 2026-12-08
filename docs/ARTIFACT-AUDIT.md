# Collaborative artifact audit

Date: 2026-09-23. Scope: every Markdown document and both reference images present in this workspace before this audit. This is a design review, not a hardware qualification. Attribution in existing files is preserved; author labels do not establish who actually ran a test. No implementation files, captured USB descriptors, measured audio recordings, pinned appliance binaries, or completed bench results were found. The folder is not currently a Git checkout.

The current user request governs: upstream stable Mixxx 2.5, FLX10 first, Pi 5 2 GB primary / 1 GB secondary, official 7-inch touchscreen, non-root lightweight graphical session. Preserve the additional non-touch 1080p portrait HDMI browser requirement for the later UI phase. Earlier documents use “Phase 1” for research; the new execution plan uses **execution Phase 1** for environment qualification and **execution Phase 2** for controller audio qualification.

## Disposition of accumulated artifacts

| Artifact | Decision | Useful contribution / correction |
|---|---|---|
| `README.md` | Retain; add execution-plan index | Research navigation and explicit absence of hardware validation. |
| `docs/BLUEPRINT.md` | Adopt foundation | Integrated upstream application, independent controller qualification, single audio owner, physical main/cue verification. New execution plan selects Sway rather than leaving the compositor open. |
| `docs/DECISIONS.md` | Retain history | Proposed ADRs remain background. The current explicit stable-2.5 requirement resolves the application baseline for these execution phases. BiteDJ is deferred. |
| `docs/VALIDATION.md` | Adapt | Evidence fields, workload separation and physical measurements are valuable. Four-hour production qualification remains later; execution Phase 2 uses a defined 30-minute preliminary gate. Neither proves concert readiness. |
| `docs/COLLABORATION.md` | Adapt | Evidence provenance and bounded ownership transfer well. Names are suggested roles, not instructions to impersonate other collaborators. New orchestrator contract replaces loose handoffs for implementation. |
| `docs/research/controller-compatibility.md` | Adopt | Separates mapping, audio, firmware and displays. No assumed FLX10 channel layout. |
| `docs/research/platform-and-appliance.md` | Adopt selectively | Mixxx-pi-gen recipes, power/thermal checks and local graphics. Image pins and actual installed packages still need collection. |
| `docs/research/engines-and-library.md` | Adopt | Upstream engine and native legacy export import; separate desktop databases, Device Library Plus and stems. No sidecar writes to a live Mixxx database. |
| `docs/research/ddj1000-transfer-to-flx10.md` | Adopt method, not constants | USB capture comparison, separation of kernel/audio/MIDI/HID layers. DDJ1000 IDs, endpoints, channel counts and images cannot establish FLX10 behavior. |
| `docs/research/bitedj-viability.md` | Defer fork; retain findings | Useful touch/media design reference. USB metadata deletion/recreation, playing-deck replacement, scheduling and dual-screen assumptions require independent review. No baseline substitution. |
| `docs/research/dual-display-workflow.md` | Adopt later UI requirement | One engine/library session, independent output rotation, controller-driven portrait browsing, primary-screen fallback. Separate native library window is not established stable-2.5 functionality. |
| `docs/phase1/RPi5 standalone DJ blueprint.md` | Adapt extensively | Useful layered architecture, T-series experiments, PiFlex discovery and human bench role. Its Mixxx 2.6 requirement conflicts with the current request. Statements that unlock is universally required and that a driver is unnecessary exceed available evidence. Claimed historical “owner decisions” are contextual records, not new user instructions. Exact Touch Display generation and private-use assertions do not authorize unverified implementation or source reuse. |
| `docs/phase1/research-notes/rpi5_platform_stack.md` | Adapt | PiFlex and its storage/update/test practices are useful additions (lines 27–34). Its 4 GB / 10-inch / FLX6 / BiteDJ scope differs. IRQ assumptions and fixed audio channel count (lines 66, 89–90) are not defaults. |
| `docs/phase1/research-notes/prior_art_and_requirements.md` | Adapt | Useful admission that rigorous Pi5 benchmarks are missing (lines 8, 55, 145). Four-deck MVP / 10-inch preferences do not supersede current scope. Legal commentary is not an engineering approval. |
| `docs/phase1/research-notes/pioneer_controllers_hardware.md` | Adapt with corrections | Specific source leads are valuable. Lines 25 and 143 acknowledge missing channel evidence; line 47 reports loss of soundcard access under whole-device relay. Absence of a quirk-table entry does not prove a working driver. The claim that FLX4 lacks a mic input is incorrect; mic hardware and host capture are different questions. |
| `docs/phase1/research-notes/oss_alternatives_library_ui.md` | Adapt / defer extensions | Candidate inventory and importer source pointers useful. Main-branch features cannot be attributed to pinned 2.5.6; recommendation to use 2.6/2.7 is superseded. |
| `docs/phase1/research-notes/mixxx_core_and_mappings.md` | Adopt version distinctions | Useful stable/beta/QML/API boundaries. Main-branch CLI and later importer flags require checking against the actual binary. |
| `controllers/README.md` | Correct by superseding instruction | FLX4 reference route is useful. “100% plug-and-play” and stem modifications are unqualified. Required FLX10 relay contradicts its main/cue role. |
| `controllers/flx10/README.md` | Defer proposed relay | Whole-device ownership prevents the required controller soundcard path in the cited implementation. Proposed SysEx fields lack a complete wire contract and validation. No implementation should be generated from it. |
| `os/README.md` | Adapt intent; reject literal settings | Non-root kiosk useful. Bookworm, multiple compositor choices, unsupported `--fullScreen --no-gui-controls`, rtprio 99, unlimited memlock and fixed 48 kHz / 64-frame settings are not an accepted configuration. Overlayfs cannot guarantee safe instantaneous power cuts. |
| `storage/README.md` | Adopt lifecycle intent; defer importer promises | Stable volume identities and safe eject useful. Automatic ANLZ-to-waveform-cache conversion, Device Library Plus sidecar and hardware-setting import lack verified implementation contracts. |
| `ui/README.md` | Adapt for later UI phase | Physical controls and primary-screen fallback useful. Pixel targets need physical-size validation; 60 FPS is a measurement target, not an audio baseline requirement. Virtual controls may still be needed for unimplemented controller functions during bench work. |
| `ui/Browser.png`, `ui/Main.png` | Retain as visual references | Playlist density, selected/played state and deck identity inform later interaction design. Screenshots contain no project instructions and do not prove Mixxx feature support. |

## Newly useful prior art

**PiFlex** is the strongest additional architecture lead found in the other research: bounded media lifecycle, a recoverable update design, and explicit hardware gates. Its README identifies a different hardware/application stack, so adopt the separation of responsibilities rather than its image or claimed performance. [PiFlex project](https://github.com/xsploit/PiFlex), [OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md).

**FLX10 initialization research** supplies a concrete diagnostic candidate. The inspected experimental helper unbinds audio interfaces and sends vendor requests, but continues after some errors. It must not be copied into a boot path as-is. A missing PCM device must first become a blocked diagnostic result; a principal-authored, separately tested initialization extension is required if captures establish its necessity. [Experimental helper](https://raw.githubusercontent.com/Veezuhz/Mixxx_FLX10_Controller_Mapping/main/flx10_unlock_v2.py).

**Jog relay incompatibility** is confirmed in the source README, despite its contradictory opening claim: the implementation does not provide the FLX10 soundcard while owning the USB device. It is excluded from these phases. [Relay README](https://raw.githubusercontent.com/Loui1979/MIXXX-FLX10/main/HID/README.md).

**Mixxx configuration semantics** need special care: sound configuration stores a buffer-size index, not milliseconds or raw frames. Device matching also uses more than a persistent card number. Capture and validate a profile made by the pinned application instead of inventing XML fields. [Upstream configuration implementation](https://github.com/mixxxdj/mixxx/blob/2.5/src/soundio/soundmanagerconfig.cpp). This mutable branch is an inspection lead; execution must pin its exact source revision.

## Architecture resolutions

1. Upstream Mixxx 2.5.6 is the intended patch baseline within the user-selected 2.5 line; acquisition must lock exact binaries, source and dependencies. No beta/nightly substitution.
2. Use Sway/Wayland on a minimal ARM64 Trixie base. Direct EGLFS is deferred because it is not established for this application build.
3. Preserve kernel defaults initially. No generic USB reset/unbind, CPU isolation, RT kernel or aggressive resource limits without a separate measured change.
4. Qualify two-deck internal mixing only if the FLX10 exposes independently verified main/cue routes. Otherwise stop for an architecture decision; do not quietly switch to laptop, HDMI, FLX4 or external soundcard.
5. Separate software verification from bench qualification. Unknown physical facts remain typed blocked records, never hardcoded guesses.
6. Preserve all source research unchanged. The [execution blueprint](../plans/EXECUTION-BLUEPRINT.md) governs future tickets where documents conflict.
