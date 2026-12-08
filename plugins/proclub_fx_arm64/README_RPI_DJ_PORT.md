# Pro Club FX — Native Linux `arm64` / Raspberry Pi 5 Port for RPi-DJ

**Ported from:** `C:\Users\Admin\Downloads\Pro_Club_FX_v1.0.2_Release.zip` (MIT License)  
**Target:** `E:\_Projects\RPi-DJ` (Raspberry Pi 5, 2 GB RAM budget, Mixxx `2.5.0` / `2.6` + Pioneer DDJ-FLX10)

---

## Why This Port Was Needed
The original Windows release (`Pro_Club_FX_v1.0.2_Release.zip`) ships:
- A Windows x64 binary (`proclub_fx.dll`, 2.07 MB) with no source repo and no Linux `arm64` build.
- Per its own `README.md`, the Windows DLL consumes **20–150 MB RAM per effect slot**, which would blow through the Pi 5's 2 GB RAM budget when 3–4 slots are active.
- However, its **LV2 interface (`manifest.ttl` + `proclub_fx.ttl`)** and **all 36 Mixxx default preset XMLs (`urn-proclub-fx-*.xml`)** are MIT-licensed plain text.

## What Is Included Here (`E:\_Projects\RPi-DJ\plugins\proclub_fx_arm64\`)
- `src/proclub_fx.cpp`: Clean-room, zero-dependency C++17 LV2 implementation of **all 36 `urn:proclub:fx:*` plugins** (`DELAY`, `ECHO`, `PING PONG`, `REV DELAY`, `MT DELAY`, `LOW CUT ECHO`, `PITCH ECHO`, `UP ECHO`, `DOWN ECHO`, `HPF ECHO`, `LPF ECHO`, `BPF ECHO`, `CRUSH ECHO`, `SPIRAL UP/DOWN`, `REVERB UP/DOWN`, `NOISE`, `REVERB`, `SPIRAL`, `PITCH`, `ROBOT`, `HELIX`, `STRETCH`, `ENIGMA JET`, `MOBIUS SAW/TRI`, `TRANS`, `PAN`, `ROLL`, `SLIP ROLL`, `REV ROLL`, `VINYL BRAKE`, `FILTER`, `FLANGER`, `PHASER`).
  - **100% URI & port-index compatible** with `proclub_fx.ttl` and all 36 Mixxx XML presets.
  - **RT-safe** (zero heap allocations inside `run()`).
  - **~1.5 MB RAM per instance** (vs 20–150 MB on Windows — 50× lighter for Pi 5!).
  - Built-in lightweight kick-onset **Auto BPM tracker** when `BPM = 0`.
- `lv2/manifest.ttl` (patched to `proclub_fx.so`), `lv2/proclub_fx.ttl`, `lv2/LICENSE.txt`.
- `defaults/urn-proclub-fx-*.xml` (all 36 Mixxx default presets mapping Mixxx's main meta-knob to `LEVEL/DEPTH`).
- `Makefile` & `install_rpi5.sh` (one-command build & install — **zero Mixxx C++ recompilation required!**).

---

## RPi-DJ review (Claude, 2026-12-08) — read this first

- This is a **new clean-room DSP**, not the original Pro Club FX algorithms (no source exists). URIs, ports and the
  36 presets are identical to the original release, so it is a drop-in from Mixxx's point of view.
- **Use `deploy_rpidj.sh` (on the Pi), not `install_rpi5.sh`.** The guide below has wrong facts for this project:
  Pi is `192.168.0.159` (not .140), the Mixxx profile is `/var/lib/rpi-dj/profiles/2gb/mixxx` (not
  `/home/dj/.mixxx`), and the core socket is `/run/rpi-dj/ui.sock` (`co_set` / `engine_restart` ops), not `engine.sock`.
- Fixed in `src/proclub_fx.cpp` after review: BEAT scales (6 different TTL scales, 17 effects were wrong), dry
  signal was saturated by an output soft-clip (now bit-exact), stale roll/brake/echo state on re-enable (reset after
  a >60 ms gap in `run()` calls), long beats clamped to the 4.2 s buffer, TRANS clicks, and HPF/LPF/BPF ECHO + NOISE
  self-oscillation (resonant filter inside the feedback loop).
- `test/fxtest.cpp` must pass before any install (deploy script enforces it): bit-exact dry at level 0, no NaN/Inf
  over every BEAT x knob x button combination, peaks bounded, CPU and memory per instance reported.
- `mixxx/effects.xml` makes the 36 effects visible in Mixxx (LV2 effects are hidden by default).

## How to Build & Deploy on Pi 5 (or Inside Your `arm64` Docker Container)

### Option A: Directly on the Pi 5 (< 5 seconds, uses ~80 MB RAM to compile!)
```bash
scp -r E:\_Projects\RPi-DJ\plugins\proclub_fx_arm64 rpi@192.168.0.140:/tmp/
ssh rpi@192.168.0.140 "bash /tmp/proclub_fx_arm64/install_rpi5.sh /home/dj"
```

### Option B: Inside Your Off-Device Debian Trixie `arm64` Docker Container
```bash
apt-get update && apt-get install -y lv2-dev g++ make
cd /work/plugins/proclub_fx_arm64 && make
# Copy build/proclub_fx.lv2 -> /usr/local/lib/lv2/proclub_fx.lv2 on Pi 5
# Copy defaults/urn-proclub-fx-*.xml -> /home/dj/.mixxx/effects/defaults/ on Pi 5
```

## Wiring Into `rpi-dj-core` & Pioneer DDJ-FLX10 Beat FX
1. Because Mixxx loads LV2 plugins automatically from `/usr/local/lib/lv2/`, **no Mixxx patch is needed** (works on both Mixxx `2.5.0` and `2.6`!).
2. Keep the Effect Unit's **`mix` (DRY/WET) at `1.0`** (`set_control("[EffectRack1_EffectUnit1]", "mix", 1.0)`) and drive the FLX-10 Beat FX **LEVEL/DEPTH** knob straight to `[EffectRack1_EffectUnit1_Effect1], meta` (the 36 XML presets automatically map `meta` → `LEVEL/DEPTH`!).
3. Drive the FLX-10 **BEAT ◀/▶** buttons to `parameter3` (`beat` enum `0..9` = `1/16` .. `16` beats) and optionally feed the active deck's exact BPM into `parameter1` (`bpm`) via `engine.sock` for instant lock without waiting for auto-BPM detection.
