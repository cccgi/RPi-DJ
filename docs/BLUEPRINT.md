# RPi-DJ: collaborative system blueprint

Research date: 2026-09-23. Author: Codex, lead research and architecture synthesis. Status: proposed for review by the user, Claude, Gemini, and Hermes.

## Recommendation

Build an appliance around Mixxx, retaining its audio engine, controller framework, library, and native interface. Add a minimal Linux graphical session, a touchscreen-oriented skin, controller profiles, and appliance lifecycle management. Avoid extracting a new audio engine or building a browser frontend in the first implementation.

Per the user's confirmed priority, qualify **FLX10 first and FLX4 next**. FLX4 remains a useful documented compatibility reference, not a substitute first milestone. A successful FLX4 demo would not establish FLX10 readiness.

The most consequential unresolved question is whether each controller exposes the required control and audio paths on the selected Linux kernel. Feature mappings, USB audio routing, power, and sustained performance require separate evidence. The detailed [controller report](research/controller-compatibility.md) is the authority for compatibility findings and caveats.

## Evidence and confidence

**Research supplement:** The user's DDJ-1000 Pi trail identifies a closer appliance reference and a concrete USB capture-comparison method. Promote it to the controller/skin shortlist; preserve the distinction between audio quirks, HID display initialization and MIDI mappings. See the [transfer assessment](research/ddj1000-transfer-to-flx10.md) for source conflicts, reuse boundaries and the proposed FLX10 investigation sequence. This strengthens the investigation path without claiming FLX10 compatibility.

- **Documented:** official documentation or inspected upstream source describes the capability.
- **Project claim:** a repository author reports support; this project has not reproduced it.
- **Proposed:** our design choice or acceptance target.
- **Unverified:** insufficient evidence or an outstanding hardware test.

No Pi/controller benchmark results are claimed in this blueprint. Repository availability, screenshots, video demonstrations, and successful compilation cannot substitute for measured audio reliability.

Mixxx's download page currently identifies 2.5.6 as stable, with 2.6 beta and 2.7 development tracks. Pin the selected version and dependencies before implementation; do not build an appliance against a moving branch. [Official downloads](https://mixxx.org/download/)

