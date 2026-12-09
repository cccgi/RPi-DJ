# rekordbox Lighting mode: DMX traffic and data (rekordbox 7.3.0.0379, macOS ARM64 slice)

Method: static reverse engineering of `rekordbox.app/Contents/MacOS/rekordbox` (symbols + capstone disassembly,
listings in `evidence/dis_dmx.txt`), plus read-only inspection of `Resources/LIGHTING_DB.zip` and
`Resources/pad/Lighting.pad.csv`. **Nothing here has been captured on the wire yet**; byte layouts come from the code.

## 1. Architecture

```
phrase analysis (intro/up/chorus/down/outro) + energy + mood
      -> lighting_db macros (LIGHTING_DB.zip / macro.db3)          "Song" mode (automatic)
      -> pads: mood / bank / colour / strobe / all-off / DMX Direct "Macro" / "Direct" modes
dmx::DMXBuilder (own thread: run(), writeToUniverse())
      -> InputOutputMap / Universe -> OutputPatch -> LightingIOPlugin outputs:
           * DMXUSBWidget / FTD2XXInterface   (Enttec-style USB DMX, FTDI)
           * HidMapRBDMX1 / DeviceHidDMX      (Pioneer RB-DMX1, authenticated HID: getDeviceAuth, getHidAuthFormat)
           * "DDJ" plugin -> DDJDMXDevice     (the connected DDJ controller, e.g. DDJ-FLX10)
```

`dmx::DMXBuilder` entry points (symbols): `onSongModeSelected`, `onMacroModeSelected`, `onDirectModeSelected`,
`onMoodPadPressed(eLightingMood)`, `onBankPadPressed(eLightingBank)`, `onAllOffPadPressed`, `onAsyncPadPressed(int)`,
`onDMXDirectPadPressed(int)`, `FixedColor::onPadPressed(COLOR)`, `FixedStrobe::onPadPressed(STROBE)` / `setMode`,
`onColorPadCleared`, `onStrobePadCleared`, `forceDeckSelect(int)`, `getActiveDeckNo`, `onVenueChanged(int)`,
`onMacroChanged / onMacroForced / onMacroRestored`, per-fixture value setters `onDimmerValueChanged(i,h)`,
`onColorValueChanged(i,r,g,b)`, `onPanValueChanged`, `onTiltValueChanged`, `onShutterOpen/Close`,
`onGoboValueChanged`, `onAllValueCleared`, and output enablers `updateEnabledDmxIfEnttec`,
`updateEnabledDmxIfRbDmx1`, `updateEnabledDmxIfDdj`. The full symbol list is in `evidence/dmxsyms.txt`.

## 2. DMX to the DDJ (DDJ-FLX10)

### 2.1 Enabling (`dmx::DMXBuilder::updateEnabledDmxIfDdj`, 0x100dbef20)
* Reads the lighting setting (`SettingIF::getLightingEnableDmxIfRbDmx1()`; the symbol name says RbDmx1, but this is
  the call site for the DDJ output).
* **On:** `InputOutputMap::setOutputPatch(universe 0, "DDJ", line 0, false, 1)`, then stores
  `LightingDeviceManager::plugin("DDJ")` and logs an analytics event (`Analytics::Manager::Add(2, 0x10, 0xC4)`).
* **Off:** `setOutputPatch(0, "DDJ", line -1, false, 1)` (unpatch) and clears the stored plugin.
* **Universe 0 is the only universe sent to the DDJ.**

### 2.2 Path to the HID report
1. `DDJDMXDevice::outputDMX(const std::vector<char>& universe, bool)` (0x101d1e14c) copies the universe and posts it
   to the JUCE message thread (`MessageManager::MessageBase::post`).
2. `DisplayDataManager::setDMXData(vector<char>)` stores it.
3. `HidMapDDJFLX10::onDMXDataChanged()` (0x1017cbe58):
   `DisplayDataManager::getDMXData(MemoryBlock&)`, then `DMXDataBuilder::setData(block)` (builder at
   `this+0xB88`), then the virtual `sendData(name "@SendDataHID", dataId 0x3D)`.
   So **a report goes out on every universe change**; the builder has no timer of its own (the DMXBuilder thread
   sets the pace).

### 2.3 `DMXDataBuilder` (HID report 0x3D)

| field | offset | value | source |
|---|---|---|---|
| report length | +0x454 | 65 (0x41) | constant pair at 0x103886328 = `41 00 00 00 3a 00 00 00` |
| segment payload | +0x458 | 58 (0x3A) | same constant |
| report id / cmd | +0x52 | 0x3D | constructor |
| universe buffer | +0x460 | 512 bytes (MemoryBlock, zero-filled) | constructor `setSize(0x200, true)` |

* `setData(block)`: **ignored unless `block.size == 512`**. Copies it, then
  `n = ceil(512 / 58) = 9`, then `segments = ((n & 0xFFFE) > 5) ? 5 : n` = **5**, and resets the segment counter.
* `getNextExtent(len&, count&)` builds one report per call into the buffer at `+0x50` and returns
  `len = 65, count = 1` until all 5 segments have gone out:

