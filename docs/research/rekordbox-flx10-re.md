# rekordbox ↔ DDJ-FLX10: what rekordbox actually sends (static analysis)

Source: the user's own copy of `rekordbox.app` (macOS, universal x86_64+arm64), studied 2026-12-09 to make
our own hardware work. The main binary is **not stripped**: the C++ class and method names are intact, so the
arm64 slice was read with `lief` (symbols) and `capstone` (disassembly). We only read it; we redistribute
none of it. Tools are in the session scratchpad (`rbtools/syms.py`, `dis.py`, `jt.py`). Re-create them from
this doc if needed: pip `lief capstone`, parse the ARM64 slice, name `bl` targets by symbol, resolve
`adrp+add` to C strings.

## 1. Files in the bundle

* `Contents/Resources/MidiMappings/DDJ-FLX10.midi.csv`: rekordbox's own MIDI map (567 rows). Columns:
  `name,function,type,input,deck1..4,output,deck1..4,option,comment`.
* `Contents/Resources/product.db` is encrypted (not used).
* Driver classes in `MacOS/rekordbox`: `djplay::MidiMapDDJFLX10` (MIDI, FX panel SysEx),
  `djplay::HidMapDDJFLX10` (+ `HidMapDDJFLX10Sub`, one per deck: jog screens),
  `djplay::ControllerDisplay2Builder::setFieldMapForDDJFLX10` (bit map of the jog state report).

## 2. MIDI facts from the CSV (confirmed against our own captures)

| what | MIDI | note |
|---|---|---|
| Beat FX ON/OFF **state** | `94 46` (RO) | matches our 0x46 finding; the 0x47 row is commented out |
| BEAT ◀ / ▶ | `94 4A` / `94 4B` | shift: AUTO BEAT `94 66`, TAP `94 6B` |
| FX select (14 types) | `94 20`..`94 2D` | LOWCUTECHO … MOBIUSTRI |
| FX CH select | `94 10..16` | CH1..4, MASTER, MIC, SAMPLER |
| FX level/depth | `B4 02` (hi-res) | |
| rekordbox FX1-1..3 state LEDs | out `94 4D/4E/4F` | |
| DECK select state | `9n 3C` (RO) | as we found; `92 72`/`93 72` rows are commented out |
| Dual-deck state | `96 7C` (1/3), `96 7D` (2/4) | RO |
| Loaded indicator (illumination) | out `9F 00..03` | per deck, "Trigger for Load illumination" |
| Loop state illumination | out `9F 04..07` | |
| **Auto standby setting** | `9F 45` (out) | rekordbox *sends* the unit its auto-standby setting: relevant to the sleep/wake issue |
| Demo mode / screen saver | `BF 44` (out) | |
| Jog display brightness | `BF 48` | ring brightness `BF 46`, OLED `BF 4A`, ring colour `BF 3E` |
| Parameters | `JogIndicatorInterval=12`, `MidiOutInterval=2` | ms timing hints |

There is **no MIDI row for the jog display layout**: no "jog mode" or view command.

## 3. Beat FX panel = Pioneer SysEx with TEXT (MidiMapDDJFLX10)

`onBeatFxChanged()` sends BeatInfo + BpmInfo; `onEffectsInfoChanged(0)` sends EffectsInfo. All share the
header `F0 00 40 05 00 00 04 01 00` (Pioneer ID 00 40 05) followed by a 2-byte message type:

| message | bytes | layout |
|---|---|---|
| **BeatInfo** | 18 | header + `00 0B` + 6 packed bytes (text, ≤5 chars) + `F7` |
| **BpmInfo** | 20 | header + `00 0C` + 6 nibbles of `round(bpm*100)` MSB first (all `0F` if 0) + `!bpmCalcMode` + `flag(+6)` + `F7` |
| **EffectsInfo** | 54 | header + `00 0A 00 28` + `00 26` + 38 packed bytes (first 8-bit "char" = unit index 0, then effect name ≤32 chars) + `F7` |

