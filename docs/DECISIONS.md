# Proposed architecture decision records

Date: 2026-09-23. All records are **Proposed**, pending collaborative review and relevant hardware gates. Evidence is maintained in the [blueprint](BLUEPRINT.md) and [research reports](research/).

## ADR-001 — Retain the integrated Mixxx application

**Context:** The appliance needs synchronized playback, controllers, metadata and touch interaction. Rebuilding these together would expand scope substantially.

**Decision:** Retain Mixxx's engine, library, mappings and native UI. Make the smallest necessary upstream-compatible changes.

**Alternatives:** xwax/PiDeck for a narrower DVS product; engine extraction; a new engine and browser application.

**Consequences:** Faster route to an integrated prototype; dependence on Mixxx's UI and release architecture. No assumed public remote API. Keep patch sets small and documented.

**Revisit if:** measured limitations cannot be resolved without a larger fork. See [engine research](research/engines-and-library.md).

## ADR-002 — Qualify FLX4 and FLX10 independently

**Context:** Controller control mappings and sound interfaces have different support boundaries.

**Decision:** Qualify FLX10 first and FLX4 next, following the user's confirmed priority. Run independent device, audio, initialization, feedback and performance gates for each.

**Alternatives:** Start with both simultaneously; declare generic Pioneer support.

**Consequences:** The first target carries more compatibility uncertainty. Start with FLX10 two-deck playback on the available 2 GB Pi; four decks and stems are desirable extensions. FLX4's documented support does not discharge any FLX10 gate.

**Revisit if:** FLX10 fails a hard compatibility gate; present evidence and options before changing the user's target. See [controller research](research/controller-compatibility.md).

## ADR-003 — Minimal OS with a local graphical session

**Context:** A touchscreen requires graphics and touch input even without a full desktop.

**Decision:** Evaluate an ARM64 minimal Pi OS base and automatic local Mixxx session. Use Mixxx-pi-gen as an integration reference; compare its pinned recipe against official image tooling before selecting the release builder.

**Alternatives:** Full desktop distro; bare framebuffer/direct Qt platform integration; custom embedded distribution.

**Consequences:** Smaller appliance surface without immediately owning a new display platform. Wayland/X11, compositor, Qt and GPU versions become explicit compatibility inputs. Do not combine different image-builder projects as interchangeable layers.

**Revisit if:** the reference image fails reproducibility, touch, graphics, or recovery requirements. See [platform research](research/platform-and-appliance.md).

## ADR-004 — Benchmark a simple audio route before adding audio services

**Context:** Reliability requires known main/cue routing, bounded latency and stable device identity.

**Decision:** Start with stable Mixxx and direct ALSA on one controller sound device. Compare JACK where justified. Treat native PipeWire development support as a separate experiment.

**Alternatives:** JACK-first, PipeWire compatibility, development-native PipeWire, multiple sound devices.

**Consequences:** Less routing complexity; exclusive device access may limit other system audio. The simplest configuration may not be the best-performing one; measurements decide.

**Revisit if:** a controller requires another route or newer stable support proves better. See [official stable audio guidance](https://manual.mixxx.org/2.5/en/chapters/preferences/sound_hardware.html).

## ADR-005 — Adapt a native skin before designing an external UI

**Context:** A new external UI would require an unproven integration boundary; QML developments are not a Pi touch certification.

**Decision:** Test existing native skins on the target display and adapt the best legally reusable candidate. Track QML progress separately.

**Alternatives:** Custom Qt/QML fork, browser frontend, full desktop layout without adaptation.

**Consequences:** Reuse engine/UI bindings and library workflows; some dialogs may require upstream changes. Skin licensing and target resolution are acceptance inputs.

**Revisit if:** essential workflows remain impossible without a keyboard. See [skin documentation](https://github.com/mixxxdj/mixxx/wiki/Creating-Skins).

## ADR-006 — Offline local playback is the baseline; interoperability is additive

**Context:** Audio-file playback, Rekordbox metadata compatibility and stem separation are distinct capabilities.

**Decision:** Qualify ordinary local tracks first. Use native supported imports before custom adapters. Keep original libraries read-only during evaluation and test each metadata field. Defer live stem separation until measured feasibility exists.

**Alternatives:** Direct Rekordbox database manipulation; mandatory external preparation service; cloud music dependency.

**Consequences:** A smaller independently useful appliance; no implied complete migration or Rekordbox parity. Offline precomputation may later provide optional capabilities without live CPU load.

**Revisit if:** a specific library format or stems is mandatory for first acceptance. See [library research](research/engines-and-library.md).

## ADR-007 — Separate maintenance from performance

**Context:** Updates, analysis and recovery can interfere with playback or persistent data.

**Decision:** Use explicit performance and maintenance states. Keep bounded logs, versioned configuration backups and a recoverable previous image. Select a simple recovery image first; evaluate A/B updates only when the release process requires them.

**Alternatives:** Unattended package updates while playing; immutable storage without a persistent-profile design; custom fleet services from day one.

**Consequences:** More deliberate update workflow and storage planning; simpler live-session behavior. Root filesystem protection does not itself protect the writable library.

**Revisit if:** unattended fleet deployment becomes an actual requirement. Validation in [VALIDATION.md](VALIDATION.md).

## ADR-008 — Qualify BiteDJ before selecting the application distribution

**Status:** Proposed; supplements ADR-001 and ADR-005 without abandoning the Mixxx engine.

**Context:** BiteDJ provides substantial appliance behavior that would otherwise need integration. Source inspection also exposes a two-deck visible layout, a USB-centered metadata policy, an unresolved protected-load requirement and unverified FLX10 support.

**Decision:** Evaluate pinned BiteDJ against upstream Mixxx on the same 2 GB Pi/FLX10 configuration in a future phase. Compare full-fork adoption against selective reuse. No baseline switch in Phase 1.

**Alternatives:** Immediately adopt BiteDJ; ignore it and rebuild all appliance behavior; combine multiple forks wholesale.

**Consequences:** Potentially less UI/media implementation; additional dependency, scheduling, persistence and upstream-merge assessment. A skin-only copy cannot reproduce its C++ additions.

**Acceptance evidence:** reproducible ARM64 build, correct main/cue, protected loading, touch-only operation, verified media persistence, sustained memory/audio measurements, and a costed four-deck/stem path. See [BiteDJ report](research/bitedj-viability.md).

## ADR-009 — Two display views share one playback session

**Status:** Proposed implementation for a confirmed user requirement.

**Context:** The user wants a 15-inch portrait playlist display alongside the 7-inch touchscreen. Hardware output support alone does not create a separate application library view.

**Decision:** Prefer two native windows in one Mixxx-derived process, sharing library selection, controller state and audio engine. Keep a single-screen fallback and rotate/map inputs per output. Evaluate QWidget rehosting and upstream QML auxiliary-window work before implementation.

**Alternatives:** Stretched single window; external frontend with a new API; two independent engine instances. The latter does not provide the required shared session.

**Consequences:** Additional focus, window-lifecycle and memory work; BiteDJ selection now includes multi-window feasibility. The open upstream QML PR is not production support and is not directly applicable to BiteDJ's QML-free base.

**Acceptance evidence:** correct per-deck loads from both screens/controller, protected playing tracks, independent rotation, accessible keyboard/errors, no audio change on HDMI hotplug, and measured dual-screen workload on 2 GB/1 GB profiles. See [dual-display report](research/dual-display-workflow.md).
