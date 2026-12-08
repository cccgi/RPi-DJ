# Open-source alternatives, library/format tooling, analysis and UI layers for an RPi 5 standalone DJ unit (DDJ-FLX10/FLX4 + touchscreen)

Method note: The GitHub REST API was blocked in this session, so **star counts could not be verified** for most repos. For last-commit dates and licenses I made shallow `git clone`s of every repo on 2026-09-23 and read `git log -1` and the LICENSE/COPYING file directly. Those dates and licenses are first-hand. Any description marked "(prior knowledge, not re-fetched)" comes from background knowledge and was not re-checked this session.

Verified repo metadata table (last commit = HEAD of default branch, checked 2026-09-23):

| Project | URL | Last commit | License (from file) | Language / role |
|---|---|---|---|---|
| Mixxx | https://github.com/mixxxdj/mixxx | 2026-09-22 | GPL-2.0+ (COPYING/LICENSE) | C++/Qt DJ engine |
| xwax | https://github.com/xwax/xwax | 2026-05-03 | GPL | C, timecode-vinyl DJ |
| Giada | https://github.com/monocasual/giada | 2026-09-22 | GPL | C++ loop machine |
| OpenDJ (s4turns) | https://github.com/s4turns/opendj | 2026-09-19 | GPLv3 | C++/JUCE DJ app |
| libdjinterop | https://github.com/xsco/libdjinterop | 2026-09-21 | LGPL | C++, Engine DJ DB |
| crate-digger | https://github.com/Deep-Symmetry/crate-digger | 2026-09-11 | EPL-2.0 | Java, rekordbox export |
| rekordcrate | https://github.com/holzhaus/rekordcrate | 2026-09-06 | MPL-2.0 | Rust, rekordbox export |
| pyrekordbox | https://github.com/dylanljones/pyrekordbox | 2025-12-24 (PyPI 0.4.4, uploaded 2025-08-17) | MIT | Python |
| rekordbox-pdb (fragmede) | https://github.com/fragmede/rekordbox-pdb | 2026-07-05 | MIT | Python, pdb read AND write |
| Kaitai struct formats | https://github.com/kaitai-io/kaitai_struct_formats | 2026-09-22 | (no top-level license file found) | .ksy specs |
| beat-link | https://github.com/Deep-Symmetry/beat-link | 2026-06-21 | EPL-2.0 | Java, Pro DJ Link |
| beat-link-trigger | https://github.com/Deep-Symmetry/beat-link-trigger | 2026-08-26 | EPL-2.0 | Clojure/Java app |
| dysentery | https://github.com/Deep-Symmetry/dysentery | 2026-08-02 | EPL | protocol analysis |
| prolink-connect | https://github.com/EvanPurkhiser/prolink-connect | 2026-09-18 | MIT | TypeScript, Pro DJ Link |
| python-prodj-link | https://github.com/flesniak/python-prodj-link | 2025-05-11 | Apache-2.0 | Python, Pro DJ Link |
| serato-tags | https://github.com/Holzhaus/serato-tags | 2020-08-20 | MIT | Python, Serato GEOB docs |
| libKeyFinder (Mixxx fork) | https://github.com/mixxxdj/libkeyfinder | 2024-07-09 | GPL | C++ key detection |
| Rubber Band | https://github.com/breakfastquay/rubberband | 2025-02-27 | GPL (commercial licence also sold) | C++ time-stretch |
| Essentia | https://github.com/MTG/essentia | 2026-09-21 | AGPL-3.0 | C++/Python MIR |
| aubio | https://github.com/aubio/aubio | 2026-04-10 | GPL | C onset/beat/pitch |
| madmom | https://github.com/CPJKU/madmom | 2024-08-25 | BSD-style (code) | Python/NumPy MIR |
| Demucs (adefossez fork, maintained) | https://github.com/adefossez/demucs | 2026-08-31 | MIT | PyTorch stems |
| Demucs (facebookresearch, original) | https://github.com/facebookresearch/demucs | 2023-11-16 | MIT | archived-style, inactive |
| demucs-onnx (StemSplit) | https://github.com/StemSplit/demucs-onnx | 2026-05-22 | MIT | ONNX export of htdemucs_ft |
| Spleeter | https://github.com/deezer/spleeter | 2026-06-18 | MIT | TensorFlow stems |
| flutter-pi | https://github.com/ardera/flutter-pi | 2026-09-17 | MIT | Flutter embedder for Pi |
| Slint | https://github.com/slint-ui/slint | 2026-09-23 | GPLv3 / royalty-free / commercial (tri-license) | Rust UI toolkit |
| LVGL | https://github.com/lvgl/lvgl | 2026-09-23 | MIT | C embedded GUI |
| PiFlex | https://github.com/xsploit/PiFlex | 2026-09-06 | GPL-2.0+ | Pi 5 OS image (Mixxx-derived "BiteDJ") |
| mixxx-touchqml-skin | https://github.com/schmic/mixxx-touchqml-skin | 2026-09-22 | GPL-2.0+ | QML touch skin |
| StandaloneMixxx | https://github.com/ghztomash/StandaloneMixxx | 2026-08-15 | (no license file) | Pi guide |
| pi-dj | https://github.com/bvobart/pi-dj | 2024-05-05 | (no license file) | Pi 4 OS |
| mixxx-pi-config | https://github.com/EmperorJack/mixxx-pi-config | 2023-01-07 | (no license file) | Pi config |
| mixxx_osc (me9umiii) | https://github.com/me9umiii/mixxx_osc | 2024-02-01 (last commit: "Delete osc directory") | not checked | OSC fork, abandoned |