```
offset (from +0x50):  0     1      2      3        4      5         6      7 ................ 64
                      [00]  [00]   [3D]   [seg]    [00]   [total]   [00]   [58 payload bytes]
                      rid   deck   cmd    1..5 (LE16)     5 (LE16)
```
(The same framing as every FLX-10 rekordbox report: `[report id 0][deck][cmd][seg LE16][total LE16][58 B]`.
The deck byte is 0 here because DMX is a global, unit-level report.)

* Payload:
  * segment 1: `[0x00 DMX start code][DMX ch 1 … ch 57]`;
  * segment k ≥ 2: universe bytes `58·(k−1) − 1 … 58·(k−1) + 56`, i.e. DMX channels `58(k−1) … 58(k−1)+57`.
* **5 × 58 = 290 bytes = start code + DMX channels 1–289.** Channels 290–512 are never sent to the FLX-10.
  Whether that cap is deliberate (the FLX-10 has no DMX jack) or a fixture-footprint limit cannot be decided statically.

Reference encoder: `tools/dmx_report.py`.

### 2.4 What the FLX-10 does with it
Not determinable from the host code. The FLX-10 MIDI map (`MidiMappings/DDJ-FLX10.midi.csv`) contains **no lighting
controls** (no mood, bank, colour or strobe pads), so Lighting mode reaches this unit **only** as report 0x3D.
To find out, capture USB HID on interface 5 while rekordbox Lighting mode runs with "DDJ" enabled as the DMX output,
and watch the unit (jog screens, pads, rings).

### 2.5 Other DMX outputs (for completeness)
* **RB-DMX1** (`HidMapRBDMX1`): `doOperateDMXChange(int, vector<char>)`, `authSucceeded`, `getDeviceAuth`,
  `getHidAuthFormat`, `outputUnit` / `outputUnitSysEx` / `finalizeUnit`; `DeviceHidDMX::openDevice/createHidMap/
  operateDMXChange`. It needs Pioneer's HID authentication (not analysed).
* **USB DMX widgets** (`DMXUSBWidget`, `FTD2XXInterface`): `open/close`, `writeUniverse(universe, output, data)`,
  inputs and outputs. These are standard FTDI-based widgets (Enttec Open DMX / DMXKing class).

## 3. Lighting pads (`Resources/pad/Lighting.pad.csv`)
16 pads, in order: COOL, NATURAL, HOT, SUBTLE, WARM, VIVID, CLUB 1, CLUB 2 (= mood, i.e. `macro_pattern.pattern` 1–8),
RED, GREEN, BLUE, WHITE (fixed colour), BLACK OUT, STROBE (FAST), STROBE (SLOW), STROBE (OFF).
On controllers that have a lighting pad mode these call `onMoodPadPressed` / `FixedColor::onPadPressed` /
`onAllOffPadPressed` / `FixedStrobe::onPadPressed`. The DDJ-FLX10 has no such mode in its MIDI map.

## 4. LIGHTING_DB.zip: the built-in light shows
One file, `macro.db3`, a plain SQLite 3 database (9.7 MB, not encrypted). Full dump of the small tables plus one
complete macro: `evidence/lighting_db_dump.txt`.

### 4.1 Tables

| table | rows | columns | meaning |
|---|---|---|---|
| `macro_fixture` | 25 | id, name, fixture_type_id | virtual fixtures, see 4.2 |
| `macro_pattern` | 27 | id, energy, pattern | energy 1–3 (HIGH/MID/LOW) × pattern 1–8 (+99) |
| `macro_assign` | 232 | macro_pattern_id, phase, macro_id, initial_macro_id | which macro plays in which phrase phase |
| `macro` | 183 | id, name, beats, fixed, thumbnail, preset, enabled | the light macros (182 × 32 beats, 1 "SEPARATOR" with 0 beats); `thumbnail` = e.g. `001_H_B1_FrameID.png`; `fixed` = 0 everywhere |
| `macro_data` | 4520 | id, macro_id, macro_fixture_id, data | per macro × fixture: an XML `LightingEditModel` |
| `macro_event` | 0 | macro_data_id, kind, beat_num, sequence_num, value1, interval, value2 | unused in the shipped DB |

### 4.2 Fixtures (`macro_fixture`)
| id | name | type |
|---|---|---|
| 1–4 | Par Light 1–4 | 1 (par) |
| 5–10 | Bar Light 1–6 | 2 (bar) |
| 11–14 | Moving Head 1–4 | 3 (moving head) |
| 15 | Strobe | 4 |
| 16 | Mirrorball Spot | 5 |
| 17–18 | Effect 1–2 | 8 (effect, rotate) |
| 19 | Laser | 9 |
| 101–102, 105–106, 111–112 | Par / Bar / Moving Head (Simple) | 101 / 102 / 103 |

The real DMX patch (fixture → DMX address/profile) is **not** in this DB. It comes from the user's venue/fixture
setup in rekordbox (`onVenueChanged`, `reloadFixture`), which was not analysed further.

