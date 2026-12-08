# BiteDJ viability for RPi-DJ

Research date: 2026-09-23. Phase 1 only: source inspection and design assessment, no build or hardware execution.

## Verdict

**Promote BiteDJ to a serious alternative application base and a high-priority source of appliance features. Do not select it as the production base yet.** It is unusually aligned with our touchscreen standalone goal, but it does not resolve FLX10 hardware support. Its current interface also requires work for our desirable four-deck mode, and stems remain a future feature.

Keep upstream Mixxx as the comparison baseline. In a later implementation phase, evaluate BiteDJ on the same 2 GB Pi, audio route and track corpus before choosing full adoption versus selective reuse. The 1 GB board stays a separately measured profile.

## Snapshot and evidence quality

GitHub API returned main revision **`f4cfff72e4574c6b796d66f9004e54b011aa03c4`**, committed 2026-09-17. The source files cited below were inspected at that revision unless indicated otherwise. [Commit](https://github.com/TeamDeckshark/bitedj/commit/f4cfff72e4574c6b796d66f9004e54b011aa03c4)

This is publicly available C++ application source, not just an announcement or skin. CMake records upstream Mixxx 2.5.6 and a separate BiteDJ 1.0 version, defaults to Qt6, requires C++20, and rejects WSL builds. These facts do not prove a successful ARM64 build. [Build definition](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/CMakeLists.txt)

The releases API returned `[]`: no published GitHub releases were available in that response. This does not rule out vendor distribution elsewhere. Product/blog pages returned access errors, so the vendor appliance's exact SoC, RAM, image and performance were not independently established. [Release API](https://api.github.com/repos/TeamDeckshark/bitedj/releases)

## Why it fits

The maintainer describes a Linux-only Mixxx fork for a fixed touchscreen appliance with USB-centered music storage. Reported changes include touch scrolling, in-skin settings, inline notifications, media eject, per-drive metadata, SoundTouch defaults, less paused-deck DSP work and fewer static waveform repaints. Controller changes emphasize FLX4, DDJ-400 and FLX2, while the controller scripting API is retained. QML and upstream skins were removed. This is substantial application specialization, not a theme alone. These are maintainer claims; selected implementation details are verified below. [Project README](https://github.com/TeamDeckshark/bitedj)

**Engineering inference:** this could save substantial touch/media integration effort compared with adapting a desktop interface. Conversely, its broader divergence means we inherit more behavior to audit and a harder path to future upstream changes. Copying only its skin will not reproduce the new C++ widgets and settings objects.

## Fit against our requirements

| Requirement | Evidence | Assessment |
|---|---|---|
| Touch-first daily operation | Dedicated skin, custom widgets/settings, touch-oriented design | Strong candidate; actual 7-inch workflow still needs validation |
| FLX10 first | No FLX10/DDJ1000-named paths in the complete pinned tree; no demonstrated FLX10 support found | Separate mapping/audio/HID work remains |
| FLX4 next | Maintainer documents controller-specific changes | Promising, but changed semantics require regression tests |
| Four decks | Skin manifest configures four; inspected views bind to 1 and 2 | Engine configuration exists; complete four-deck product workflow unproven |
| 2 GB / 1 GB Pi5 | Scheduling and memory-lock implementation exists; no applicable benchmark obtained | Measure independently; no performance guarantee |
| Stems | Open feature request for prepared stems on USB | Not a current selection advantage |
| USB music and portable metadata | Implemented per-filesystem store foundation | Strong fit if we accept writes to source media |
| Internal local collection | USB-centered product assumptions | Needs explicit validation/design before claiming parity with baseline |
| Reliable performance | CI evidence plus unresolved user-facing safety issue | Requires appliance acceptance tests |
| Reproducible OS image | Application source available; full vendor image stack not verified | We still own OS, graphics, permissions and recovery integration |

Tree observation is limited to filenames; it is not a proof that no reusable generic controller behavior exists. [Pinned source tree](https://github.com/TeamDeckshark/bitedj/tree/f4cfff72e4574c6b796d66f9004e54b011aa03c4)

## Four-deck distinction

The manifest requests `[App],num_decks=4` and 16 samplers, with minimum dimensions 480×420. [Skin manifest](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/res/skins/BiteDJ/skin.xml)

However, waveform instances bind to channels 1 and 2, library deck strips likewise instantiate 1 and 2, and the cue drawer describes and implements two deck pages. [Waveforms](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/res/skins/BiteDJ/waveforms.xml), [library](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/res/skins/BiteDJ/library.xml), [cue panel](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/res/skins/BiteDJ/cuepanel.xml)

Our options are a four-deck layout or two visible decks following FLX10 layer selection. Either requires consistent waveform, title, cue, load-target and playing-state handling. Do not treat the manifest as proof of a usable four-deck interface. Also measure whether reducing unused sampler/deck counts changes memory use rather than assuming hidden controls save resources.

## Performance strategy and small-memory risk

The scheduling implementation uses FIFO priorities, optional CPU affinity, background worker demotion, and `mlockall` with on-fault locking. Startup calls the memory lock and promotes the main thread; failures are logged. The header ranks audio at 70, reader scheduling at 62, reader work at 60, controller input at 50 and GUI at 49, with an explicit dependency on appropriate interrupt priorities. [Scheduling implementation](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/util/rtscheduling.cpp), [priority definitions](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/util/rtscheduling.h), [startup](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/main.cpp)

**Assessment:** these are concrete mechanisms worth testing, not measured guarantees. On-fault locking avoids eagerly touching every page but does not reduce the eventual working set. Successful locking can reduce reclaimable memory; failed locking changes runtime behavior. Test locked-memory consumption, available RAM, allocation failures, analysis concurrency, underruns and UI responsiveness on each Pi. Check actual thread policies and IRQ priorities rather than copying numeric priorities blindly. Build on a suitable Linux builder instead of assuming a 1 GB playback device is a practical build host.

## Storage and OS dependencies

`FsStore` places databases under `.bitedj` at a removable filesystem's root and resolves tracks relative to that root. Its recovery path may delete a writable corrupted store and create an empty replacement. [Store implementation](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/library/dao/fsstore.cpp)

**Project impact:** this differs from our initial preference for read-only import originals and appliance-owned persistent metadata. Treat adoption as a data-ownership decision. Test read-only sticks, full drives, unexpected removal and loss of cue/metadata stores. For our suite, retaining a damaged store for recovery should be considered before accepting automatic replacement. Do not test on the sole copy of a prepared collection.

The system settings implementation invokes `umount`, `swaymsg` for rotation, and `poweroff`. Their presence and permissions are appliance dependencies beyond compiling the application. [System settings](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/preferences/systemsettings.cpp)

Audio settings implement main, headphone and booth buses and playback-dependent reconfiguration controls. They cannot supply a missing Linux device driver. [Audio settings](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/preferences/audiodevicesettings.cpp)

## Maturity and release blockers

The inspected commit's Tests workflow completed successfully. Its definition runs Ubuntu 24.04 offscreen unit tests, not Pi/FLX hardware tests. This is meaningful maintenance evidence but no substitute for ARM64 build, touch, audio or recovery qualification. [Passing run](https://github.com/TeamDeckshark/bitedj/actions/runs/35190346798), [workflow](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/.github/workflows/tests.yml)

Issue #27 reports that loading a track into a playing deck cuts its audio without warning and requests warn/prevent modes. It was open when checked. That conflicts with our protected-load requirement and must be resolved for product acceptance. [Track-load issue](https://github.com/TeamDeckshark/bitedj/issues/27)

Issue #1 proposes desktop stem preparation, USB export and selection inside BiteDJ; it remains open. Even precomputed-stem workflow should not be counted as delivered. [Stems issue](https://github.com/TeamDeckshark/bitedj/issues/1)

Other open items include beatgrid editing, effect controls and CJK font support. Confirm which matter to the user's library and performance style. Activity in September is evidence of current development, not proof of long-term maintenance capacity. [Issue tracker](https://github.com/TeamDeckshark/bitedj/issues)

## Licensing and maintenance boundary

Although the README uses GPLv2 shorthand, the actual LICENSE grants version 2 **or later** and includes dependency notices. Preserve file-specific terms and attribution; audit theme art/fonts/branding separately before redistribution. [License](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/LICENSE)

Adopting the fork means tracking both Mixxx upstream fixes and BiteDJ changes. A 2.5.6 base does not automatically acquire the newer engine work we may need for stems. Estimate merge cost with an actual source diff before choosing a permanent branch. The application, OS recipe and FLX10-specific integration should retain separate version/provenance records.

## Proposed next decision

**New user requirement:** a second portrait HDMI library screen makes native multi-window support an additional selection gate. The inspected BiteDJ rotation action targets all Sway outputs, and the upstream auxiliary-window proposal uses QML, which BiteDJ removed. See [dual-display assessment](dual-display-workflow.md); do not assume this feature follows automatically from its touchscreen support.

| Path | Benefit | Cost | Recommendation |
|---|---|---|---|
| Upstream Mixxx + selected appliance changes | Easier upstream tracking and broader feature path | More initial touch/media work | Keep comparison baseline |
| BiteDJ as application base | Closely matched daily appliance behavior | Fork maintenance, OS integration, FLX10 and four-deck work | Qualify as serious contender |
| Port isolated BiteDJ components | Adopt only needed behavior | Dependencies may make extraction expensive | Inspect before estimating savings |
| Combine BiteDJ and ntamas wholesale | Superficially broad feature coverage | Conflicting UI, controls, storage and patches | Do not attempt without component-level design |

In a future authorized phase: reproduce an ARM64 build; prove two-deck FLX10 audio/control on the 2 GB Pi; exercise touch settings/eject and protected loads; measure memory with analysis; then qualify four-deck layer switching. Compare identical workloads against upstream Mixxx. Separately map the stem migration path and evaluate the 1 GB profile. Source research supports this experiment, not a switch of production baseline today.
