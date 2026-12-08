# Plan — integrating "Pro Club FX v1.0.2" into our Mixxx (Pi 5)

2026-12-08. Source: `C:\Users\Admin\Downloads\Pro_Club_FX_v1.0.2_Release.zip` (user-supplied, third party).
Inspected in an isolated scratch folder; nothing installed anywhere yet.

## 1. What the package actually is (verified)

| Item | Finding |
|---|---|
| Format | LV2 plugin bundle `proclub_fx.lv2` (36 plugins, one binary) + 36 Mixxx preset XMLs (`effects/defaults/urn-proclub-fx-*.xml`) + README + MIT licences |
| Binary | `proclub_fx.dll` = **Windows PE32+ x86-64**, written in **Rust**, cross-compiled from Linux with mingw. Modules: fx_echo, fx_echo_plus, fx_verb, fx_spiral, fx_helix, fx_sweep, fx_lfo, fx_roll, fx_rev, fx_spin, tempo, resample, lv2 |
| Source | **Not included, not public** (GitHub search for proclub_fx / urn:proclub:fx / "Pro Club FX": 0 results) |
| Safety scan | Strings only: no URLs/IPs/extra executables. `cmd.exe`, `CreateProcessW`, `WSAStartup`, sockets = Rust std-library boilerplate. No red flags, not proof of safety |
| LV2 interface | Every plugin: stereo in/out + `bpm` (0 = auto-detect, 0-300), `level` (LEVEL/DEPTH, linked to the Mixxx meta knob), `beat` (enum 1/16..16, some up to 64), `knob1`, `knob2`, `btn1`, `btn2`. No required host features; claims `hardRTCapable` |
| Own claims | 20-150 MB RAM **per occupied effect slot**; tempo detected from the audio (~4 s, may lock to half tempo >= 170 BPM); measures the sample rate on first use and writes `proclub_fx_rate.txt` **into the plugin folder** |
| Names | SPIRAL, HELIX, ENIGMA JET, MOBIUS... are Pioneer DJM/rekordbox effect names; personal use only, never redistribute with our image |

## 2. Can it run on our Pi? — No, not as shipped

- The Pi is **Linux ARM64**; a Windows x86-64 DLL cannot be loaded by Mixxx there (no Wine/box64 route into a
  native Mixxx process). This is a hard stop, not a tuning issue.
- Everything else is favourable: our Mixxx **is built with LV2 (lilv)**, the plugin needs no special host
  features, and because it is plain Rust with no third-party crates, an **ARM64 Linux build** is a one-line
  rebuild for whoever has the source (`cargo build --release --target aarch64-unknown-linux-gnu`, then point
  `lv2:binary` in manifest.ttl at `proclub_fx.so`).
- **Memory is the real Pi risk.** Mixxx now uses ~1.07 GB RSS; ~600 MB is available on the 2 GB Pi.
  At 20-150 MB per slot, 3-4 loaded heavy effects could trigger the OOM killer = silence mid-set.
  Integration must be budgeted (one Beat-FX unit, one occupied slot) and measured.

## 3. Phases

### Phase 0 — Decide the route (user)
- A. **Ask the developer** for an ARM64 Linux build (`aarch64-unknown-linux-gnu` `.so`) or the source.
  Also ask: (1) take the sample rate from LV2 `instantiate()` instead of measuring + writing a file into
  the bundle (our bundle dir will be read-only), (2) exact per-instance memory, (3) confirm `run()` never
  allocates, locks or does file I/O.
- B. If no ARM build is possible -> go to Phase 5 (native fallback).

### Phase 1 — Audition on the Windows PC (safe, no Pi involvement)
1. Check the PC's Mixxx 2.5 lists LV2 effects at all (Preferences -> Effects). If not, the PC audition is
   impossible and Phase 1 is skipped.