### 4.3 Patterns and phases
* `macro_pattern`: ids 1–6 = energy 1 (HIGH) × pattern 1–6; 7–12 = energy 2 (MID); 13–18 = energy 3 (LOW);
  19–24 = patterns 7/8 (CLUB 1 / CLUB 2) per energy; 25–27 = pattern 99 (INTERLUDE) per energy.
* Pattern 1–8 = mood: 1 COOL, 2 NATURAL, 3 HOT, 4 SUBTLE, 5 WARM, 6 VIVID, 7 CLUB 1, 8 CLUB 2 (same order as the
  lighting pads); 99 = interlude.
* **"energy" 1/2/3 = rekordbox's phrase-analysis MOOD (HIGH / MID / LOW)**, and **phase = the phrase index within
  that mood's phrase set**. These match rekordbox's PSSI phrase kinds exactly (verified from `macro_assign`):

| phase | HIGH (patterns 1–6) | MID (7–12) | LOW (13–18) | CLUB (19–24) | INTERLUDE (25–27) |
|---|---|---|---|---|---|
| 1 | INTRO1 | INTRO | INTRO | INTRO CLUBn | INTERLUDE 1 |
| 2 | INTRO2 | VERSE1 | VERSE1 | INTRO / UP1 CLUBn | INTERLUDE 2 |
| 3 | UP1 | VERSE2 | VERSE2 | UP1 / UP2 | INTERLUDE 3 |
| 4 | UP2 | VERSE3 | CHORUS | UP2 / UP3 | INTERLUDE 4 |
| 5 | UP3 | VERSE4 | BRIDGE | UP3 / UP1 | INTERLUDE 5 |
| 6 | CHORUS1 | VERSE5 | OUTRO | CHORUS / UP2 | INTERLUDE 6 |
| 7 | CHORUS2 | VERSE6 | – | CHORUS / UP3 | – |
| 8 | DOWN | CHORUS | – | DOWN / CHORUS | – |
| 9 | OUTRO1 | BRIDGE | – | OUTRO / DOWN | – |
| 10 | OUTRO2 | OUTRO | – | OUTRO | – |
| 11 | (unnamed macro) | – | – | – | – |

  (CLUB columns: high-mood vs mid-mood mapping. Each macro has 6 mood variants: COOL / NATURAL / HOT / SUBTLE / WARM /
  VIVID = pattern 1–6.) `initial_macro_id == macro_id` everywhere (`initial_` = factory default, kept for user edits).
  So a light show = (track phrase mood, phrase kind, chosen colour pattern) → macro → per-fixture curves over 32 beats.
* Macro names: `<ENERGY> <PHRASE><n> <MOOD>`, e.g. `HIGH CHORUS1 VIVID`, `MID VERSE3 WARM`.

### 4.4 `macro_data.data`: `LightingEditModel` XML (time axis x = beats, 0…32)
```xml
<LightingEditModel ver="1.0">
  <Brightness>                                   <!-- dimmer envelope -->
    <PointBlock xleft="0" xright="32">
      <Point x="0" y="0" type="1"/>              <!-- type 1 = block start -->
      <Point x="2.0012695" y="1" type="2"/>      <!-- type 2 = curve point, y 0..1 (linear between points) -->
      <Point x="32" y="0.236" type="3"/>         <!-- type 3 = block end -->
    </PointBlock>
  </Brightness>
  <Colour>                                       <!-- colour ramps, ARGB as signed 32-bit int -->
    <ColourBlock xleft="0" colourleft="-65536" xright="31.98" colourright="-65536"/>   <!-- -65536 = 0xFFFF0000 red -->
  </Colour>
  <Strobe>
    <StrobeBlock xleft="0" strobeleft="0.85" xright="31.98" stroberight="0.85"/>       <!-- strobe rate 0..1 -->
  </Strobe>
  <Position>                                     <!-- moving heads -->
    <MovementBlock xleft="0" xright="32" pattern="Circle" width="28" height="35" offset_x="170" offset_y="37"
       round_angle="0" offset_angle="0" period_time="10000" frequency_x="2" frequency_y="3" phase_x="90"
       phase_y="0" type="Loop" relative="0" direction="Forward"/>
  </Position>
  <Rotate>                                       <!-- effect fixtures -->
    <RotateBlock xleft="0" rotateleft="0.2038" xright="32" rotateright="0.2038"/>
  </Rotate>
</LightingEditModel>
```
Element counts over all 4520 rows: Point 72914 (type 2: 63874, type 1: 4520, type 3: 4520, type 0: 1),
ColourBlock 19442, MovementBlock 1868, Position 1314, StrobeBlock 634, Rotate 594, RotateBlock 388.

## 5. Open questions / next experiments
1. USB capture of report 0x3D with rekordbox Lighting mode + DDJ output enabled. Confirm the framing and
   whether the unit reacts.
2. Which fixture profiles map virtual fixtures to DMX channels (venue setup; `DMXBuilder::reloadFixture`).
3. `SettingIF` keys for the lighting enable flags (`getLightingEnableDmxIf*`).
