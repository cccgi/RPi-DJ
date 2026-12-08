# OS Appliance & Core Audio Infrastructure
**Owner Agent**: Codex (Core Systems & Audio Engine Engineer)

## Overview
This directory contains the build recipes, kernel tuning parameters, systemd services, and kiosk launcher scripts required to turn Debian Bookworm 64-bit into a dedicated, low-latency DJ appliance.

## Components to Implement

### 1. Appliance Base Build (`pi-gen`)
- Custom stage scripts building upon Debian Bookworm 64-bit.
- Stripped base system: no XFCE, GNOME, or unnecessary background daemons (CUPS, modemmanager, etc.).
- Direct Wayland compositor: **Cage** or **Labwc** running directly on KMS/DRM framebuffer.

### 2. Low-Latency Audio Tuning
- **Kernel parameters** (`/boot/firmware/cmdline.txt`):
  - `threadirqs`
  - `preempt=full`
  - `isolcpus=2,3` (optional for dedicated audio thread isolation)
- **CPU Governor**: Force `performance` governor across all 4 Cortex-A76 cores.
- **Limits Configuration** (`/etc/security/limits.d/audio.conf`):
  ```ini
  @audio - rtprio 99
  @audio - memlock unlimited
  @audio - nice -19
  ```
- **ALSA Configuration**: Target buffer size of 64 or 128 samples @ 48kHz (yielding ~2.6ms buffer latency).

### 3. Kiosk Session & Autostart
- Systemd service (`rpi-dj-kiosk.service`) launching Cage Wayland compositor as non-root `dj` user.
- Mixxx autostart flags:
  ```bash
  mixxx --fullScreen --no-gui-controls
  ```
- Mouse cursor hiding via compositor configuration or `unclutter`.

### 4. Power-Loss Protection (`overlayfs`)
- Read-only root filesystem script using `overlayfs` with RAM-backed `tmpfs` upperdir.
- Enables safe instantaneous power cuts without corrupting the NVMe SSD or SD card.
