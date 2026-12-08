# Hardware Controllers Subsystem
**Subsystem Leads**: Codex & Gemini

## Supported Hardware

### 1. Pioneer DDJ-FLX4
- **Interface**: USB-C, USB Audio Class 2.0 (UAC2), standard USB MIDI.
- **Audio Routing**:
  - Channels 1-2: Master Output (RCA)
  - Channels 3-4: Headphone Cue (3.5mm)
- **Status**: 100% plug-and-play. Uses Mixxx's official mapping with customized script tweaks for stems and quick-FX.
- **Directory**: `controllers/flx4/`

---

### 2. Pioneer DDJ-FLX10
- **Interface**: Dual USB-C, proprietary multi-channel routing, on-jog color LCD displays.
- **Architecture**:
  - Requires **FLX10 Relay Daemon** (`libusb` based).
  - Claims USB interface to establish Rekordbox HID handshake mode.
  - Exposes Virtual ALSA MIDI port for bidirectional control with Mixxx.
  - Intercepts private SysEx IPC messages from Mixxx mapping script to extract deck status, BPM, playback position, and waveform chunks.
  - Sends bulk pixel packets over `ep5` to update the dual on-jog color LCD screens.
- **Directory**: `controllers/flx10/`
