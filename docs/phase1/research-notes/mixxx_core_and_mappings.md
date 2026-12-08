# Mixxx as core engine for an RPi5 standalone DJ unit (DDJ-FLX10 / DDJ-FLX4) — research notes (as of 2026-09-23)

Method note: GitHub API and mixxx.discourse.group were not readable from this environment (GitHub API not enabled; Discourse returns 403 / robots-disallowed). Primary evidence therefore comes from the Mixxx `CHANGELOG.md` on `main` (fetched raw 2026-09-23), mapping/source files fetched raw from `raw.githubusercontent.com`, manual.mixxx.org, mixxx.org, and community repos' READMEs. Discourse threads are known only by title (from search results) and their content is NOT verified.

## 1. Mixxx versions, release dates, headline features, roadmap

### Takeaway
Stable is **2.5.6 (released 2026-03-25/27, said to be the last 2.5 release)**, with 2.5.7 accumulating fixes; **2.6 has been in beta since 2025-05-11 and is still "Unreleased" in the changelog as of Sept 2026**; 2.7 is offered as alpha snapshots. Headline 2.6 features: STEM-file playback with per-stem volume/FX, controller screen renderer (QML), MIDI Through port, Qt5 dropped. The QML "3.0" UI is still flagged "highly unstable" and is being built out via GSoC 2026.

