# Raspberry Pi platform and appliance research

Research date: 2026-09-23. Scope: Phase 1 evidence and proposed architecture only; no image, software, or hardware was built or tested. Findings distinguish upstream claims from project acceptance criteria.

## Decision recommendation

Use a 64-bit Raspberry Pi OS family platform, upstream stable Mixxx, a minimal local graphical session, and the controller's verified USB audio device. Start the eventual feasibility experiment from a pinned mixxx-pi-gen image because it already integrates the relevant components. Treat a maintained, reproducible project image as a separate deliverable. Evaluate rpi-image-gen for that deliverable after hardware feasibility; retaining a small pi-gen customization is a valid fallback.

Interpret the requested headless OS as an appliance without a general desktop workflow. A touchscreen running Mixxx still needs a local graphics/input stack. Recommend Sway/Wayland plus native Qt Mixxx initially, matching current mixxx-pi-gen practice. Do not introduce a browser UI, network audio, or a separate playback daemon into the critical path before identifying an actual unmet need.

These are architectural recommendations, not claims that DDJ-FLX4 or DDJ-FLX10 work on the selected Pi. Controller mapping, USB audio channels, firmware modes, cue routing, and performance remain independent validation gates.

## Candidate assessment

| Project | Evidence and suitability | Maintenance/license considerations | Proposed use |
| --- | --- | --- | --- |
| [fayaaz/mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen) | Exact relevant repository; fork of RPi-Distro/pi-gen. Current main documents ARM64 Debian 13 Trixie, Mixxx 2.5 stable, Sway autostart, OpenGL waveforms, small-screen skins, performance governor, and stock kernel with preempt=full. Pi 5 is explicitly included in supported installation targets. | BSD-3-Clause build repository; included packages/assets retain their licenses. Main, nightly, and stable images are different artifacts. | Best initial integration reference and feasibility image candidate. |
| [RPi-Distro/pi-gen](https://github.com/RPi-Distro/pi-gen) | Official Raspberry Pi OS image-generation project; ARM64 uses its arm64 branch, while master generates 32-bit images. Stage-based customizations and Docker build documented. | BSD-3-Clause. Close relationship to the image project above reduces initial migration work. | Conservative build-system option. |
| [raspberrypi/rpi-image-gen](https://github.com/raspberrypi/rpi-image-gen) | Separate Raspberry Pi custom-image framework with declarative layers/hooks and ARM64 minimal images. Supports SBOM generation and external customization directories. | BSD-3-Clause; actively evolving interfaces. Native Debian Bookworm/Trixie ARM64 hosts are supported; QEMU/non-ARM64/container environments are not formally supported according to README. | Preferred candidate to evaluate for a project-owned appliance image, not an immediate dependency change. |
| [timewasternl/Pioneered](https://github.com/timewasternl/Pioneered) | Compact controller-oriented Mixxx skin originally designed for a DDJ-400 Pi conversion; overview/browser/sampler tabs and stated minimum 480x420 resolution. | GPL-3.0 repository label. Compatibility with selected Mixxx version and four-deck FLX10 layout unproven. | Strong two-deck UX starting point to evaluate. |
| [dennisdebel/pi_dj](https://github.com/dennisdebel/pi_dj) | Small-screen LateNight derivative and historical Pi/controller configuration examples. | Skin CC-BY-SA 3.0; controller code GPL-2+; i3 configuration BSD; other content CC-BY-SA unless stated otherwise. Older instructions should not override current platform facts. | UX and configuration reference; audit reused files individually. |
| [EmperorJack/mixxx-pi-config](https://github.com/EmperorJack/mixxx-pi-config) | Pi4/8GB and 7-inch display setup, controller master/cue, library sizing, fullscreen, and shutdown/config-reset controls; based on old mixxx-pi-gen v0.5.0 and i3. | README explicitly delegates licensing to individual files. | Requirements reference; not a current Pi5 image or blanket reusable code license. |
| [PiDeck](https://pideck.com/) / [pideck/pideck](https://github.com/pideck/pideck) | Single-purpose turntable/DVS project using xwax; published site describes Debian Jessie armhf. Repository starts xwax and touchscreen controls with ALSA/JACK. | License not established for all setup assets in this review; historic platform material, no verified Pi5/ARM64 validation. | Appliance and removable-media workflow inspiration; unsuitable as primary FLX controller suite. |
| [usr-ein/TriMixxx](https://github.com/usr-ein/TriMixxx) | Author reports working custom CDJ deck on Pi4B/4GB, 1024x600 touch skin, autostart/automount and custom MIDI bridge. Uses a patched Mixxx fork based on 2.5.6. | GPL-3-or-later except prolinks-compat GPL-2-or-later and separately licensed submodules. Pi5/FLX support not established. | Valuable modern touch/appliance reference; do not inherit custom hardware, fork, or ProLink scope by default. |

License entries describe inspected repository metadata/notices, not a completed distribution compliance review. An image builder's license does not license all packages, firmware, fonts, skins, or bundled artwork under the same terms.

## Image freshness and reproducibility

Additional high-priority reference: [pioneered-by-ntamas and its DDJ-1000 Pi trail](ddj1000-transfer-to-flx10.md). Compare its integrated touch appliance approach with Mixxx-pi-gen. Its Pi4 image and current source require separate audits; neither establishes Pi5 compatibility. The supplement records version, memory, UI wiring and driver-documentation caveats.

The observed [mixxx-pi-gen release listing](https://github.com/fayaaz/mixxx-pi-gen/releases) marks v1.2 as latest stable, identifying Mixxx 2.5.3-11 and a qt6-wayland installation fix. The nightly entry identifies Mixxx 2.5.6-306-gd0de795077. Therefore selecting "latest image" is not equivalent to selecting upstream stable Mixxx. v1.1 notes SSH disabled by default; v1.0 included additional desktop applications. Its current README is not a manifest for an older stable image.

For the future experiment, record image tag, image SHA256, generator commit, OS release, kernel package/configuration, Mixxx exact commit/package, Qt/Mesa versions, skin commit, controller mapping commit, and controller firmware. Rebuild against fixed package snapshots where feasible. This is a proposed reproducibility contract, not a claim that current community images already satisfy it.

[rpi-image-gen releases](https://github.com/raspberrypi/rpi-image-gen/releases) document immutable EROFS A/B and OTA work plus breaking configuration changes. Those provide a credible future recovery path; they do not prove a DJ appliance's update safety. Pin a release and validate both rollback and data migration before adopting it. Use an ARM64 Linux builder for the supported path; the shared Windows workspace can remain the documentation/source workspace.

## Touchscreen and graphics

[Mixxx's skin documentation](https://github.com/mixxxdj/mixxx/wiki/Creating-Skins) describes XML layouts/templates, images and QSS styling. That provides a customization boundary without immediately forking its audio engine. Keep a versioned custom skin in the user skin area instead of modifying distro-installed defaults; reference projects demonstrate this approach.

Proposed UI requirements: large library rows; controller encoder navigation; touch search with an on-screen keyboard; unmistakable deck-load targets; master/headphone status; waveform and beat information; visible media/eject state; and a deliberate shutdown action. Physical controls should carry time-sensitive performance interactions. A visually small skin alone does not establish usable touch targets, search entry, dialog handling, or correct rotation.

The user already has a 7-inch screen at [this product link](https://a.co/d/000LwWUd). The research tool could not resolve the link, so its model, resolution, connection and touch/power requirements remain unknown. Do not identify it as an official Raspberry Pi display. As a comparison only, [Touch Display 2 documentation](https://www.raspberrypi.com/documentation/accessories/touch-display-2.html) describes DSI and 720x1280 resolution; those specifications do not apply to the user's panel without identification. Test actual video/touch rotation together and compare two/four-deck layouts at its native resolution. Do not treat a skin's 480x420 minimum as a recommended product resolution.

The user owns both 1 GB and 2 GB Pi 5 boards. Proposed qualification starts with 2 GB and FLX10, then a constrained 1 GB profile and FLX4. Measure peak application/system memory, pressure and swap during track loads and four-deck trials. No evidence here proves that either capacity can meet the full desired workload. Four decks and stems are optional expansion goals; begin without simultaneous separation or background analysis.

## Audio and kernel policy

For the first stable Mixxx experiment, propose direct ALSA access to the controller interface. The [Mixxx 2.5 manual](https://manual.mixxx.org/2.5/en/chapters/preferences/sound_hardware.html) rates ALSA and JACK suitable, identifies ALSA as simplest, and explains that JACK helps when interconnecting audio applications. It also documents buffer underflow counts and increased processing pressure at higher sample rates. Use a rate supported by the actual controller and test master and headphone output simultaneously.

Distinguish three configurations:

1. Direct ALSA: proposed baseline for one appliance audio owner.
2. Mixxx JACK API through JACK or PipeWire's compatibility layer: optional comparison if routing requirements arise. [PipeWire JACK documentation](https://docs.pipewire.org/page_man_pipewire-jack_conf_5.html) provides rate/quantum and quantum-lock controls; default desktop policy must not silently redefine a performance profile.
3. Native Mixxx PipeWire integration: upstream [August 24, 2026 development report](https://mixxx.org/news/2026-08-24-gsoc-2026-pipewire-support/) instructs testing a main-branch build with the developer flag. It describes hotplug/routing capabilities but still lists quantitative latency comparison as future work. Keep this separate from stable-release assumptions.

Kernel preemption is also a separate choice. preempt=full selects dynamic preemption behavior on applicable kernels; it is not evidence of a CONFIG_PREEMPT_RT kernel. [Kernel parameter documentation](https://cdn.kernel.org/doc/html/latest/admin-guide/kernel-parameters.html) and [PREEMPT_RT theory](https://www.kernel.org/doc/html/next/core-api/real-time/theory.html) describe distinct mechanisms. Begin with the maintained platform kernel and measure. Only evaluate an RT kernel after evidence shows scheduling jitter is the limiting factor; avoid an unsupported kernel fork as a starting assumption.

## Power, cooling, storage and operational design

[Raspberry Pi hardware documentation](https://www.raspberrypi.com/documentation/hardware/raspberrypi/power/raspberry-pi-5.html) recommends the 27W supply for Pi5. Peripheral USB current is limited to 600mA without the appropriate 5A supply and rises to 1.6A with it; the fan header shares the peripheral budget. Active cooling reduces throttling. This makes controller/display/storage power budgeting a first-class feasibility item, especially for bus-powered controllers. Separate controller power where supported and use powered peripherals when measurements require it.

Proposed appliance boundaries:

- Immutable or reproducibly replaceable OS/application area; separate writable collection database, waveforms, settings and logs.
- Known-good configuration backup and schema-aware restore; never assume an older Mixxx can read a database already migrated by a newer one.
- Controlled media mount/eject flow with unique media identity; safe behavior for missing files, duplicate labels and removed drives.
- Offline playback as the default. Maintenance networking must not be necessary for library browsing, cueing or mixing.
- Avoid background OS upgrades, heavy library analysis or synchronization during performance. Schedule them in a maintenance state.
- On application failure, show a recovery state and preserve diagnostics. Never silently resume an old deck at full output after a restart.
- Provide orderly shutdown and storage-sync confirmation; investigate hold-up power only if abrupt-disconnect tolerance becomes a product requirement.

These are proposed requirements requiring design and testing, not capabilities established for every candidate image.

## Evidence limits and Phase 2 experiments to approve later

A [2020 Mixxx-hosted guest report](https://mixxx.org/news/2020-08-22-portable-mixxx-setup/) reports under-20ms operation without underruns on a Pi3 with an Akiyama Pulsar. It is useful historical feasibility evidence, but supplies no transferable Pi5/FLX4/FLX10 four-deck benchmark. Pi5 installation claims and ARM64 availability likewise do not demonstrate scratch latency, long-run thermal stability, stem processing, or all-channel audio routing.

Proposed acceptance experiment matrix, not executed in Phase 1:

| Experiment | Required record | Proposed pass condition |
| --- | --- | --- |
| Cold boot and touch-only operation | Exact image, peripherals, display mode; repeated power cycles | Reach actionable UI; browse/load/cue/play/shutdown without keyboard or network |
| Audio channel qualification | USB descriptors, ALSA devices/channels, master/cue routing | Independent intended stereo outputs with no cross-routing |
| Performance envelope | 2-deck then 4-deck; keylock, effects, waveform modes, supported sample rates/buffers | Zero observed xruns during defined multi-hour sessions; report tested duration and workload |
| Latency | Physical control-to-analogue-output measurement, method and distribution | Project-agreed target; buffer-duration arithmetic alone is insufficient |
| Contention and thermals | Library browse, media I/O, recording if in scope, CPU temperature/throttle flags | No audio interruption, no sustained throttling under intended enclosure/ambient conditions |
| Recovery | Removed media/controller, app crash, failed boot, interrupted update | Predictable safe output and recoverable persistent user state |

No precise Pi5 end-to-end latency or safe maximum deck/effect/stem workload has been established by this review. Proposed numeric latency, screen and storage purchasing requirements should remain provisional until the controller research and hardware bench agree.

## Method and confidence

Applied the ECC deep-research workflow using the available web tool because Exa/Firecrawl connectors were unavailable. Searched platform, skin, audio, kernel and hardware subquestions; deep-read official documentation and project repositories/releases. Maintainer claims are treated as primary evidence of intent/implementation, not independent validation. Search-result anecdotes were used for discovery but not as compatibility proof. A GitHub REST metadata request was blocked by the local network sandbox, so no exact last-push dates or commit-level maintenance metrics are asserted. Web pages are mutable; a later implementation phase should freeze audited revisions and image manifests.

Confidence: high in component identities, documented architecture and official power constraints; medium in candidate suitability; low in untested full-system performance and recovery behavior. Documentation only was created.