Native PipeWire work is documented on the development branch with developer-mode testing. Keep that distinct from using stable Mixxx through ALSA or JACK. [Upstream PipeWire report](https://mixxx.org/news/2026-08-24-gsoc-2026-pipewire-support/)

LateNight QML is experimental, retains legacy UI boundaries, and is explicitly not a dedicated touch layout. Its reported measurements are on an Apple M2, not a Pi. It is a future reference, not evidence for our appliance's performance. [Upstream QML report](https://mixxx.org/news/2026-09-21-gsoc-2026-final-report-latenight-qml/)

## Product scope and requirements

“Headless OS” is interpreted as a minimal base without a general-purpose desktop. A local touchscreen still needs a graphics/input stack and a running graphical application. If truly display-server-free operation is required, that becomes a separate technical investigation.

| ID | Requirement | First acceptance scope |
|---|---|---|
| F01 | Boot directly into DJ operation | No keyboard, terminal, or network required for normal startup |
| F02 | Browse and search local music | Touch and controller browsing; on-screen text input |
| F03 | Load and play independently | Two decks first, protected loading onto a playing deck |
| F04 | Core performance controls | Play/cue, pitch, jog, sync, loops, hotcues, EQ, filter and basic effects |
| F05 | Separate audience and headphone mixes | Verify physical main and cue outputs, not merely UI meters |
| F06 | Persistent preparation | Library, playlists/crates, analysis, cues and settings survive reboot |
| F07 | Removable media | Clear discovery, missing-media state and safe removal workflow |
| F08 | Touchscreen appliance operations | Audio/controller status, brightness where supported, shutdown and recovery |
| F09 | FLX10 first, FLX4 next | Qualify FLX10 control/audio first with two decks, then attempt four decks; add FLX4 separately |
| F10 | No laptop at performance time | All first-scope workflows available locally; optional preparation elsewhere |
| F11 | Optional dedicated portrait library display | Non-touch 15-inch 1080p HDMI panel; controller navigation and 7-inch touch search; shared session/protected loads; primary-only fallback |

Rekordbox metadata migration, four decks, precomputed stems, advanced jog displays, hardware effects parity, DVS, DMX lighting, streaming services and Pro DJ Link are separate extensions. Their priority is open. We do not promise proprietary Rekordbox features merely because the same physical button exists on a controller.

Proposed quality targets and measurement procedures are in [VALIDATION.md](VALIDATION.md). The user has Pi 5 boards with **1 GB and 2 GB RAM** and a **7-inch touchscreen** linked at [the supplied product listing](https://a.co/d/000LwWUd). The short link could not be resolved by the research tool; panel model, resolution, HDMI/DSI connection, touch interface and power draw remain unverified. Power supply, cooling, storage and library size are still unspecified.

Use the available **2 GB Pi as the first qualification target**, then test a reduced 1 GB profile. Both capacities are listed by Raspberry Pi; their existence does not establish DJ workload suitability. [Official Pi 5 specifications](https://www.raspberrypi.com/products/raspberry-pi-5/)

Four decks are desirable, and stems are an exploratory goal if resources permit. Do not buy larger hardware based solely on this research. First measure resident memory, system available memory, memory pressure, swap activity and audio behavior on the actual boards. Avoid a second browser process and concurrent analysis during initial playback. If 1 GB fails, report it as an unsupported configuration for that workload rather than silently relying on storage swap.

Test extensions separately: two ordinary decks → four ordinary decks → two precomputed stem decks → combined workloads only if earlier gates pass. Offline separation and live separation have separate memory/CPU budgets. A development Mixxx build required by a chosen FLX10 mapping is a distinct candidate with its own qualification; do not assume the stable 2.5 baseline can run every community mapping.

## Candidate selection

**BiteDJ follow-up:** [source assessment](research/bitedj-viability.md) promotes this Mixxx-based appliance fork to a serious alternative application base. Retain upstream Mixxx as the comparison baseline until ARM64/FLX10 qualification, data-ownership review and four-deck UI work are assessed. This is an amendment to the original shortlist, not an accepted platform switch.

This table expresses architectural judgments; repository-level sources and license caveats are in the linked research reports.

| Candidate | Role and suitability | Principal tradeoff | Proposed disposition |
|---|---|---|---|
| Mixxx | Integrated DJ engine, library, controller mappings and GUI | Customization follows upstream architecture and releases | Core platform |
| BiteDJ | Mixxx-derived touch/USB appliance application | Fork maintenance; FLX10 unverified; inspected UI centers on two decks; stems pending | Serious alternative to qualify against upstream |
| Mixxx-pi-gen | Appliance/image recipe and integration reference | Exact fork, OS baseline and Pi5 compatibility require inspection | Reuse selectively after audit |
| Official pi-gen / rpi-image-gen | Reproducible OS image foundation | Need appliance-specific configuration and build validation | Compare against community recipe |
| xwax / PiDeck | Focused digital vinyl and appliance references | Different controller and library workflow; more assembly for this product | Reference or narrow fallback |
| Touchscreen Mixxx skins | Potential starting point for interface | Screen dimensions, license and release compatibility vary | Evaluate on actual display |
| pyrekordbox / crate-digger / libdjinterop | Specialized metadata or ecosystem interoperability | Different formats, languages and compatibility boundaries | Optional adapters only |
| New custom engine + web UI | Maximum product control | Recreates audio, library, controller and synchronization work | Reject for initial implementation |

## Proposed architecture

```mermaid
flowchart TB
  T[Touchscreen] --> G[Minimal local graphical session]
  G --> U[Mixxx native UI and touch skin]
  C[Pioneer controller] <-->|USB control and feedback| M[Mixxx controller mapping]
  U --> E[Mixxx deck and mixing engine]
  M --> E
  L[Mixxx library and analysis] --> E
  S[Music storage] --> L
  E --> A[Selected Linux audio backend]
  A -->|USB audio| C
  C --> O[Physical main and headphone outputs]
  P[Appliance lifecycle and status] --> G
  P --> V[Media mount and device readiness]
  V --> S
  P --> D[Health logs and configuration backups]
```

The diagram shows logical boundaries; UI, mappings, library and engine largely remain inside Mixxx. It does not propose a new microservice for every box. FLX10 hardware-mixing topology may require a different audio route after measurement.

### Audio and control boundary

Use one validated controller audio device for main and cue where possible. Choose direct ALSA as the first benchmark configuration; compare JACK only when routing or measured results justify it. Avoid competing desktop audio ownership. A multi-device fallback needs clock-drift and cue synchronization tests and changes the product's cabling requirements.

Keep USB feedback and controller mapping work bounded. Do not run file import, network calls or analysis in real-time audio callbacks. Mixxx's engine documentation explains why blocking operations can cause underruns. [Engine threading](https://github.com/mixxxdj/mixxx/wiki/Developer-Guide-Engine)

No general-purpose out-of-process Mixxx control API has been established by this research. Do not assume a skin's control bindings or mapping engine API are a stable REST/WebSocket interface. A later external UI requires a separately specified bridge, lifecycle model and performance budget.

### Interface boundary

The user has added a dedicated 15-inch portrait HDMI library display, with Rekordbox screenshots as workflow references. Design two views sharing one application/engine/library state: compact performance on the 7-inch touchscreen and long playlists on the external display. This requires an explicit multi-window design, not just HDMI configuration. Stable Mixxx/BiteDJ separate-library support is not established; upstream QML work remains unmerged. See the [dual-display assessment](research/dual-display-workflow.md). Add per-output rotation, touch mapping, controller-focus rules and hotplug fallback before selecting the final UI base.

Begin with an existing native skin and prioritize large library rows, visible selected deck, clear load actions, readable waveforms, cue state, and persistent fault indicators. Mixxx documents XML/QSS skin customization; keep custom assets outside upstream-owned resource files. [Skin authoring](https://github.com/mixxxdj/mixxx/wiki/Creating-Skins)

Design three user views: performance, browser/search, and setup/recovery. Performance must keep essential playback state visible while browsing. Check touch scrolling, text entry, modal dialogs, long-press behavior, and settings access on the real display. Controller controls remain the primary precision interface for jogs and faders.

### Storage and lifecycle boundary

Keep the base OS, writable Mixxx profile, music, and bounded logs conceptually separate. Mixxx owns its live database. An importer must not directly mutate that database while Mixxx runs; use supported import paths or an offline, version-aware migration with backups.

Use stable media identities and explicit missing-file handling. An imported playlist must not silently bind to a different file with the same filename. Preserve originals and report unsupported metadata. Define behavior for removal during playback rather than assuming cached audio will always continue.

Startup sequence: establish storage and graphical session; identify controller and audio device; select a known profile; start Mixxx; report ready only after the correct audio route exists. Missing hardware leads to a visible setup state. Never silently select HDMI or a different output as an audience route.

Updates occur in a maintenance state with playback stopped. Back up configuration before migrations and keep a tested previous image. Automatic restart after a crash may restore the interface but must not automatically resume loud playback. A watchdog is not an assurance of uninterrupted music.

### Operational security and distribution

Use a non-root performance account, narrowly scoped device access, optional authenticated maintenance access, no default passwords, and no unnecessary listening services. Removable media is data: never execute its scripts. Bound parsers, file sizes and analysis work. Keep diagnostic exports free of credentials and avoid unnecessary disclosure of library paths.

Record licenses, source revisions, build options, dependencies, patches and asset provenance in a release manifest. Mixxx is GPL-2.0-or-later; consult its actual license and dependency notices when planning distribution. Skin art, fonts and models have independent provenance. No Pioneer artwork or product branding should be assumed reusable. [Mixxx source/license reference](https://github.com/mixxxdj/mixxx)

## Failure priorities

| Failure | Required design behavior |
|---|---|
| Controller reconnect | Detect state; re-establish required initialization; show routing status; prevent unsafe automatic playback |
| Storage removal | Show missing media and prevent misleading load success; preserve profile consistency |
| Power loss | Recover profile or restore backup; test filesystem and database behavior |
| Overheating / power instability | Surface fault evidence; reduce workload only through tested profiles |
| Audio overload | Record underruns; preserve audio priority over waveform detail and background work |
| Bad image or migration | Restore previous known-good image and matching profile backup |
| Display failure | Existing physical controls may still function, but never assume recovery actions are usable |

## Phase boundaries

Phase 1 delivers these documents and evidence gaps. Phase 2, only when requested, should resolve FLX10 enumeration and main/cue playback on the 2 GB Pi first. Phase 3 would build the touch appliance and persistent media workflows. Phase 4 would qualify four-deck/stem extensions, the 1 GB profile and FLX4 support. A release phase follows sustained tests, repeatable image builds and recovery drills.

Research supports a **conditional go for a Mixxx-based prototype**, not a claim that a complete standalone replacement already exists. The user and the four named collaborators should review the proposed decisions before architecture is marked accepted.