---

## 1. DJ engines: alternatives and complements to Mixxx, plus Pi/touch Mixxx projects

### Takeaway
Mixxx is the only mature, actively developed open-source DJ engine that covers controller mapping, a library, rekordbox USB import, keylock, stems and a QML UI path, so it is the clear base. The alternatives are niche (xwax: timecode vinyl only; Giada: loop machine; OpenDJ: early JUCE app) or are Mixxx-based Pi distributions. One important gap: **Mixxx main has no DDJ-FLX10 mapping**, only FLX4.

### Cited Findings
- Mixxx is very active. The last commit on main was 2026-09-22. Main already carries a `2.7-alpha` tag, and `2.6-alpha` and `2.6-beta` tags exist. The newest stable tag is 2.5.6, and the CHANGELOG lists 2.6.0 as "(Unreleased)". 2.5.6 was released 2026-03-25 and 2.5.4 on 2025-12-14. — [mixxx CHANGELOG (main)](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md), [mixxx repo](https://github.com/mixxxdj/mixxx)
- The Mixxx 2.6 changelog adds: STEM file support (NI .stem.mp4) with stem controls, waveforms, analyser support and quick effects (#13044, #13106, #13123), "Multithreaded Rubberband", Engine DJ playlist export (#14741), "Pioneer DDJ-FLX4: support for stems" (#15528), FLX4 Key Shift (#15674), "Add screen renderer to support controllers with a screen", OpenGL ES for controller screen rendering (#15566), and "Allow to enable MIDI Through Port in non-developer sessions" (#13909). — [mixxx CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- Mixxx `res/controllers/` on main contains Pioneer DDJ-200, DDJ-400, DDJ-FLX4, DDJ-SB/SB2/SB3 and DDJ-SX mappings. **There is no DDJ-FLX10 or DDJ-FLX6 mapping** (checked by listing the tree). — [mixxx res/controllers](https://github.com/mixxxdj/mixxx/tree/main/res/controllers)
- Mixxx vendors xwax's timecode code: `lib/xwax/` exists in the Mixxx tree. — [mixxx lib/xwax](https://github.com/mixxxdj/mixxx/tree/main/lib/xwax)
- xwax is GPL with its last commit on 2026-05-03. (Prior knowledge, not re-fetched: it is a minimal Linux timecode-vinyl DJ program with no MIDI controller mapping, no library beyond a crate scan, and no keylock or effects.) — [xwax](https://github.com/xwax/xwax)
- Giada is GPL with its last commit on 2026-09-22. (Prior knowledge: it is a loop machine / live sampler, not a two-deck DJ engine.) — [Giada](https://github.com/monocasual/giada)
- OpenDJ (s4turns) is "Free and open source DJ software, built in C++ with JUCE". Its status is "early development, but it mixes". It has four decks, waveforms, beat grids, BPM/key detection, sync, key lock, "stem separation with a knob per stem", hot cues, a sampler, and Roland DJ-202 as its reference controller with JSON mappings. It is GPLv3 with its last commit on 2026-09-19. — [s4turns/opendj](https://github.com/s4turns/opendj)
- PiFlex is a "custom, performance-focused Raspberry Pi 5 OS image for standalone DJ hardware, with BiteDJ, FLX6 control, Rekordbox USB support". It is built on "Team Deckshark's BiteDJ and Mixxx audio engine" and is GPL-2.0+. Its target is a Pi 5 (4 GB) with the official Touch Display 2 (10-inch, 1920x1200). It advertises a touch UI with two-deck layouts, an on-screen keyboard and large touch targets. Its rekordbox USB support covers "DAT beatgrids", "EXT-preferred cues/loops" and "PWV6/PWV7 three-band overview and scrolling waveforms from .2EX". It has 1 star and its last commit was 2026-09-06. — [xsploit/PiFlex](https://github.com/xsploit/PiFlex)
- DJPI is a **commercial** Mixxx-on-Pi image: Mini €39.90, Full €79.90, with 1 year of updates. It supports Pi 4/5 and plug-and-play DDJ-FLX4/FLX6, and the Full edition adds headless control from iPad/phone/VNC plus a web portal. The page does not mention rekordbox import. — [djpi.app](https://djpi.app/)
- Other community Mixxx-on-Pi projects: ghztomash/StandaloneMixxx (guide, last commit 2026-08-15), bvobart/pi-dj ("OS to turn your Raspberry Pi 4 into a standalone, portable DJ controller", last commit 2024-05-05), EmperorJack/mixxx-pi-config (last commit 2023-01-07), and the DJ TechTools DDJ-400 + Pi article (2020). — [StandaloneMixxx](https://github.com/ghztomash/StandaloneMixxx), [pi-dj](https://github.com/bvobart/pi-dj), [mixxx-pi-config](https://github.com/EmperorJack/mixxx-pi-config), [DJ TechTools](https://djtechtools.com/2020/11/05/building-a-standalone-ddj-400-with-a-raspberry-pi-and-mixxx/), [Mixxx news 2020](https://mixxx.org/news/2020-08-22-portable-mixxx-setup/)
- guillain/DJ-MIDI-Studio is another active project (last commit 2026-09-21) that added rekordbox export.pdb read support in PR #140. — [DJ-MIDI-Studio PR #140](https://github.com/guillain/DJ-MIDI-Studio/pull/140)

### Inferences
- The build should be Mixxx 2.6/2.7 as the engine. PiFlex/BiteDJ is the closest existing prior art (Pi 5 + touch display + rekordbox USB + Pioneer FLX6). It is worth studying or forking, but it has one maintainer and 1 star, so treat it as a code reference, not a dependency.
- The FLX10 needs a new mapping. The FLX4 script (`Pioneer-DDJ-FLX4-script.js`) is the nearest starting point, and PiFlex's FLX6 mapping may be a second reference. FLX10-specific features (jog displays, stems pads, DVS) will need USB/MIDI reverse-engineering.
- No Rust DJ engine of any maturity was found. A search surfaced only unrelated Rust audio players.

### Gaps
- Star counts: the GitHub API was unavailable, so they are unverified except PiFlex (1) and touchqml-skin (1) from page fetches.
- Whether the FLX10 exposes all controls as class-compliant MIDI, and whether its audio interface works with Linux ALSA as a class-compliant USB audio device, was not researched here.
- BiteDJ ("Team Deckshark") upstream repo was not located or verified.
- Reddit, Hackaday and Mixxx forum threads were not fetched. mixxx.discourse.group blocks automated fetch (robots.txt).

---

## 2. Rekordbox compatibility (USB export.pdb/ANLZ, master.db, OneLibrary, writing back)

### Takeaway
Reading legacy rekordbox USB exports (export.pdb + ANLZ) is well solved in Java, Rust, Python and inside Mixxx itself. Mixxx imports metadata, playlists, beatgrids, hot cues, memory cues/loops, colors and comments, but not rekordbox waveforms. The emerging risk is **OneLibrary / Device Library Plus (`exportLibrary.db`, SQLCipher)**, which Mixxx and libdjinterop do not yet read. Writing CDJ-compatible USBs is now possible via a young MIT Python library.

### Cited Findings
- **How Mixxx finds rekordbox USBs.** Mixxx's `src/library/rekordbox/rekordboxfeature.cpp` (1647 lines) looks for `PIONEER/rekordbox/export.pdb` (FAT32/exFAT) or `.PIONEER/rekordbox/export.pdb` (HFS+). On Linux it scans devices under `/media`, `/media/$USER` and `/run/media/$USER` (`/Volumes` on macOS). — [rekordboxfeature.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/library/rekordbox/rekordboxfeature.cpp)
- **What Mixxx imports.** It builds tables of artist, title, album, genre, track number, comment, bitrate, BPM, key, rating, analyze_path and track color (8 rekordbox color IDs mapped to RGB). It also imports the playlist tree (folders + playlists). — [rekordboxfeature.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/library/rekordbox/rekordboxfeature.cpp)
- **What Mixxx reads from ANLZ files on track load:**
  - `SECTION_TAGS_BEAT_GRID`, converted to Mixxx Beats.
  - `SECTION_TAGS_CUES` (PCOB) and `SECTION_TAGS_CUES_2` (extended PCO2, with comments and colors).
  - Hot cues are imported as hot cues, or as loop cues when they have a loop.
  - The first chronological memory cue becomes the Mixxx main cue, with its label and color.
  - Remaining memory cues and loops are **appended as extra hot cues after the last rekordbox hot cue index**.
  - A grep found no import of PWAV/PWV waveform sections, so Mixxx re-analyses waveforms itself.
  - [rekordboxfeature.cpp](https://github.com/mixxxdj/mixxx/blob/main/src/library/rekordbox/rekordboxfeature.cpp)
- **Mixxx parser origin and recent fixes.** The parser is generated from Kaitai specs vendored in `lib/rekordbox-metadata/rekordbox_pdb.ksy` and `rekordbox_anlz.ksy`, which derive from Deep Symmetry's work. The 2.5.x changelog lists "Rekordbox: detect databases in hidden .PIONEER directory" and "Fix possible crash and other issues with Rekordbox USB". — [mixxx lib/rekordbox-metadata](https://github.com/mixxxdj/mixxx/tree/main/lib/rekordbox-metadata), [CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- rekordcrate (Rust, MPL-2.0) parses `export.pdb`, ANLZ `.DAT/.EXT/.2EX` and `*SETTING.DAT` files (DEVSETTING, DJMMYSETTING, MYSETTING, MYSETTING2). It credits Deep Symmetry and flesniak for the reverse engineering. Its last commit was 2026-09-06. — [rekordcrate](https://github.com/holzhaus/rekordcrate), [Deep Symmetry export analysis](https://djl-analysis.deepsymmetry.org/rekordbox-export-analysis/exports.html)
- crate-digger (Java, EPL-2.0) is Deep Symmetry's pdb/ANLZ parser. Its last commit was 2026-09-11. — [crate-digger](https://github.com/Deep-Symmetry/crate-digger)
- pyrekordbox (MIT, v0.4.4 on PyPI, last commit 2025-12-24) handles the SQLCipher-encrypted `master.db` via `sqlcipher3` and supports Device Library Plus. — [pyrekordbox](https://github.com/dylanljones/pyrekordbox), [PyPI](https://pypi.org/project/pyrekordbox/), [devicelib_plus doc](https://github.com/dylanljones/pyrekordbox/blob/master/docs/source/formats/devicelib_plus.md)
- rekordbox-pdb (fragmede, MIT, pure-stdlib Python 3.10+, last commit 2026-07-05) is "a small, dependency-free Python library to **read and write**" `export.pdb` and `exportExt.pdb` (My Tag). Its write path was "validated by opening edited sticks in rekordbox itself" and cross-checked against Kaitai/crate-digger. — [fragmede/rekordbox-pdb](https://github.com/fragmede/rekordbox-pdb)
- morizkraemer/fourfour contains a `pioneer-usb-writer` with DeviceSQL and ANLZ reference notes (last commit 2026-06-05). Its maturity was not assessed. — [fourfour PIONEER.md](https://github.com/morizkraemer/fourfour/blob/master/pioneer-usb-writer/reference-code/PIONEER.md)
- **OneLibrary / Device Library Plus.** Per a community gist, OneLibrary (formerly "Device Library Plus") `exportLibrary.db` is the successor to `export.pdb`. It was introduced around rekordbox 6.8+ and expanded in 7.x, is read by newer CDJs (e.g. CDJ-3000), and has been adopted by Algoriddim and Native Instruments. It is SQLCipher-encrypted, but the key is reportedly the same for all devices and is publicly known.
  - Support status, per the same gist: pyrekordbox supports it; "onelibrary-connect" (TS) supports it; Mixxx issue #15556 is an open feature request; libdjinterop issue #177 is an open request.
  - This is a secondary/community source (gist), not verified against the issues themselves.
  - [0xdevalias gist](https://gist.github.com/0xdevalias/b803476793b56f7c45e6361799168eb0)

### Inferences
- **Plan A:** use Mixxx's built-in rekordbox feature for USBs exported with the legacy Device Library.
- **Hot cue numbering:** Mixxx turns memory cues into hot cues past the rekordbox ones, so FLX10 pad mapping may see more hot cues than a CDJ would show.
- **Waveforms:** rekordbox waveforms/colors are not reused, so Mixxx must analyse waveforms on first load. On a Pi 5, batch pre-analysis is advisable.
- **OneLibrary-only exports:** if a user's USB was exported only as OneLibrary (a newer rekordbox setting), Mixxx will not see it. A companion importer built on pyrekordbox could bridge the gap by converting to Mixxx's library or to a Mixxx-readable form.
- **Writing back:** CDJ-compatible USB write-back is feasible through fragmede/rekordbox-pdb for the pdb. ANLZ writing (beatgrid/cues/waveforms) would also be needed for a full CDJ experience, and no mature ANLZ writer was verified.

### Gaps
- Mixxx issue #15556 and libdjinterop #177 were not opened directly.
- It is unknown which rekordbox 7 export settings produce legacy pdb versus OneLibrary only.
- The ANLZ writer landscape was not verified.
- It was not checked whether Mixxx imports rekordbox key/BPM into its own library, or keeps it only in the external-library view.

---

## 3. Other library ecosystems (Serato, Engine DJ, Traktor, iTunes)

### Takeaway
Mixxx already reads Serato, Traktor, iTunes, Rhythmbox and Banshee libraries, and can export to Engine DJ via libdjinterop. No extra library layer is needed for these.

### Cited Findings
- The Mixxx source tree has `src/library/serato/`, `traktor/`, `itunes/`, `rhythmbox/`, `banshee/`, `rekordbox/` and `export/engineprimeexportjob.*`. — [mixxx src/library](https://github.com/mixxxdj/mixxx/tree/main/src/library)
- The 2.6 changelog adds "Engine DJ: add support for playlists export" (#14741). The 2.5.x changelog includes "Traktor feature: fixes to Traktor and Rekordbox collection importer". — [CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- libdjinterop (LGPL, last commit 2026-09-21) "currently supports only the Engine Library format". It covers Engine DJ OS 1.0.3–4.3.3 and Engine DJ Desktop 1.0.1–4.3.0. — [libdjinterop](https://github.com/xsco/libdjinterop)
- Holzhaus/serato-tags documents Serato GEOB tag formats. It is MIT and the last commit was 2020-08-20, so it is dormant. — [serato-tags](https://github.com/Holzhaus/serato-tags)

### Inferences
- An FLX10 user who is a rekordbox user gains little from Serato/Engine support. Engine export is a nice-to-have for sharing with Denon gear.

### Gaps
- Mixxx does not read Serato cues from GEOB tags on scanned files in this research. That was not verified in source.

---

## 4. Pro DJ Link (beat-link, prolink-connect, python-prodj-link)

### Takeaway
Mature libraries exist in Java (beat-link, EPL-2.0), TypeScript (prolink-connect, MIT) and Python (python-prodj-link, Apache-2.0) to join a Pro DJ Link network as a virtual CDJ, receive beat/tempo and pull metadata from CDJs. This is **optional scope**: useful only if the Pi unit must sync with club CDJs or feed lighting/visuals. It is not needed for a standalone controller.

### Cited Findings
- beat-link: EPL-2.0, last commit 2026-06-21. beat-link-trigger: EPL-2.0, last commit 2026-08-26. dysentery (protocol analysis): last commit 2026-08-02. — [beat-link](https://github.com/Deep-Symmetry/beat-link), [beat-link-trigger](https://github.com/Deep-Symmetry/beat-link-trigger), [dysentery](https://github.com/Deep-Symmetry/dysentery)
- prolink-connect: TypeScript, MIT, last commit 2026-09-18. — [prolink-connect](https://github.com/EvanPurkhiser/prolink-connect)
- python-prodj-link: Apache-2.0, last commit 2025-05-11. — [python-prodj-link](https://github.com/flesniak/python-prodj-link)
- Protocol documentation lives at Deep Symmetry's DJ Link analysis site. — [djl-analysis.deepsymmetry.org](https://djl-analysis.deepsymmetry.org/rekordbox-export-analysis/exports.html)

### Inferences
- Making the Pi appear as a *player* that CDJs can sync to (beat-master) would require custom work beyond these libraries, which mainly observe or act as a virtual CDJ for metadata. Treat this as out of scope for v1.

### Gaps
- There is no known Mixxx integration of Pro DJ Link. Mixxx 2.6 notes do not mention it.

---

## 5. Analysis and stems on ARM (Pi 5)

### Takeaway
Mixxx's built-in analysers (Queen Mary beats, libKeyFinder, Rubber Band/SoundTouch keylock) are what matter and run in-process. Mixxx 2.6 plays pre-separated NI STEM files but does not yet separate stems itself. Demucs-to-ONNX work (GSoC 2025) makes on-device separation plausible **only as offline pre-processing**: about 21 s per 1 min of audio on a desktop CPU implies several minutes per track on a Pi 5.

### Cited Findings
- Mixxx 2.6 adds STEM file playback/analysis/quick-FX and "Multithreaded Rubberband". — [CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- In GSoC 2025, Demucs v4 (HT) was exported to self-contained ONNX by rewriting STFT/ISTFT to real tensors.
  - C++ ONNX Runtime on CPU was 17.94% faster than PyTorch: 21.24 s vs 25.89 s per 1 minute of audio.
  - SI-SDR stayed within 0.1 dB.
  - Integration into Mixxx is "in development" with an EPIC, and no ARM/Pi mention.
  - The CPU used for the benchmark was not stated in the summary.
  - [Mixxx news, 2025-10-27](https://mixxx.org/news/2025-10-27-gsoc2025-demucs-to-onnx-dhunstack/)
- StemSplit/demucs-onnx (MIT, last commit 2026-05-22) provides a "working ONNX export + inference for HT-Demucs FT". — [demucs-onnx](https://github.com/StemSplit/demucs-onnx)
- Demucs: the maintained fork adefossez/demucs is MIT with its last commit on 2026-08-31. The original facebookresearch/demucs last committed on 2023-11-16. Spleeter is MIT with its last commit on 2026-06-18. — [adefossez/demucs](https://github.com/adefossez/demucs), [facebookresearch/demucs](https://github.com/facebookresearch/demucs), [spleeter](https://github.com/deezer/spleeter)
- Licenses and activity of the analysis libraries:
  - libKeyFinder (Mixxx fork): GPL, last commit 2024-07-09.
  - Rubber Band: GPL, last commit 2025-02-27.
  - Essentia: **AGPL-3.0**, last commit 2026-09-21.
  - aubio: GPL, last commit 2026-04-10.
  - madmom: BSD-style, last commit 2024-08-25, so low activity.
  - [libkeyfinder](https://github.com/mixxxdj/libkeyfinder), [rubberband](https://github.com/breakfastquay/rubberband), [essentia](https://github.com/MTG/essentia), [aubio](https://github.com/aubio/aubio), [madmom](https://github.com/CPJKU/madmom)
- OpenDJ (JUCE) claims built-in "stem separation with a knob per stem". Its implementation and ARM performance were not verified. — [opendj](https://github.com/s4turns/opendj)

### Inferences
- **Stems:** pre-separate on a desktop, or overnight on the Pi via ONNX Runtime aarch64, into NI .stem.mp4 files that Mixxx 2.6 can load. Live separation on a Pi 5 is not realistic with HT-Demucs. My extrapolation, unmeasured: Pi 5 Cortex-A76 cores are several times slower than a desktop x86 CPU.
- **Essentia licensing:** Essentia's AGPL matters if the analysis runs as a network service. Otherwise, Mixxx's own analysers are sufficient.

### Gaps
- No measured Demucs/ONNX timings on a Pi 5 were found.
- Mixxx analysis time per track on a Pi 5 is unmeasured.
- Whether Rubber Band R3 ("finer") keylock is real-time capable on a Pi 5 for 2–4 decks was not tested.

---

## 6. Touch UI and remote-control options (QML, touch skins, OSC/HTTP/MIDI bridges)

### Takeaway
Mixxx's own path is the QML UI: `res/qml/` plus the `LateNightQML` skin, enabled with a QML build flag. There is an experimental community touch-first QML skin (schmic/mixxx-touchqml-skin). **Mixxx has no merged OSC, HTTP or WebSocket remote API.** OSC forks are abandoned. The practical bridges are MIDI (virtual/loopback ports, and MIDI Through is now non-dev in 2.6) plus a controller JS script, or building a companion UI in Flutter-pi / Slint / LVGL / Chromium kiosk that talks MIDI.

### Cited Findings
- **Mixxx QML/touch assets.** Mixxx main has `src/qml/*` (QmlApplication, config/beats/chain-preset models), `res/qml/*` (Deck, Hotcue, Library, StemKnob and so on) and the skin `res/skins/LateNightQML`. Legacy skins are Deere, LateNight, Shade and Tango. The 2.6 changelog also references QML=ON/OFF build flags and a controller screen renderer (used by the Traktor S4 MK3 screens in QML). — [mixxx res/qml](https://github.com/mixxxdj/mixxx/tree/main/res/qml), [CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- **schmic/mixxx-touchqml-skin.**
  - It is an "experimental touch-first QML skin" for two-deck landscape touchscreens from 1024x600 to 1920x1080.
  - It requires "a recent development build of Mixxx with Qt 6 and QML enabled".
  - Transport, mixer, extra pad modes and playlist navigation are unfinished.
  - It is GPL-2.0+ with 1 star and its last commit was 2026-09-22.
  - [mixxx-touchqml-skin](https://github.com/schmic/mixxx-touchqml-skin)
- **Older touch discussions.** The launchpad blueprint "Making mixxx embed and touch friendly", issue #7880 "skin designed for touch screens", and forum "Skin for small screens (WIP)" all exist. The 2.5.x changelog includes "Touchscreen on Windows 11: disable touch -> mouse event translation". — [blueprint](https://blueprints.launchpad.net/mixxx/+spec/mixxx-embed-touch), [issue #7880](https://github.com/mixxxdj/mixxx/issues/7880), [Mixxx wiki: touch](https://github.com/mixxxdj/mixxx/wiki/touch), [forum](https://mixxx.discourse.group/t/skin-for-small-screens-wip/19607)
- **OSC: nothing merged.** A grep of the Mixxx main source tree finds no OSC backend, and the 2.6/2.7 changelog has no OSC entry. Mixxx wiki pages "Osc Backend" and "Osc Client" exist as design/proposal pages. The me9umiii/mixxx_osc fork's last commit (2024-02-01) is "Delete osc directory". — [Osc Backend wiki](https://github.com/mixxxdj/mixxx/wiki/Osc-Backend), [Osc Client wiki](https://github.com/mixxxdj/mixxx/wiki/Osc-Client), [mixxx_osc](https://github.com/me9umiii/mixxx_osc), [forum: OSC Control of Mixxx](https://mixxx.discourse.group/t/osc-control-of-mixxx/32106) (content not fetched: robots.txt)
- **MIDI Through.** Mixxx 2.6 lets the MIDI Through port be enabled in non-developer sessions (#13909). This is useful for a MIDI-loopback bridge from a companion UI. — [CHANGELOG](https://github.com/mixxxdj/mixxx/blob/main/CHANGELOG.md)
- **DJPI's approach.** DJPI's "Full" edition offers wireless control from iPad/phone plus a web portal on top of Mixxx. It is proprietary, and its mechanism was not disclosed. — [djpi.app](https://djpi.app/)
- **UI toolkits:**
  - flutter-pi: MIT, last commit 2026-09-17.
  - Slint: tri-licensed (GPLv3 / royalty-free / commercial); the royalty-free licence "permits use in proprietary desktop, m[obile/web]"; last commit 2026-09-23.
  - LVGL: MIT, last commit 2026-09-23.
  - [flutter-pi](https://github.com/ardera/flutter-pi), [Slint](https://github.com/slint-ui/slint), [LVGL](https://github.com/lvgl/lvgl)

### Inferences
- **Lowest-risk UI:** Mixxx QML (LateNightQML or a fork of the touchqml skin) on a Qt 6 build with QML=ON. Everything stays in-process with full access to Mixxx controls (COs).
- **If a separate UI process is preferred:** the pragmatic bridge is a virtual ALSA MIDI port plus a Mixxx controller script mapping MIDI to COs, bidirectional for feedback. This works because Mixxx has no network API. The alternative is patching an OSC/WebSocket backend into a Mixxx fork, which has maintenance cost.
- **Embedded toolkits:** LVGL and Slint suit a secondary status display, not a library browser. Flutter-pi or Chromium kiosk give the richest touch library UI but duplicate what QML already provides.

### Gaps
- Whether LateNightQML is feature-complete and stable on Mixxx 2.6 release builds for daily use was not verified.
- Qt 6 QML performance on Pi 5 (V3D, OpenGL ES) with 2–4 scrolling waveforms is unmeasured.
- The contents of the "OSC Control of Mixxx" forum thread and any open OSC PRs on GitHub could not be fetched.