2. Use a **throw-away Mixxx profile** (`mixxx --settingsPath <scratch>`) so the user's real config is untouched.
   Bundle to `%APPDATA%\LV2\`, presets into that scratch profile's `effects\defaults\`.
3. For each of the 36: listen, note quality, note Task-Manager private memory before/after loading it into
   a slot, note CPU. Output: a **shortlist of 6-10 effects worth having** + measured MB per slot.

### Phase 2 — Bench on the Pi (needs the ARM64 build)
1. Install bundle root-owned to `/usr/local/lib/lv2/proclub_fx.lv2/` (copy `LICENSE.txt` with it); the
   source copy goes in repo `os/pi-config/usr/local/lib/lv2/` + install script; presets into
   `/var/lib/rpi-dj/profiles/2gb/mixxx/effects/defaults/`.
2. Mixxx restart via the supervisor (never a second instance). Check the log for LV2 load errors.
3. Load each shortlisted effect into slot 1 of unit 1 with a track playing: record RSS delta,
   `audio_latency_usage`, overloads (the AUDIO BUFFER readout already shows load + dropouts).
4. **Pass gate**: per-effect RSS delta known; MemAvailable stays > 300 MB with the worst effect loaded;
   0 overloads over 10 min of FX on/off/beat changes at 11.6 ms (also try 5.8 ms).

### Phase 3 — Integration (patch-free)
- **Curated list**: set Mixxx's visible effects to the shortlist only (stored in the profile, versioned in
  repo under `os/pi-config/var/lib/rpi-dj/profiles/2gb/mixxx/`).
- **One "Beat FX" unit** = EffectUnit1, slot 1 only, Dry/Wet 100 % (the plugin does its own blend), meta = LEVEL.
- **Real BPM instead of auto-detect**: core writes the plugin's `bpm` parameter from the assigned deck's
  BPM whenever it changes (via `co_set` on `[EffectRack1_EffectUnit1_Effect1],parameterN`; verify whether
  Mixxx expects normalised 0..1 or native units). Removes the 4 s detection delay and half-tempo errors.
- **FLX-10 Beat FX section** (MIDI ch 5, currently **unmapped**): FX SELECT -> next/prev shortlisted
  effect, BEAT ◀ ▶ -> `beat`, LEVEL/DEPTH -> meta knob, ON -> `enabled` (+ LED with `<minimum>0.5`),
  CH SELECT -> `group_[ChannelN]_enable` / master. Beat-FX LCD text: research whether ch16 MIDI can show
  it (separate item).
- **Touch UI**: FX strip on the MIXER tab: effect name, BEAT buttons, ON, assign; SYSTEM tab shows FX RAM.
- **Memory guard in core**: if MemAvailable < 250 MB, refuse loading another plugin effect + toast.

### Phase 4 — Soak
60 min mixed set with FX use; 0 overloads; RSS stable (no growth per load/unload cycle); suspend/resume of
FLX-10 still clean. Only then mark it live-ready.

### Phase 5 — Native fallback (if no ARM64 build ever comes)
Mixxx's built-in effects on our build (autopan, bitcrusher, distortion, echo, filter, flanger, moog ladder,
phaser, reverb, tremolo, compressor...) cover roughly half the list, patch-free and nearly free in RAM:

| Pro Club FX | Native approximation |
|---|---|
| DELAY / ECHO / PING PONG | Echo (ping-pong param) |
| HPF / LPF / BPF / LOW CUT ECHO | Filter -> Echo chain |
| CRUSH ECHO | Bitcrusher -> Echo |
| REVERB, REVERB UP/DOWN | Reverb (+ Filter sweep on meta) |
| TRANS | Tremolo (square) |
| PAN | Autopan |
| ROLL / SLIP ROLL / REV ROLL | beatlooproll (+ reverse) — already on pads |
| VINYL BRAKE | controller-script `engine.brake()` |
| FILTER, FLANGER, PHASER | Filter / Moog ladder, Flanger, Phaser |
| ENIGMA JET, MOBIUS SAW/TRI | Flanger / Phaser approximations |
| SPIRAL, HELIX, PITCH, ROBOT, STRETCH, NOISE, PITCH/UP/DOWN ECHO, REV/MT DELAY | no equivalent -> would need our own ARM64 LV2 plugin (separate project, our own DSP) |

## 4. Open questions for the user
1. Will you contact the developer for an ARM64 Linux build / source? (decides A vs B)
2. OK to audition on the PC first with a throw-away Mixxx profile?
3. Which effects matter most to you live (to size the shortlist and RAM budget)?