### Cited Findings
- Mixxx 2.5.6 released (news dated Fri 27 March 2026; changelog header dates it 2026-03-25); post says this "should be the last 2.5 release" — [mixxx.org news](https://mixxx.org/news/2026-03-27-mixxx-2_5_6-released/), [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Release history from CHANGELOG: 2.5.0 (2024-12-24), 2.5.1 (2025-04-27), 2.5.2 (2025-06-13), 2.5.3 (2025-09-02), 2.5.4 (2025-12-14), 2.5.5 (skipped), 2.5.6 (2026-03-25), 2.5.7 (unreleased), 2.6.0 (Unreleased), 2.7.0 (Unreleased) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- 2.5.0 moved to Qt6: "Mixxx is now using Qt6 ... Build system defaults to Qt6. Qt5 build support will be dropped with Mixxx 2.6" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- 2.6 beta announced 2025-05-11: STEMS ("control the Volume and Effects for each of these Stem-tracks independently"), hotcue moving/reordering, library key colors / waveform overview column / `bpm:locked` filter, controller backend "Screen renderer support for controller displays", "New file and color setting types", "MIDI Through Port enablement" — [Mixxx 2.6 beta Released](https://mixxx.org/news/2025-05-11-mixxx-2_6_beta-released/)
- 2.6 stem support is for STEM files ("Add simple support for STEM files" #13044, stem controls and waveforms #13086, analyser support #13106, quick effect on stem #13123, advanced stem loading COs #13268) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [PR #13044](https://github.com/mixxxdj/mixxx/pull/13044)
- 2.6 controller backend: "Add screen renderer to support controllers with a screen" (#11407, #13334), "ControllerRenderingEngine: add OpenGL ES for controller screen rendering" (#15566), "fix deadlock with mappings with display controllers" (#15524), deprecate `lodash.mixxx.js`/`script.deepMerge` (#13460), new controller settings types file/color (#13669), MIDI Through in non-developer sessions (#13909), `isBrakeActive()/isSpinbackActive()/isSoftStartActive()` (#14925), "Fix changing stem group for deck in ComponentsJS" (#14928) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [PR #11407](https://github.com/mixxxdj/mixxx/pull/11407), [PR #15566](https://github.com/mixxxdj/mixxx/pull/15566)
- 2.6 waveforms: new "rendergraph" library used for waveform rendering (#14007 and many follow-ups); "Disable textured waveforms when using OpenGL ES" (#13381) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- 2.6 target support: "Add QGLES2 option for UNIX" (#14489), "Don't set GL_BGRA if QT_OPENGL_ES_2" (#14488), Windows/macOS on Qt 6.8.3, retire Ubuntu Jammy 22.04, Flatpak packaging files — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- mixxx.org download page (Sept 2026): stable = 2.5.6; "Mixxx 2.6 (Beta)" not intended for live use; "Mixxx 2.7 (Alpha)" development snapshots — [mixxx.org/download](https://mixxx.org/download/)
- 2.6.0 release checklist wiki page last edited 2025-12-19; no target date listed — [Release Checklist 2.6.0](https://github.com/mixxxdj/mixxx/wiki/Release-Checklist-2.6.0)
- QML/3.0 UI: CLI help text for `--new-ui`/`--qml`: "Loads the highly unstable 3.0 Mixxx interface, based on QML. You need to use a new setting profile, or run with 'allow-dangerous-data-corruption-risk'..." — [src/util/cmdlineargs.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/util/cmdlineargs.cpp); QML skin testable via `--qml` since 2.5 — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- GSoC 2026 projects: "Rebuilding the LateNight Theme in QML" (posts 2026-06-06 and final report 2026-09-21, covering "native decks, mixer, effects, samplers, Mic/Aux, menus, responsive layouts, and waveform work"), "PipeWire support" (2026-08-24), "Canonical Master Release Track ... Chromaprint" (2026-08-24); "Introducing Mixxx e.V." nonprofit (2026-07-02) — [mixxx.org/news](https://mixxx.org/news/)

### Inferences
- For a product being built in late 2026, the realistic base is either 2.5.x (stable, no stems/screens) or a pinned 2.6-beta/2.7-alpha snapshot (needed for stems, controller screens, FLX4 stems/key-shift). 2.6 has now been in beta ~16 months, so "wait for 2.6 final" carries schedule risk.
- Mixxx "stems" = playback of pre-separated NI STEM (.stem.mp4) files; I found no evidence of built-in real-time stem separation in 2.6/2.7 (the changelog only describes STEM-file support). A standalone unit wanting rekordbox/Serato-style on-the-fly separation would need an external offline separator (e.g. Demucs) writing STEM files.
- The QML 3.0 UI is not production-ready; a product UI should either use a legacy (XML/QWidget) skin or a fork/QML work of its own.

### Gaps
- Exact 2.6.0 final release date: not found; still unreleased per CHANGELOG on main (2026-09-23). No public 3.0 roadmap date found.
- Whether 2.7 includes real-time stem separation: not verified (no changelog entries seen for it; 2.7.0 section is empty in CHANGELOG).

## 2. DDJ-FLX4 mapping in Mixxx

### Takeaway
Official, shipped since **Mixxx 2.4.0 (2024-02-16)** (based on the DDJ-400 mapping, author "Robert904"), improved in 2.4.1/2.4.2/2.5.0; 2.6 adds **stems pad mode and Key Shift**. Core deck/mixer/jog/hotcue/loop/beatjump/sampler work; **Smart CFX, Smart Fader, Pad FX and Keyboard modes are not implemented**. It is 2-deck only.

### Cited Findings
- 2.4.0: "new: Pioneer DDJ-FLX4 controller mapping based on DDJ-400 [#11245]" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [PR #11245](https://github.com/mixxxdj/mixxx/pull/11245)
- 2.4.1 (2024-05-08): "Pioneer DDJ-FLX4: Add waveform zoom and other mapping improvements"; 2.4.2 (2024-11-26): "Pioneer DDJ-400 and DDJ-FLX4: Remove tap beat mapping to resolve conflict with toggle quantize and fix shift + play"; 2.5.0: "Pioneer DDJ-FLX4: Mapping improvements [#12842]" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- 2.6.0 (unreleased): "Pioneer DDJ-FLX4: fix obsolete hotcue status keys [#15555]", "implement Key Shift [#15674]", "support for stems [#15528]" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [PR #15528](https://github.com/mixxxdj/mixxx/pull/15528), [PR #15674](https://github.com/mixxxdj/mixxx/pull/15674)
- Mapping files exist on `main`, `2.6` and `2.5` branches: `res/controllers/Pioneer-DDJ-FLX4.midi.xml` + `Pioneer-DDJ-FLX4-script.js`; XML header on main: `mixxxVersion="2.6"`, author `Robert904`, "Controller Midi Mapping for the Pioneer DDJ-FLX4 (based on DDJ-400 mapping)", forum link mixxx.discourse.group/t/pioneer-ddj-flx4 — [Pioneer-DDJ-FLX4.midi.xml](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4.midi.xml)
- 2.6 manual page: made for firmware 1.02; works: jog scratch/nudge, play/cue/sync, loops, Hot Cue, Beat Loop (1/4–32), Beat Jump, Sampler, Stems (mute/unmute stems, stem FX), Effect unit 1 with channel routing and LEVEL/DEPTH; NOT implemented: "Keyboard" pad mode, Pad FX modes, Smart CFX, Smart Fader; 2-deck controller; mic input not routed to computer; class compliant — [Mixxx manual 2.6: Pioneer DDJ-FLX4](https://manual.mixxx.org/2.6/en/hardware/controllers/pioneer_ddj_flx4)
- 2.4 manual page also exists — [Mixxx manual 2.4: DDJ-FLX4](https://manual.mixxx.org/2.4/en/hardware/controllers/pioneer_ddj_flx4)
- Community alternative "Pioneer DDJ-FLX4-ghz" / "FLX2-ghz" (Tomash GHz), based on DDJ-400 work (Warker, nschloe, dj3730, jusko, Robert904): jog sensitivity settings, library-browse workflow (encoder opens maximized library, Load closes it), Beat FX and CFX where hardware supports; FLX2 gets a Smart CFX *approximation* (QuickEffect presets toggling Moog Filter / Filter Echo) — [ghztomash/FLX-Mixxx](https://github.com/ghztomash/FLX-Mixxx)
- Forum threads (content not readable here, titles only): "Pioneer DDJ-FLX4" (main thread, t/26553), "DDJ-FLX4 Mapping" (t/33496), "Pioneer DDJ-FLX4 mapping rework (WIP) – influenced by my Hercules Inpulse 300 Mk2 mapping" (t/33325), "Using the Pioneer DJ DDJ-FLX4" (t/33435) — [t/26553](https://mixxx.discourse.group/t/pioneer-ddj-flx4/26553), [t/33496](https://mixxx.discourse.group/t/ddj-flx4-mapping/33496), [t/33325](https://mixxx.discourse.group/t/pioneer-ddj-flx4-mapping-rework-wip-influenced-by-my-hercules-inpulse-300-mk2-mapping/33325), [t/33435](https://mixxx.discourse.group/t/using-the-pioneer-dj-ddj-flx4/33435)

### Inferences
- FLX4 is well-supported for a product MVP; Smart CFX/Smart Fader/Pad FX would have to be implemented in a custom mapping (JS) using Mixxx effect chains/QuickEffects. FLX4 also exposes a USB audio interface (class compliant), so it can double as the unit's audio output.

### Gaps
- VU meter / LED feedback details were not itemized in the 2.6 manual extraction; not verified (DDJ-400-derived mappings normally send LED feedback; FLX4 has no channel VU meters beyond level indicators — unverified).
- Open GitHub issues for FLX4 could not be enumerated (API blocked).

## 3. DDJ-FLX10 mapping status

### Takeaway
**No official DDJ-FLX10 mapping ships in Mixxx** (no file on main/2.6/2.5 as of 2026-09-23). Community work exists: **Veezuhz's MIDI mapping (v1.0.1)** plus reverse-engineered HID/jog-screen work, and **Loui1979/MIXXX-FLX10** which adds a libusb relay daemon to drive the jog LCDs. Jog screens require taking the device out of normal class-driver mode, which currently **costs the FLX10's built-in audio interface** under Linux.

### Cited Findings
- Probing raw files `Pioneer-DDJ-FLX10.midi.xml`, `Pioneer-DDJ-FLX10-scripts.js`, `Pioneer-DDJ-FLX10.hid.xml` on branches main, 2.6, 2.5 → 404; no FLX10 entry in CHANGELOG (fetched 2026-09-23) — [mixxxdj/mixxx res/controllers](https://github.com/mixxxdj/mixxx/tree/main/res/controllers), [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- A GitHub Actions run titled "Pioneer ddj flx10 mapping" (commit c3fa4d3) exists in mixxxdj/mixxx Actions, suggesting a PR was opened (status unverified) — [Actions run 20494868440](https://github.com/mixxxdj/mixxx/actions/runs/20494868440)
- Veezuhz mapping README: "Mixxx controller mapping for the Pioneer DDJ-FLX10 (v1.0.1)"; NON-HID version "most stable at the moment" = `Pioneer-DDJ-FLX10-scripts.js`, `Pioneer-DDJ-FLX10-midi.xml`, common scripts; Linux users need `flx10_unlock_v2.py` (reverse-engineered handshake from Pioneer settings utility) because jog wheels otherwise show "no audio driver", and must re-run it every reconnect with Mixxx closed; 14 BEAT FX selector positions map to the first 14 Mixxx effect-chain presets — [Veezuhz/Mixxx_FLX10_Controller_Mapping](https://github.com/Veezuhz/Mixxx_FLX10_Controller_Mapping)
- Loui1979/MIXXX-FLX10: MIDI mapping `Controllers/Pioneer-DDJ-FLX10.midi.xml` + script; "made with/for Mixxx 2.6+ (Lou-MX runs Mixxx 2.7.0 Flatpak nightly)"; HID/jog-screen code credited to Victor Pineda (Veezuhz) — [Loui1979/MIXXX-FLX10](https://github.com/Loui1979/MIXXX-FLX10)
- Loui1979 HID README (jog screens): "The FLX10's jog LCDs only accept waveform data in HID display mode. Entering that mode is a set of 7 vendor control transfers on ep0 (captured from rekordbox)"; mode "does not survive a kernel-driver rebind", so a daemon owns the device via libusb and exposes a virtual ALSA MIDI port "DDJ-FLX10" to Mixxx; mapping JS sends deck data to the daemon via private SysEx `F0 7D ...` (track load, position, BPM); waveform encoded as PWV5 (16-bit LE: 5-bit height + 3-bit low/mid/high) at 150 fps from Mixxx analysis data; "Audio: the FLX10 is not available as a soundcard while the daemon owns it" (ISO-audio relay TODO); status: mode switch, screens, MIDI relay, LED/VU output, SysEx IPC done; live waveform upload/scroll hardware test pending; hotcue (xx39), album art (xx33), beatgrid (xx2f) screen extras deferred — [MIXXX-FLX10 HID/README.md](https://github.com/Loui1979/MIXXX-FLX10/blob/main/HID/README.md)
- Forum threads (titles only; content not verified): "Pioneer DDJ-FLX10 (Good scratch and JOG displays) Mixxx 2.6" (t/33085), "DDJ FLX10 HID mapping (static wave forms show)" (t/33783), older "Pioneer DDJ-FLX-10" (t/28683) — [t/33085](https://mixxx.discourse.group/t/pioneer-ddj-flx10-good-scratch-and-jog-displays-mixxx-2-6/33085), [t/33783](https://mixxx.discourse.group/t/ddj-flx10-hid-mapping-static-wave-forms-show/33783), [t/28683](https://mixxx.discourse.group/t/pioneer-ddj-flx-10/28683)
- Related: Mixar project issue "controller: AlphaTheta DDJ-FLX10 On Jog Display support" — [geovannimp/mixar #291](https://github.com/geovannimp/mixar/issues/291); Algoriddim djay community has an "unofficial" FLX10 MIDI mapping thread (useful for MIDI message reference) — [Algoriddim forum](https://community.algoriddim.com/t/ddj-flx10-unofficial-mapping/23148)

### Inferences
- The FLX10 jog-display path does **not** use Mixxx's built-in controller screen renderer (that targets bulk-endpoint devices like the S4 MK3); it uses an out-of-process libusb daemon. For the product, this daemon architecture (or porting it into a Mixxx HID/bulk mapping) is the main engineering risk; the audio-interface loss is a blocker if the FLX10's own sound card is meant to be the unit's output.
- Stems pads, "Track Separation" knobs, 4-deck switching, and Mixer-mode (standalone mixer) behavior are not documented in the READMEs read; they would need verification against the mapping source. Mixxx supports 4 decks and stem COs in 2.6, so these are mapping-work, not engine, gaps.

### Gaps
- Which FLX10 functions the community MIDI mappings cover (stems/Track Separation, 4-deck, pad modes, Smart CFX, Mix Point Link, VU meters) — Discourse threads unreadable and mapping sources not inspected.
- Status/number of the upstream FLX10 PR (only an Actions run seen).

## 4. How Mixxx controller mappings work (MIDI/HID/bulk, JS, screens, Components)

### Takeaway
A mapping = XML file (`.midi.xml` / `.hid.xml`) declaring controls and script files + JavaScript run in Qt's QJSEngine; HID and USB bulk are supported alongside MIDI; ComponentsJS is the standard helper library. Controller screens (QML rendered, sent to device) arrived in 2.6 (renderer) and are used by the S4 MK3 mapping in 2.7, Linux only out of the box.

### Cited Findings
- FLX4 XML structure: `<MixxxControllerPreset schemaVersion="1" mixxxVersion="2.6">`, `<scriptfiles><file functionprefix="PioneerDDJFLX4" filename="Pioneer-DDJ-FLX4-script.js"/>`, `<control>` entries with `<group>`, `<key>`, `<status>`, `<midino>`, `<options>` (e.g. `<Script-Binding/>`, `<SelectKnob/>`) — [Pioneer-DDJ-FLX4.midi.xml](https://github.com/mixxxdj/mixxx/blob/main/res/controllers/Pioneer-DDJ-FLX4.midi.xml)
- Linux HID uses hidapi hidraw backend (since 2.4) — "Use hidapi's hidraw backend instead of libusb on Linux [#4054]" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Bulk transfer / HID lists modernized and bulk deadlock fixed in 2.6 (#13622, #13735) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Controller API TypeScript declarations for mapping developers published (news 2024-08-18) — [mixxx.org news](https://mixxx.org/news/2024-08-18-controller-api-declartions/)
- S4 MK3 screens: "Added support for screens" in Mixxx 2.7.0; "The screens rendering is done using QML and the communication is achieved via BULK USB endpoint. Both of these features are not available out of the box on Windows and Mac for now"; screens are a separate mapping; local state (deck select/shift) doesn't reach screens; cross-mapping API needs a custom build with feature flags — [Manual 2.7: Traktor Kontrol S4 MK3](https://manual.mixxx.org/2.7/en/hardware/controllers/native_instruments_traktor_kontrol_s4_mk3); tracking epic — [Issue #13004](https://github.com/mixxxdj/mixxx/issues/13004)
- CLI `--controller-preview-screens`: "Preview rendered controller screens in the Setting windows"; `--controller-abort-on-warning`: stricter API misuse warnings, "New Controller Mappings should be developed with this option enabled!" — [cmdlineargs.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/util/cmdlineargs.cpp)
- ComponentsJS still maintained (stem-group fix #14928 in 2.6); wiki has "Components JS" and "MIDI Scripting" pages — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [Mixxx wiki](https://github.com/mixxxdj/mixxx/wiki)

### Inferences
- A product can ship its own FLX4/FLX10 mappings in the resource or user `controllers/` dir; screen rendering for FLX10 would require either porting the reverse-engineered protocol into a Mixxx HID/bulk screen mapping (QML scene → device packets) or keeping the external daemon.

### Gaps
- Exact JS language level (ES6/ES7) of QJSEngine in Qt6 builds not verified from a primary source in this session (training knowledge: Mixxx moved to QJSEngine in 2.3, supporting ES7).

## 5. Headless / minimal UI / remote control / CLI

### Takeaway
Mixxx cannot run truly headless — it is a GUI app requiring a skin (legacy XML skin or experimental QML). Minimal skins for small screens exist (e.g. LateNightMini). There is **no built-in HTTP/OSC/WebSocket control API**; the practical remote-control paths are MIDI (virtual ALSA ports / MIDI Through), HID, and keyboard mappings.

### Cited Findings
- CLI options present in `cmdlineargs.cpp` (main): `--full-screen`/`-f`, `--locale`, `--start-autodj`, `--rescan-library`, `--settings-path`/`--settingsPath`, `--resource-path`/`--resourcePath`, `--timeline-path`, `--enable-legacy-vumeter`, `--enable-legacy-spinny`, `--controller-debug`/`--controllerDebug`/`--midiDebug`, `--controller-abort-on-warning`, `--controller-preview-screens`, `--developer`, `--stats`, `--qml`/`--new-ui`, `--allow-dangerous-data-corruption-risk`, `--safe-mode` ("Disables OpenGL waveforms, and spinning vinyl widgets"), `--color`, `--log-level`, `--log-flush-level`, `--log-max-file-size`, `--debug-assert-break`, `--style`, positional files loaded into decks — [cmdlineargs.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/util/cmdlineargs.cpp)
- `--start-autodj` added and mixxx.log limited to 100 MB (2.5); `--rescan-library` added (2.6, #13661) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- "Allow to enable MIDI Through Port in non-developer sessions [#13909]" (2.6) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- OSC: wiki "Osc Backend" page is a 2014 proposal (`/Control/[Group]/[Key]`), last edited 2014-05-23, no implementation status — [Osc Backend wiki](https://github.com/mixxxdj/mixxx/wiki/Osc-Backend); a 2008 Launchpad bug "Parameter access via OSC" — [LP #319386](https://bugs.launchpad.net/bugs/319386); a Discourse "OSC Control of Mixxx" thread exists (content not verified) — [t/32106](https://mixxx.discourse.group/t/osc-control-of-mixxx/32106)
- LateNightMini skin for small touch displays (≥800x480) used in a Pi standalone build — [ghztomash/StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx), [ghztomash/LateNightMini](https://github.com/ghztomash/LateNightMini)
- The FLX10 relay daemon demonstrates an external process talking to Mixxx via a virtual ALSA MIDI port and private SysEx both ways — [MIXXX-FLX10 HID README](https://github.com/Loui1979/MIXXX-FLX10/blob/main/HID/README.md)

### Inferences
- For a custom product UI (e.g. a separate touchscreen app), the cleanest integration without forking is a virtual MIDI port + a companion mapping JS that exports state via SysEx; otherwise fork Mixxx and add a network control proxy around ControlObjects. A kiosk mode = `--full-screen` + minimal skin + autostart.

### Gaps
- No evidence found of a merged network/OSC/WebSocket API as of Sept 2026 (GitHub PR search unavailable, so a pending PR cannot be ruled out).

## 6. Library: database, analysis, external imports (rekordbox USB)

### Takeaway
Library is SQLite (`mixxxdb.sqlite` in settings dir) with BPM/key/beatgrid/waveform analysis; external read-only features for rekordbox, Serato, Traktor, iTunes. **The rekordbox feature reads rekordbox *USB/SD export* databases (the PIONEER folder / PDB)** including playlists, beatgrids, hotcues, memory cues and loops — directly relevant to a CDJ-style USB workflow.

### Cited Findings
- "To read Rekordbox databases for CDJ/XDJ players on USB or SD devices, the database has to be exported to a USB or SD device with a FAT or HFS file system using the Rekordbox Export mode." Imports folders, playlists, beatgrids, hotcues, memory cues, loops (hotcues→hotcues; first memory cue→main cue; first loop→loop; others appended as hotcues). Not supported: databases moved via rekordbox Preferences > Advanced > Database management — [Manual 2.6: Library](https://manual.mixxx.org/2.6/en/chapters/library.html)
- Serato: reads libraries from local and USB drives; imports hot cues, saved loops, track color, beatgrid from tags; not waveforms/gain/Flips; not Ogg Vorbis — [Manual 2.6: Library](https://manual.mixxx.org/2.6/en/chapters/library.html)
- Traktor and iTunes/Music via collection XML — [Manual 2.6: Library](https://manual.mixxx.org/2.6/en/chapters/library.html)
- Track metadata stored in `mixxxdb.sqlite` in the settings directory — [Manual 2.6: Library](https://manual.mixxx.org/2.6/en/chapters/library.html)
- Rekordbox fixes: 2.4.0 "Save all loops and correct AAC timing offset", "Fix missing playlists due to invalid child ID", "Fix unhandled exception when parsing corrupt PDB files"; 2.5.2 "byte order in hotcue comments imported from rekordbox"; 2.5.4 "Fix possible crash and other issues with Rekordbox USB", Traktor/Rekordbox importer fixes; 2.5.7 (unreleased) "Rekordbox: detect databases in hidden .PIONEER directory [#16895]" — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [PR #16895](https://github.com/mixxxdj/mixxx/pull/16895)
- Community custom 2.7 build adds "Rekordbox library waveform overviews", "Rekordbox library cover art", highlighting loaded/played tracks, jog fixes — [ghztomash/StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx), [ghztomash/mixxx](https://github.com/ghztomash/mixxx)
- 2.6 adds stem analyser support (#13106) and GSoC 2026 Chromaprint-based track identification work — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [mixxx.org/news](https://mixxx.org/news/)

### Inferences
- Upstream Mixxx does not use rekordbox waveforms (overview waveforms only in the community fork), so tracks from a USB still need Mixxx analysis on first load — a CPU/time cost on a Pi 5.

### Gaps
- Whether Mixxx reads rekordbox 6/7 "Device Library Plus" (`exportLibrary.db`, encrypted) exports vs only legacy `export.pdb` — not verified.
- Full mixxxdb.sqlite schema not retrieved (source: `res/schema.xml` in repo).

## 7. ARM/Linux/Raspberry Pi, GL/GLES, Wayland, Qt

### Takeaway
No official Linux ARM64 binaries from mixxx.org; on Pi, Mixxx comes from **Debian/Raspberry Pi OS packages (trixie = 2.5.0; forky/sid = 2.5.6)** or self-built. Mixxx 2.6 added GLES paths (QGLES2, GLES for controller screens) and disables textured waveforms on GLES. A Pi 5 + FLX4 standalone setup is publicly documented as working.

### Cited Findings
- Download page lists Linux via Ubuntu PPA, Fedora RPM Fusion, Arch, Flatpak; ARM64 only for Windows (2.6 beta/2.7 alpha) and macOS Apple Silicon; no Linux aarch64 build listed — [mixxx.org/download](https://mixxx.org/download/)
- Debian package versions: trixie 2.5.0+dfsg-3; forky/sid 2.5.6+dfsg-2; bookworm 2.3.3 — [sources.debian.org/src/mixxx](https://sources.debian.org/src/mixxx/)
- StandaloneMixxx: tested on "Raspberry Pi 5 and Pi 4B with 4 GB RAM", Raspberry Pi OS Desktop (Debian 13 Trixie), Pimoroni HyperPixel 4.0 touch display, DDJ-FLX4 and DDJ-FLX2; installs Mixxx from Raspberry Pi OS packages or a custom 2.7 .deb; sets real-time limits (`@audio - rtprio 95`, `memlock unlimited`, `nice -19`); launcher starts Mixxx when a `DDJFLX` audio device is detected; building Mixxx on the Pi "can take a long time", ≥4 GB RAM recommended — [ghztomash/StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx)
- Alternative preconfigured image mixxx-pi-gen uses Sway (Wayland) and Mixxx 2.4 — [fayaaz/mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen), [StandaloneMixxx README](https://github.com/ghztomash/StandaloneMixxx)
- Older official guest article on Mixxx + Raspberry Pi (2020-08-22; old) — [mixxx.org news](https://mixxx.org/news/2020-08-22-portable-mixxx-setup/)
- GLES: "Add QGLES2 option for UNIX [#14489]", "Don't set GL_BGRA if QT_OPENGL_ES_2 [#14488]", "Disable textured waveforms when using OpenGL ES [#13381]", "ControllerRenderingEngine: Patch out unavailable APIs when using GL ES [#13382]", "add OpenGL ES for controller screen rendering [#15566]" (all 2.6) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Wayland: "Set app_id to fix Mixxx window icon on Wayland [#12635]" (2.4) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md); GSoC 2026 PipeWire support project — [mixxx.org/news](https://mixxx.org/news/)
- Qt: Qt6 from 2.5; Qt5 dropped in 2.6; build supports Qt 6.10 (2.5.4) — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Target support 2.5.7: Ubuntu 26.10 support, Arch build-env script, Flatpak fixes — [CHANGELOG.md](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)

### Inferences
- Pi 5's VideoCore VII provides OpenGL ES 3.1 / desktop GL 3.1 via Mesa v3d; Mixxx 2.6+ built with the QGLES2 option is the safer target (training knowledge, unverified here). Expect to self-build 2.6/2.7 for arm64 (hours on-device; better cross-compile or CI).
- Latency/xrun performance numbers for Pi 5 were not found from a primary source; the StandaloneMixxx project is the best existence proof.

### Gaps
- No quantitative Pi 5 benchmarks (CPU %, latency, waveform FPS) found. Known Wayland-vs-X11 issues on Pi for Mixxx not verified beyond the above.

## 8. Licensing

### Takeaway
Mixxx is GPLv2-or-later; a derived distribution (image with modified Mixxx, bundled mappings/skins) must provide corresponding source for Mixxx and modifications under GPL-compatible terms.

### Cited Findings
- "Source code is available under GPLv2+ on GitHub"; Mixxx is "completely free", no paid pro version — [mixxx.org/download](https://mixxx.org/download/)
- Mixxx e.V. nonprofit formed (2026-07-02) — [mixxx.org/news](https://mixxx.org/news/)

### Inferences
- Shipping a modified Mixxx binary in a hardware product requires offering source (GPL §3) for the Mixxx fork; mappings JS/XML distributed with Mixxx are generally treated as part of the program (mapping files in-tree carry GPL). An out-of-process daemon (e.g. FLX10 screen relay) communicating over MIDI is arguably a separate work and can be licensed separately, but vendored Veezuhz code carries its own license (unverified). Pioneer-supplied protocol captures (e.g. `rb_init_sequence.json` from rekordbox) may raise separate IP questions.
- Using "Pioneer"/"rekordbox" trademarks in product branding is outside GPL and needs separate care.

### Gaps
- License of Veezuhz and Loui1979 FLX10 repos and of ghztomash FLX-Mixxx not checked.
- Qt licensing (LGPLv3 for Qt6 modules) implications for an embedded device (e.g. user-replaceability) not researched here.