**Text packing:** LSB-first bit stream of 8-bit characters, cut into 7-bit bytes:
`v = Σ c[k] << 8k ; out[i] = (v >> 7i) & 0x7F`. (Derived from the two 7-entry jump tables in
`makeBeatInfo` / `makeEffectsInfo`; bit 7 of each char is dropped, harmless for ASCII.)

**Beat text** (from `DisplayDataManager::BeatFx`):
* percentage mode → `"%d%%"` (e.g. `50%` for REVERB);
* otherwise, when numerator and denominator are both non-zero: `"%+d"` if the effect is signed (Enigma Jet,
  Mobius) else `"%d"`, then `"/%u"` if the denominator ≠ 1. So: `1/16`, `3/4`, `1`, `16`, `+1/2`, `-4`.
* BeatFx struct: +0 on, +1 quantize, +2 bpmCalcMode, +3 timeLengthEnabled, +4 percentageEnabled, +5 signed,
  +8 int8 numerator, +9 uint8 denominator, +0xC bpm×100 (u32), +0x12 percentage.

Our BEAT ◀▶ never showed on the FLX-10's FX panel because we never sent BeatInfo. Fix = send these SysEx
messages whenever the effect, the beat or the BPM changes.

## 4. Jog screens = HID, rekordbox dialect (HidMapDDJFLX10Sub)

Per deck, rekordbox emits these HID reports (report-ID jump table in `Sub::outputUnit(…, int)`):

| ID | builder | content |
|---|---|---|
| `0x21` | ControllerDisplay2Builder | **deck state** (time, BPM, tempo, key, loop, cue, flags, MPL): replaces Serato's `0x27` |
| `0x2b` | AlbumArt2Builder | small artwork |
| `0x2c` | Waveform2Builder | whole (overview) waveform |
| `0x2d` | CuePoint2Builder | cue points |
| `0x2e` | DetailedWaveformBuilder | detailed (scrolling) waveform |
| `0x2f` | GridInformationBuilder | **beat grid** |
| `0x30` | (?) | |
| `0x33` | LargeAlbumArtBuilder | large artwork |
| `0x37` | ThreeBandWaveformBuilder | 3-band overview |
| `0x38` | ThreeBandDetailedWaveformBuilder | 3-band detailed |
| `0x39` | PadInformationBuilder | pad names/colours |
| `0x3b` / `0x3c` | VocalPositionFull / Enlarged | vocal position strip |
| `0x3e` | SeparationProgressBuilder | stem separation progress |
| `0x3d` | DMXDataBuilder (parent unit, global) | lighting |

**rekordbox never sends `0x27`, `0x35` or `0x36`**, which are the Serato reports our jogd uses. The firmware
speaks two dialects. The jog-screen layouts (dual waveform, per-jog views, SHIFT+PAGE) belong to the
rekordbox dialect: there is no host-side "layout" command in it. `setJogMode` only covers vinyl/CDJ mode
(2 bits).

### 0x21 deck-state field map (setFieldMapForDDJFLX10)

`setField(LedField id, byte, bit, width)`. The builder buffer is `[?, ?, 0x21, …]` and a field at "byte b"
lands in buffer[b+1]; packet-numbering vs our `p[]` still to be confirmed. Bits are MSB-first in a field.

