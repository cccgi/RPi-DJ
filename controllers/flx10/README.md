# Pioneer DDJ-FLX10 Driver & Relay Daemon Specification
**Author**: Gemini & Codex

## Architecture

```
                    ┌─────────────────── flx10_relay_daemon ───────────────────────┐
                    │  Claims FLX10 via libusb (Holds Rekordbox HID mode on ep0)   │
   Mixxx  ◄──MIDI──►│  Virtual ALSA port: "DDJ-FLX10 Relay"                        │
   (mapping JS)     │    ep2 ► decode ► virtual port  (hardware buttons/jogs)      │
                    │    virtual port ► encode ► ep3  (LEDs, VU meters, SysEx)     │
                    │    F0 7D … IPC ► parse ► DeckState (consumed, not forwarded) │
                    │    DeckState ► render/slice ► ep5  (jog LCD screens)         │
                    │    ep4 read + ep3 keepalive (maintains HID active session)   │
                    └──────────────────────────────────────────────────────────────┘
```

## USB Endpoint Map
- **EP0 (Control Endpoint)**: Vendor-specific control transfers used during initial 7-step handshake to unlock HID mode.
- **EP2 (IN - Bulk/Interrupt)**: Controller input events (rotary knobs, sliders, pads, jog-wheel rotation ticks).
- **EP3 (OUT - Bulk/Interrupt)**: Controller output commands (LED rings, pad colors, VU meter levels, keepalive heartbeat).
- **EP4 (IN - Interrupt)**: Hardware status / touch sensor state.
- **EP5 (OUT - Bulk)**: High-speed framebuffer / raster streaming for the two circular jog-wheel LCD displays.

## Mixxx SysEx IPC Protocol (`0xF0 0x7D ... 0xF7`)
The Mixxx Javascript mapping emits custom SysEx packets using vendor ID `0x7D` (reserved for non-commercial experimental use) so they never conflict with Pioneer factory MIDI:

| Command Byte | Payload | Description |
| :--- | :--- | :--- |
| `0x01` (Track Info) | Deck (1-4), BPM (16-bit), Duration (32-bit), Key | Sends initial track metadata on deck load |
| `0x02` (Position)   | Deck, PlayPosition (float 0.0-1.0), Rate Slider   | Real-time playhead location (sent at 30-60 Hz) |
| `0x03` (Waveform)   | Deck, ChunkIndex, TotalChunks, RGB Byte Array    | Pre-rendered waveform data slice for scrolling display |
| `0x04` (Loop/Cue)   | Deck, LoopActive (0/1), LoopIn, LoopOut, Hotcues  | Active loop boundaries and hotcue marker indicators |
