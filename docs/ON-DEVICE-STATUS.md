# On-device implementation status

Captured on 2026-09-24 from the authorized Raspberry Pi 5 bench host.

## Confirmed hardware baseline

- Raspberry Pi 5 Model B Rev 1.1, Debian 13 arm64, approximately 2 GB RAM.
- The official display is connected as `DSI-2` at 800x480; its touch device is
  reported by libinput as `11-0038 generic ft5x06 (00)`.
- The secondary portable display is connected as `HDMI-A-1` with 1920x1080
  available. Portrait rotation still requires a local Sway-session observation.
- AlphaTheta DDJ-FLX10 is attached directly at USB VID:PID `2b73:0041` on
  physical sysfs path `3-1`. It presents the `DDJFLX10` ALSA card and one MIDI
  endpoint.

## Measured FLX10 audio route

The FLX10 PCM endpoint is `hw:DDJFLX10,0`: 44.1 kHz, S24_3LE, four playback
channels. A low-level, individual-channel physical listening test established
these zero-based ALSA pairs:

| Purpose | ALSA channels |
| --- | --- |
| Main / monitor speakers | `[0, 1]` |
| Headphones / cue | `[2, 3]` |

The authoritative live locks and evidence remain on the Pi under
`/srv/rpi-dj/inputs/` and `/srv/rpi-dj/evidence/current/`. The controller may
re-enumerate after idle sleep, so every runtime launch must refresh the live
resolver report and reject an identity change.

## Deliberately incomplete gates

- A local graphical Sway session has not yet been observed; SSH cannot own the
  physical DRM seat. Do not enable tty1 autologin until its managed config and
  deployment tests are accepted.
- Zram swap is active; performance preflight must remain blocked until the
  project makes and verifies a managed swap policy.
- No Mixxx profile seed, MIDI mapping, sustained playback run, reconnect test,
  four-deck test, stems test, or FLX4 validation has been accepted.