| field | byte.bit | width | meaning (from the setter that uses it) |
|---|---|---|---|
| 0x4f | 2.5 | 1 | |
| 0x50 | 2.4 | 2 | |
| 0x22 / 0x23 | 2.1 / 2.0 | 1 | |
| 0x42 / 0x05 / 0x3e | 3.4 / 3.3 / 3.1 | 1 | 0x3e = OnAirIndicator |
| 0x4e | 4.7 | 1 | RotationSpeed == 45 |
| 0x08 | 4.6 | 3 | |
| 0x53 / 0x0a / 0x51 / 0x52 | 4.3 / 4.2 / 4.1 / 4.0 | 1 | |
| 0x0d | 5.7 | 1 | |
| 0x25 / 0x11 | 5.5 / 5.1 | 2 | |
| 0x27 | 6.1 | 2 | |
| 0x54 | 7.2 | 3 | |
| 0x55 | 8.7 | 1 | |
| 0x28 / 0x2a / 0x2b / 0x2c / 0x2d | 9.7 / 9.5 / 9.4 / 9.3 / 9.2 | 1 | play-status lamps (PlayStatus 0..3 sets 28/2a/2b/2d) |
| 0x1a | 10.6 | 7 | |
| 0x1b | 11 | 32 | **current time**: min(+sign 0x80), sec, ms LE16 (setCurrentTime) |
| 0x1c | 15 | 32 | **total time** (same format) |
| 0x56 / 0x1e / 0x1f | 19 / 21 / 23 | 16 | (BPM / tempo …) to name |
| 0x31 / 0x33 / 0x34 / 0x57 | 25 / 28 / 31 / 34 | 24 | loop in / loop out / cue / … times |
| 0x32 | 27.7 | 1 | |
| 0x38 / 0x58 | 43 / 45 | 16 | |
| 0x48 | 49.7 | 4 | |
| 0x59 / 0x37 | 51 / 55 | 24 | MPL times |
| 0x43 / 0x44 / 0x47 | 58 / 59 / 61 | 8 | key / key shift / … |
| 0x45 / 0x46 | 60.7 / 60.6 | 1 / 7 | |

### Report framing (all rekordbox jog reports)

Builder buffer = `[0x00 report id][deck byte][cmd][…]`, i.e. exactly our `b"\x00" + p` framing with `p[0]` = deck,
`p[1]` = cmd. **Report size is 64 bytes (65 with the report-ID byte)**, segment payload 58 bytes (constants
65/58 at 0x103886328). Serato's reports are 128 bytes.

### 0x2f grid (GridInformationBuilder): this is what draws the bars

