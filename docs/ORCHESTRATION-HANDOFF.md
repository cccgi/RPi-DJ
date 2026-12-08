# RPi-DJ orchestration handoff

**Last updated:** 2026-09-24 (active implementation session)

This is the durable continuation record for the lead orchestrator and any
replacement agent. Treat the live Pi evidence as authoritative for hardware;
do not infer hardware facts from source files or tests.

## Objective and fixed decisions

- Target: Raspberry Pi 5, 2 GB primary profile; 1 GB later.
- Controller order: DDJ-FLX10 first, DDJ-FLX4 later.
- Runtime baseline: Debian 13 arm64 signed package `mixxx 2.5.0+dfsg-3+b1`.
  The executable contract deliberately uses semantic version `2.5.0`.
- Audio backend: direct ALSA. No PipeWire/JACK competitor, no USB reset,
  unlock daemon, libusb control transfers, or whole-device relay.
- Runtime user: locked, non-sudo `dj` with audio/video/render/input groups.
- Do not enable tty1 autologin or an appliance Sway session until deployment
  and local-seat tests are accepted. SSH cannot own the physical DRM seat.

## Live Pi status

Host is reachable as `rpi@rpi-dj.local` using the credential already supplied
by the user. **Never place that credential in this file, code, logs, or chat.**

Installed packages include Mixxx 2.5.0, Sway 1.10.1, foot, qt6-wayland,
alsa-utils, usbutils, libinput-tools, and python3-jsonschema. `/srv/rpi-dj`
contains deployed copies of the initially implemented tools. Managed paths
currently created on the Pi:

```
/srv/rpi-dj/{tools,spec,inputs,evidence/current}
/etc/rpi-dj/appliance.env
/usr/local/share/rpi-dj/contracts.json
/var/lib/rpi-dj/{evidence,profiles,bench}     # only use managed child paths
/srv/rpi-dj-music                             # root:dj, 0750
```

### Hardware evidence captured on 2026-09-24

- Pi: Raspberry Pi 5 Model B Rev 1.1; Debian 13; kernel `6.18.34+rpt-rpi-2712`;
  approximately 2 GB RAM; `vcgencmd get_throttled` was `0x0`.
- Main screen: `DSI-2`, 800x480. Touch device from libinput:
  `11-0038 generic ft5x06 (00)`.
- Browser screen: `HDMI-A-1`, connected, 1920x1080 available. It still needs a
  local Sway session to establish its exact Sway output identity and portrait
  transform.
- FLX10: USB VID:PID `2b73:0041`, serial `DIMP028087CC`, physical path `3-1`.
  It may sleep/re-enumerate: resolver output must verify the current
  `usb_instance` on every run. It appeared as ALSA `DDJFLX10`, card index 2 at
  capture time, PCM device 0, and MIDI `/dev/snd/midiC2D0`; indices are not
  persistent identity.
- FLX10 PCM observed: 44,100 Hz, `S24_3LE`, four playback channels, ten capture
  channels. A negotiated open recorded `period_size=5513` and `buffer_size=22050`.
- Measured physical route (zero-based ALSA channels): main monitor speakers
  `[0,1]`; headphone cue `[2,3]`. This came from two low-level individual
  channel sweeps and user observation, not an inferred ALSA channel map.

### Live Pi evidence/lock paths

```
/srv/rpi-dj/inputs/device-lock.json     # passing device identity lock
/srv/rpi-dj/inputs/route-lock.json      # passing main=[0,1], cue=[2,3]
/srv/rpi-dj/evidence/current/caps.json  # passing direct-ALSA capability evidence
/srv/rpi-dj/evidence/current/route-observation.json
/srv/rpi-dj/evidence/current/flx10-hw_params.txt
/var/lib/rpi-dj/evidence/current/device.json  # current resolver report, dj-owned
```

The route lock was contract-validated. After the route test, the FLX10
re-enumerated from USB device 2 to device 3 while retaining its physical path;
the resolver was refreshed and passed with current instance suffix `:3:3`.

Audited `pcm_caps.py`, `probe_audio.py`, `profile.py`, and `session.py` were
copied to the Pi staging tree and installed under `/srv/rpi-dj/tools/` during
this session. They have not yet been exercised as a complete production chain.
Because installed tools are root-owned, run non-root Pi bytecode validation with
`PYTHONPYCACHEPREFIX=/tmp/rpi-dj-pycache`; ordinary `py_compile` otherwise tries
to create a denied `/srv/rpi-dj/tools/__pycache__` directory.

## Known blockers—do not bypass

1. Zram swap is active (`/dev/zram0`, 2 GB). Performance preflight must remain
   blocked until a reviewed managed swap policy is implemented and verified.
2. No passing platform lock exists. It needs actual local Sway output/input
   identity, package/binary provenance, and final local graphics observations.
3. No profile seed pair exists. `profile.py` must block rather than invent
   Mixxx XML/INI.
4. No accepted FLX10 MIDI mapping, Mixxx audio profile, sustained two-deck run,
   reconnect trial, four-deck test, stems test, or FLX4 validation exists.
5. Do not claim `main_cue_isolation_confirmed` beyond the recorded physical
   listening observation without further intentional crosstalk/blend testing.

## Workspace implementation progress

### Accepted and locally validated

