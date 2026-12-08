# Engines, libraries, and offline stems

Research snapshot: 2026-09-23. Scope: software foundation and music interoperability for a Raspberry Pi 5 appliance with Pioneer controllers. This is a research/design document; no implementation or hardware test was performed. Upstream documentation proves documented capabilities, not performance on our target hardware. Recommendations and proposed tests below are architectural judgments.

## Recommendation

Use upstream Mixxx as the initial integrated playback, mixing, controller, and library application. Start with two decks and ordinary local audio. Keep its audio path and library ownership together; add appliance services around it before considering engine extraction. Treat Rekordbox USB import as a compatibility tier and stems as a later experiment. Do not make proprietary feature parity a prerequisite for useful standalone operation.

The current upstream release page identifies **Mixxx 2.5.6**, released March 27, 2026, as latest and the final 2.5 maintenance release; the visible commit is `3ebac44`. This is a candidate baseline, not a hardware-qualified choice. Pin an exact tag and full commit during the later build qualification. [Mixxx releases](https://github.com/mixxxdj/mixxx/releases)

## Candidate assessment

Added after initial research: [BiteDJ](bitedj-viability.md) is a serious Mixxx-based appliance contender, not a separate DSP engine. Its USB-centered metadata persistence changes our data-ownership decision. Compare it against upstream before committing to either application distribution.

| Candidate | Verified scope and status | Fit / proposed disposition |
|---|---|---|
| [Mixxx](https://github.com/mixxxdj/mixxx) | Linux DJ application; repository identifies GPLv2. Stable and development builds are distinguished upstream. | **Primary foundation.** Use the application first; an independently embeddable, stable engine API has not been established by this research. |
| [xwax](https://xwax.org/) | Linux digital vinyl system. Official site announces 1.10 on May 3, 2026, with ALSA and SDL changes. [Download/license page](https://xwax.org/download.html) identifies GPLv3. | Maintained specialist alternative for turntable DVS. Its documented center is timecode vinyl; it does not provide evidence of a ready FLX controller/touch library appliance. Do not call it abandoned. |
| [PiDeck](https://pideck.com/) / [setup repository](https://github.com/pideck/pideck) | Raspberry Pi/xwax appliance precedent. Public site describes Debian Jessie/armhf and testing on Pi 3 B. Setup scripts start xwax, configure audio, and provide touchscreen buttons through simulated keypresses. | Reuse architectural lessons, not its old image as a Pi 5 baseline. No Pi 5 qualification established. Separate package license verification remains necessary; do not infer every script's license from xwax. |
| [terminatorX](https://terminatorx.org/) / [source](https://github.com/axkg/terminatorX) | Scratch-oriented realtime audio synthesizer. Homepage's newest visible release announcement is 4.2.0, August 26, 2022. Repository provides [COPYING](https://github.com/axkg/terminatorX/blob/main/COPYING). | Reference only. No demonstrated complete target controller/library workflow. Do not equate an older release announcement with proof of inactivity. Exact applicable source headers should be checked before copying components. |
| [djcmd](https://github.com/djcmd-project/djcmd) | Terminal DJ application; README describes ALSA, MIDI, library/crates and Mixxx database compatibility. It identifies Arch Linux POWER as its main target and GPLv3-or-later terms. | Interesting lightweight experiment, but a terminal interface is a poor initial touchscreen fit. No FLX-4/FLX-10 or Pi 5 validation established here; do not adopt on README claims alone. |

Mixxx's manual documents four decks, beat/key detection, sync, hotcues, looping, effects, and MIDI/HID controller use. These cover much of the functional foundation without a new DSP implementation. This does **not** establish that every Pioneer-specific button, display, audio route, or proprietary mode behaves identically. [Mixxx 2.5 manual](https://manual.mixxx.org/2.5/en/index.html)

### Architectural implications

These are proposed project decisions:

1. Prefer upstream configuration, mappings, and a touch skin before a permanent fork. A narrowly tracked patch set is easier to update than an independent engine.
2. Avoid promising a web frontend connected to a stable Mixxx service API until an actual supported interface is demonstrated. Replacing the UI can become engine, event-loop, and library integration work.
3. Keep discovery, indexing, copying, updates, and optional analysis away from the realtime workload. A usable appliance needs predictable operation more than an exhaustive checkbox list.
4. Keep the two-deck MVP runnable when later four-deck, stems, or library compatibility experiments fail.

## Library compatibility is several separate problems

| Input | Recommended treatment | Evidence boundary |
|---|---|---|
| Ordinary audio folders on internal or USB storage | First-class MVP source; copy optionally, or play in place with clear removal rules. | Validate actual codecs in the selected Linux build. |
| Traditional Rekordbox device export | First interoperability milestone using native Mixxx support. | Test each metadata type, not only whether tracks appear. |
| Rekordbox desktop `master.db` | Optional offline migration research. | Not the same format/workflow as a removable device export. |
| Device Library Plus `exportLibrary.db` | Explicitly separate compatibility milestone. | A parser exists; native Mixxx support is not established by that fact. |
| Rekordbox XML | Optional interchange path with path remapping and fixture tests. | XML availability does not prove lossless round trip or direct native import. |
| Engine DJ library | Optional future interoperability, outside Pioneer MVP. | libdjinterop's purpose is Engine, not a general Rekordbox adapter. |

Mixxx documents Rekordbox **Export mode** USB/SD libraries on FAT/HFS, and excludes databases relocated through desktop database management. It reads folders, playlists, beatgrids, hotcues, memory cues, and loops. Cue semantics differ: the first chronological memory cue becomes the main cue; remaining memory cues/loops populate hotcues, with colors imported. Its manual warns that analysis can cause playback skips. Documented formats include FLAC/WAV/AIFF/MP3/Ogg/Opus, while Linux AAC support depends on build configuration; DRM files are unsupported. Treat filesystem and codec statements as this manual's documented scope, then validate the actual appliance build. [Mixxx library manual](https://manual.mixxx.org/2.5/en/chapters/library)

### Import tooling candidates

**pyrekordbox — optional migration/inspection helper.** MIT-licensed Python project covering desktop `master.db`, XML, ANLZ, settings, and Device Library Plus. Its README lists tested Rekordbox versions 5.8.6, 6.7.7, and 7.0.9; database unlocking requires SQLCipher, and its test platforms are Windows/macOS. These are compatibility boundaries, not assurances for every current version or ARM64 Linux. Evaluate using copies of user exports and avoid writing to the original collection. Suitable for a later preparation tool, not a realtime engine dependency. [Repository](https://github.com/dylanljones/pyrekordbox)

**crate-digger — format evidence and optional import reference.** Java library for device exports and analysis files, with Kaitai definitions including `export.pdb`. Also supports retrieving files through Link-capable players' NFS service, which is a different use case from USB-attached FLX controllers. Its README states EPL-2.0 with conditional MPL-2.0/LGPLv3 secondary-license options, and explicitly includes generated parsers in that licensing scope. Do not assume generated code is license-free. Prefer native Mixxx import initially; consult this project for malformed/unsupported export diagnostics. [Repository](https://github.com/Deep-Symmetry/crate-digger)

**rekordcrate — optional Rust inspection tool.** MPL-2.0 Rust parser for Pioneer device exports with PDB, analysis and settings inspection commands; README warns of API changes during development. Useful as an independent fixture inspector if native import disagrees with expected metadata. It is not a DJ playback engine or a guarantee of complete export writing. [Repository](https://github.com/Holzhaus/rekordcrate). Published documentation for 0.3.0 also lists an XML module. [API documentation](https://docs.rs/rekordcrate/latest/rekordcrate/index.html)

**libdjinterop — defer unless Engine compatibility becomes a requirement.** LGPL-3.0 C++ library; README says only Engine Library is supported. It lists tracks, grids, cues, loops, waveforms, crates and playlists, with Engine OS 1.0.3–4.3.3 and Desktop 1.0.1–4.3.0 coverage. Album art and history are listed unsupported. Tested hardware listed is SC5000 and Mixstream Pro; broader compatibility is not established. This is not a solution for reading Rekordbox desktop or Pioneer USB databases. [Repository](https://github.com/xsco/libdjinterop)

The repositories above were inspected as of the snapshot date. Where no dated release or commit was reliably visible, maintenance cadence is **unverified**, not inferred from stars, repository existence, or search crawl date.

### Proposed data ownership rules

These are project design proposals, not claims about existing implementation:

- Mixxx owns performance-library metadata initially. Do not have multiple agents' future services concurrently edit its live SQLite database.
- Source media and imported collections remain distinct from appliance-generated analysis, settings, and performance history.
- Imports are read-only by default. Store provenance: source type, volume identity, source path, importer/version, import time, and conversion warnings.
- Resolve removable media by stable identity and deliberate mount paths. Define duplicate identity and relocated-track behavior before implementing synchronization.
- Preserve a manifest of metadata that cannot map exactly; do not silently reinterpret memory cues, phrase data, or proprietary settings.
- Start with one-way import. Export back into Pioneer formats requires a separately specified, fixture-tested round trip.

## Stems: generation, packaging, and playback are different layers

Mixxx's stem project announcement explicitly places file/engine features in **2.6**, describes NI stem containers, warns of significant CPU use, and distinguishes playback from on-the-fly separation. The dated article is not evidence that any arbitrary 2.5 release contains stems. It describes offline preparation and states that embedded mastering is unsupported in that implementation. The release candidate for this project must be tested independently. [Mixxx stem design announcement](https://mixxx.org/news/2024-08-26-stem-mixing/)

| Component | Evidence | Proposed role |
|---|---|---|
| [Demucs](https://github.com/facebookresearch/demucs) | MIT; upstream Meta repository archived January 1, 2025. README redirects to an author's fork and says only important fixes are expected there. Separates drums/bass/vocals/other. | Optional offline workstation preparation; pin code and model versions. No Pi 5 realtime claim. |
| [Spleeter](https://github.com/deezer/spleeter) | MIT code; Python/TensorFlow with 2/4/5-source models. Its GPU performance claims concern its own conditions. | Alternative offline separator for listening/quality comparison. Do not transfer desktop GPU timing to Pi 5. Maintenance cadence not established here. |
| [acolombier/stemgen](https://github.com/acolombier/stemgen) | MIT; creates NI stems from stereo or existing components. README says no stable release, describes an upcoming Rust/ONNX rewrite, and notes tested platform linux/amd64. | Experimental packaging/preparation tool. Pin a known version; prove ARM support if it is ever installed on the Pi. |

Recommended order: ordinary audio playback → optional precomputed stem playback → optional standalone offline generation → only then investigate realtime separation. A workstation used for optional stem preparation does not invalidate computer-free performance, but must not become a requirement for basic local-file playback. For controller mappings, explicitly define how four separated sources map onto any controller-specific three-part layout; equivalence must not be assumed.

## Qualification plan for a later phase

No tests below were run during research. Each is a proposed gate, with pass/fail evidence to be collected on actual hardware.

1. **Local library:** a licensed test corpus with MP3 CBR/VBR, FLAC, WAV, AIFF, Unicode paths, long names, missing artwork, large artwork, corrupt files and an optional AAC set. Report decoder support per build; errors must leave the playing deck uninterrupted.
2. **Rekordbox fixtures:** traditional device export, Device Library Plus-only export, dual-format export, XML and a copied desktop database. Test each independently; an unsupported source receives an explicit explanation.
3. **Metadata fidelity:** playlist hierarchy/order, cue timestamp/color/name, memory cues, loop length, first beat/downbeat, dynamic tempo, and re-import behavior. Compare expected values and audible cue placement, especially for compressed formats.
4. **Storage lifecycle:** insertion while playing, import cancellation, mount-name changes, power loss during index updates, full disk, safe eject and unexpected removal. Establish desired behavior before implementation; never promise continued playback from a removed source without measuring buffering.
5. **Load isolation:** while two tracks play and a user browses, measure track-load latency, UI responsiveness, memory, audio underruns and thermal behavior during library scans. Repeat four decks only as a separate capability gate.
6. **Stem experiment:** compare ordinary-track baseline to two precomputed stem decks, then four if required. Record processing load, latency, pitch/key changes, FX behavior, and source alignment. Offline generation tests must record wall time and peak memory independently of playback.
7. **Upgrade/rollback:** back up the appliance library, apply the candidate engine version to a copy, check migration behavior and restore the prior image/library pair. Pin parser and codec dependencies with the engine.

## Outstanding decisions

- Must the first product accept existing Rekordbox USB sticks, or can that follow the plain-file MVP?
- User clarification: FLX10 comes first, FLX4 next; four decks are desirable and stems depend on hardware capacity. The proposed first measured tier is two ordinary decks, with extensions qualified separately.
- Is optional workstation preparation acceptable, provided browsing and performance are fully standalone?
- Does the intended suite ever need to write Pioneer-compatible export media? Reading does not settle that scope.
- User owns 1 GB and 2 GB Pi 5 boards and a 7-inch touchscreen. Use 2 GB as the proposed first test target; storage, panel specification, firmware and audio configuration still need identification.

The evidence supports Mixxx as the strongest initial reuse choice. The largest remaining uncertainties concern target-hardware behavior and precise compatibility expectations, not the existence of open-source playback software.