* `p[2..3]` = segment number (1-based, LE16), `p[4..5]` = segment count (LE16), payload `p[6..63]` (58 bytes).
* Data stream = `count (LE16)` + entries; segment count = ceil((4*count + 2) / 58).
* **Entry = big-endian u32: `[beat-in-bar 1..4][24-bit position]`** (`GridInformation::set(uint8 beat, u32 pos)`).
  Position unit not yet proven: ms is likely (rekordbox's grid unit everywhere; 24 bits = 4.6 h).
* The 0x21 state also carries `setOffsetBeats((5 - firstEntry.beat) mod 4)`, sent right before the grid.
* Compare Serato 0x2f: `[type 03/04/00/02][LE24 pos @ 22050 Hz]`. That is a different encoding, so the "no bars"
  result on our Serato-style grid is no surprise.

### 0x2e detailed waveform (DetailedWaveformBuilder)

* `p[2..3]` seg (LE16), `p[4..5]` total (LE16); first segment starts with the entry count as LE32, then data.
* Entries = u16 in little-endian byte order (one per waveform column: rekordbox PWV5-style colour+height),
  capped at the builder's max (constructor argument). Total segments = ceil((2*n + 4) / 58).

### 0x2c whole (overview) waveform (Waveform2Builder)

* Exactly 600 columns (`WholeWaveData` 10 bytes each → 7 bytes on the wire = 4200 bytes, 73 segments max).
* `p[2]` seg (1 byte), `p[4]` total (1 byte); first payload byte `0x80` (`0xC0` = full-style colour waveform),
  then data. Wire entry: `[d2, d3, d6, d7, d0&0x3F, d4&0x3F, d8&7]` of the 10-byte WholeWaveData (colour bytes,
  two 6-bit heights, a 3-bit type), to be named.

### Dialect switch (from our own mapping + this analysis)

The keep-alive SysEx `F0 00 40 05 00 00 04 01 00 50 xx F7` names the host: `xx = 00` rekordbox (every 200 ms),
`xx = 31` Serato (~340 ms). `… 00 03 01 F7` enters HID screen mode (`03 00` leaves it). The "LATE" rekordbox
SysEx Veezuhz captured (GLOBAL_B / GLOBAL_C / MODE_CONFIG in our JS) are **just the FX-panel messages** of
section 3: BeatInfo "1", BpmInfo 120.00, EffectsInfo "LOW CUT ECHO". Our flxpanel.py output for the last two is
byte-identical to that capture (the JS copy of BeatInfo lost one `00`: 17 vs the binary's 18 bytes).

Still to do: name the rest of the 0x21 fields, decode WholeWaveData and the ThreeBand formats, then the hardware
experiment: keep-alive `50 00` + `03 01` + rekordbox-dialect reports. Does the unit then offer rekordbox's
SHIFT+PAGE layouts (dual waveform on both jogs) and draw bars?

## 5. Lighting mode (DMX) traffic and data

Static analysis of `rekordbox.app` (ARM64 slice), 2026-12-09. Nothing here was captured on the wire yet.

### 5.1 The FLX-10 is a DMX output for rekordbox Lighting mode

* rekordbox's lighting engine is `dmx::DMXBuilder` (thread `run`, `writeToUniverse`, Song / Macro / DMX-Direct
  modes, mood/bank/colour/strobe pads, venue, forced deck). It writes DMX universes to `LightingIOPlugin`
  outputs: Enttec / FTDI USB widgets (`DMXUSBWidget`, `FTD2XXInterface`), the RB-DMX1 (`HidMapRBDMX1`,
  `DeviceHidDMX`, authenticated HID), and **a plugin named `"DDJ"`** (`DDJDMXDevice`).
* `DMXBuilder::updateEnabledDmxIfDdj()` patches **universe 0 → output plugin "DDJ"** (`InputOutputMap::
  setOutputPatch(0, "DDJ", 0, false, 1)`) when the setting is on, and unpatches it (`line -1`) when off. It
  also logs an analytics event (category 0x10, name 0xC4).
* `DDJDMXDevice::outputDMX(vector<char>, bool)` posts the universe to the message thread, which ends in
  `DisplayDataManager::setDMXData(vector<char>)`. `HidMapDDJFLX10::onDMXDataChanged()` reads it back with
  `getDMXData(MemoryBlock&)`, then `DMXDataBuilder::setData()`, then `sendData(name, 0x3d)`.

### 5.2 HID report 0x3d (DMXDataBuilder)

* `setData` accepts **exactly 512 bytes** (one DMX universe) and ignores any other size.
* Constructor: report id `0x3d` at `+0x52`; report length 65 and segment payload 58 (the same constants
  0x103886328 as every other FLX-10 report). 512-byte buffer at `+0x460`.
* Segment count = `n = ceil(512 / 58) = 9`, then `(n & 0xFFFE) > 5 ? 5 : n`, so **5 segments**. Only the first
  289 DMX channels reach the unit. Whether that cap is deliberate (the FLX-10 has no DMX jack) or a fixture
  footprint limit is not provable statically.
* Wire format, same framing as the jog reports (`p[0]` = deck byte, 0 here):
  `p = [00][3d][seg 1..5 (LE16)][total 5 (LE16)][58 bytes]`.
  Segment 1 payload = `[00 = DMX start code][ch1 … ch57]`; segment k (k ≥ 2) = channels `58(k-1) … 58(k-1)+57`.
* Sent on every universe change (`onDMXDataChanged`, via `@SendDataHID`), not on a timer of its own.

**Relevance for RPi-DJ:** none for audio or mapping. The FLX-10 MIDI map has **no lighting controls** (no mood,
bank, strobe or colour pads): Lighting mode reaches the unit only as this 0x3d stream. If we ever drive DMX
fixtures from the Pi, a USB DMX widget (Enttec Open DMX / FTDI) is the straightforward route. Report 0x3d
could carry a 289-channel universe into the FLX-10, but nothing shows that the unit does anything with it.

### 5.3 LIGHTING_DB.zip: rekordbox's built-in light shows

One file, `macro.db3` (SQLite 3, 9.7 MB). It was read in place, read-only, and nothing was copied into the repo.

| table | rows | meaning |
|---|---|---|
| `macro_fixture` | 25 | virtual fixtures: Par Light 1-4, Bar Light 1-6, Moving Head 1-4, Strobe, Mirrorball Spot, Effect 1-2, Laser, plus "(Simple)" variants (type ids 1-9, 101-103) |
| `macro` | 183 | named macros: `<ENERGY> <PHRASE><n> <MOOD>` (HIGH/MID/LOW × INTRO/UP/CHORUS/DOWN/OUTRO/VERSE/BRIDGE × COOL/NATURAL/HOT/SUBTLE/WARM/VIVID), CLUB sets, INTERLUDE 1-6; `beats` (32), `fixed`, `preset`, `enabled` |
| `macro_pattern` | 27 | (energy 1-3) × (pattern 1-8, 99): the colour mood set chosen per energy |
| `macro_assign` | 232 | (pattern, **phase 1-11**) → macro: rekordbox's PHRASE analysis (intro/up/chorus/down/outro…) picks the macro |
| `macro_data` | 4520 | per (macro, fixture) an XML `LightingEditModel`: `Brightness` PointBlock curves over the macro's beats, `Colour` blocks (ARGB ints), `Strobe`, `Movement`/`Position`, `Rotate` blocks |
| `macro_event` | 0 | unused |

This is how rekordbox's automatic "Lighting" show works: phrase analysis, then an energy and mood pattern, then
a macro per phrase, then per-fixture beat-timed curves, then DMX. Our TrackSense sections (intro / build / drop
/ break / outro) would map onto these phases directly, should a light show ever be wanted.

## 6. Control coverage (2026-12-09)

`tools/flx10_mapping_audit.py <rekordbox csv>` compares every input row of rekordbox's `DDJ-FLX10.midi.csv`
(493 rows, deck and pad columns expanded) with our Mixxx XML, the script's runtime handlers and core's
`flxinput.py`. Its output is `docs/research/flx10-control-coverage.md`.

* Before: 156 rows OK, **318 missing**. 192 of them were pad notes: the script registered pad notes 1-31
  only, which is HOT CUE and PAD FX1, so BEAT JUMP, SAMPLER, KEYBOARD, PAD FX2, BEAT LOOP and KEY SHIFT were dead.
* After: **445 OK, 0 missing**. 29 rows are not applicable and the doc lists each reason: unit states (USB
  peer, dual deck, the on-board mic FX, SHIFT display), utility settings rekordbox *sends* to the unit, and
  internal parameters.
* Pad notes: `data1 = mode × 16 + pad index 0-15`. The unit keeps HOT CUE, PAD FX1 and PAD FX2 page 2 itself
  (it sends index 8-15). The other modes' pages (beat jump range, sampler bank, keyboard octave, beat loop page,
  key shift step) are kept by the host (`Parameter1Left/Right.<mode>`).
* Wrong bindings found and fixed:
  * The CFX knob was bound to `Bn 17`; the real control is `B6 17..1A`.
  * Crossfader assign B also toggled the QuickEffect.
  * The channel fader also drove the QuickEffect mix.
  * 4-BEAT LOOP was bound to reloop, and SHIFT+LOOP OUT to loop double.
  * KEY LOCK LED 0x1C → 0x1A, REVERSE LED 0x15 → 0x38.