| Component | Files | Current validation |
| --- | --- | --- |
| Contracts | `tools/contracts.py`, `spec/contracts.json` | JSON Schema validation and contract tests passed earlier. |
| Inventory | `tools/inventory.py`, `tests/test_inventory.py` | Handles real-root `/proc` and `/etc/os-release` links safely; fuser exit 1 is no-owner, not failure. |
| Preflight | `tools/preflight.py`, `tests/test_preflight.py` | 16 fail-closed gates and frozen environment parsing. |
| Device resolver | `tools/resolve_device.py`, `tests/test_resolve_device.py` | Corrected selected USB output binding; live FLX10 resolver passed. |
| PCM/probe | `tools/pcm_caps.py`, `tools/probe_audio.py`, associated tests | Subagent reports 9 tests passed; lead audit/deployment still pending. |
| Session supervisor | `tools/session.py`, `tests/test_session.py` | Subagent reports 15 tests passed; lead audit found a required runtime-dir validation correction below. |
| Profile tool | `tools/profile.py`, `tests/test_profile.py` | Files appeared during the delegated run, but the subagent hit its usage limit without a completion report; full audit/test still pending. |

The initial aggregate audit ran 83 tests with 6 failures and 3 errors, all in
`tests/test_profile.py`; the profile repair addressed them. The latest complete
lead aggregate audit now passes: **118 tests passed, 3 Windows-only symlink
tests skipped**. This includes installer, MIDI-capture, and metrics workstreams.
The preflight suite intentionally prints blocked/failed fixture records while
testing negative paths; that output is expected.

## Delegated-agent ledger

| Workstream | Ownership | Status | Required next action |
| --- | --- | --- | --- |
| `/root/audio_measurement` | `tools/pcm_caps.py`, `tools/probe_audio.py`, corresponding tests | Reported complete; 9 tests passed. | Lead audit, aggregate tests, deploy to Pi, collect fresh bounded caps/probe evidence. |
| `/root/profile_runtime` | `tools/profile.py`, `tests/test_profile.py` | Agent hit its usage limit; lead audit found 6 failures + 3 errors. | Superseded by `/root/profile_repair`; do not deploy until its full suite passes. |
| `/root/runtime_supervisor` | `tools/session.py`, `tests/test_session.py` | Core implementation complete; agent hit its usage limit while receiving correction. | Superseded by `/root/session_runtime_repair`; see next row. |
| `/root/profile_repair` | `tools/profile.py`, `tests/test_profile.py` | Completed: 12 focused tests passed, one Windows-only symlink test skipped. | Lead aggregate validation still required. **Review concern:** changing the ALSA XML attribute reserializes `soundconfig.xml`; semantic content is preserved, but unrelated XML formatting bytes are not lossless. Decide whether the requirement demands a targeted textual replacement before deploying. |
| `/root/session_runtime_repair` | `tools/session.py`, `tests/test_session.py` | Completed and lead-verified: 20 tests passed. | Eligible for later aggregate validation; do not deploy until the aggregate suite passes. |
| `/root/staged_installer` | `tools/install.py`, `tests/test_install.py` | Completed: 11 focused tests passed, 2 Windows-only symlink tests skipped. | Lead audit and aggregate validation required before any installer use against the Pi. |
| `/root/midi_capture` | `tools/capture_midi.py`, `tests/test_capture_midi.py` | Completed: 5 focused tests passed. It uses only resolver-bound `amidi --dump` capture with a 62-second deadline and 1 MiB retained-capture limit. | Lead audit and aggregate validation required before a live capture. |
| `/root/runtime_metrics` | `tools/metrics.py`, `tests/test_metrics.py` | Completed: 14 focused tests passed. | Lead audit and aggregate validation required before a live sustained-playback run. |

## Immediate lead-orchestrator sequence

1. Audit all newly generated source against `plans/EXECUTION-BLUEPRINT.md` and
   this handoff. Reject shortcuts, `shell=True`, USB writes, automatic routes,
   default ALSA selection, or test-only hardware claims.
2. Run local aggregate validation with JSON Schema available:

   ```powershell
   $env:PYTHONPATH = 'E:\_Projects\RPi-DJ\.testdeps'
   python -m py_compile tools\*.py tests\test_*.py
   python -m unittest discover -s tests -v
   ```

3. Deploy only audited tools to the corresponding `/srv/rpi-dj/tools/` paths;
   deploy matching schema/config only after verifying their hashes. Do not
   overwrite live locks/evidence with local placeholders.
4. Implement/audit the still-missing installer, Sway managed config, tty1
   profile/deployment tests, MIDI capture, metrics, acceptance, and safe
   profile-seed workflow as separate owned workstreams.
5. Before enabling autologin, obtain actual local Sway observations for
   `DSI-2`, the ft5x06 input identifier, and `HDMI-A-1`; configure only the
   main screen as kiosk primary. The 15-inch display remains a future portrait
   browser surface, not a second Mixxx window.
6. Preserve FLX10 activity while hardware tests run; device sleep/re-enumeration
   is an expected event that must cause a running session to fault and require
   explicit rearm.

## Rules for every continuation agent

- Use absolute paths, argument-array subprocess calls, finite timeouts, bounded
  output and atomic/fynced writes for managed JSON.
- Never use or repeat the supplied SSH password.
- Never run controller vendor initialization, HID relay, USB reset, driver
  detach, or control transfer.
- Never infer a route from ALSA names. The only accepted FLX10 route is the
  live physical measurement captured above, bound to a fresh resolver result.
- No root Mixxx, no systemd restart/reboot during implementation, no global
  device permissions, no mutable network service, no package installation from
  a coding agent, and no automatic playback on device reconnect.
- A missing physical observation is `blocked`, never `pass` by default.
