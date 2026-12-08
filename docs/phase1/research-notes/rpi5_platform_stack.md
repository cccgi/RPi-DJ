# Raspberry Pi 5 platform stack for a dedicated Mixxx DJ appliance (touchscreen-only UI)

Research date: 2026-09-23. Budget-limited pass (~18 tool calls). GitHub API access was blocked in this session, so repo metadata (stars, exact last-commit dates, licenses) could not be pulled programmatically; README contents were fetched from raw.githubusercontent.com and GitHub HTML via WebFetch. Items marked UNVERIFIED are inferences or from single secondary sources.

## mixxx-pi-gen and other Mixxx-on-Pi images

### Takeaway
fayaaz/mixxx-pi-gen is the canonical, still-active Mixxx image (pi-gen fork; Raspberry Pi OS 64-bit Trixie; Mixxx 2.5.x; sway kiosk; stock kernel with `preempt=full`; performance governor; nightly build with Mixxx 2.5.6+ as of Aug 2026). The most directly relevant project to an FLX-series appliance is xsploit/PiFlex (Sept 2026): a Pi 5 + Touch Display 2 (10") + DDJ-FLX6 appliance built with rpi-image-gen, direct ALSA, optional PREEMPT_RT, sway kiosk, hash-checked updates with rollback — but its app is BiteDJ (a Mixxx fork), and its own docs say hardware acceptance (zero-xrun) is not yet proven.

### Cited Findings
**fayaaz/mixxx-pi-gen (primary project)**
- Repo: https://github.com/fayaaz/mixxx-pi-gen ; project site https://fayaaz.github.io/mixxx-pi-gen/ ; maintainer GitHub user "fayaaz". — [GitHub repo](https://github.com/fayaaz/mixxx-pi-gen)
- README (fetched 2026-09-23) states the image includes: "Mixxx 2.5 stable built from the Mixxx repo", "64 bit Raspberry Pi OS (Debian 13 'trixie')", "preempt=full commandline argument on standard kernel and performance CPU governer as standard", "sway (i3 for wayland) window manager with autostart to Mixxx", "Working OpenGL waveforms", small-screen skins by @dennisdebel and @timewasternl, waybar with buttons. Supports Pi 3/4/400/5. — [README](https://github.com/fayaaz/mixxx-pi-gen)
- It is a fork of pi-gen ("Original instructions of forked repo are in pi-gen-readme") i.e. it builds via pi-gen stages. — [README](https://github.com/fayaaz/mixxx-pi-gen)
- Default credentials user `pi` / password `mixxx`; `super+enter` opens a terminal; logs at `/home/pi/.mixxx/mixxx.log`; README suggests (at own risk) Pi 4 overclock `arm_freq=2000, over_voltage=6, gpu_freq=750`. — [README](https://github.com/fayaaz/mixxx-pi-gen)
- Historical `threadirqs` on the kernel cmdline caused kernel panics on Pi 3; removed from v0.9.0 onward. — [README](https://github.com/fayaaz/mixxx-pi-gen)
- Release history (the releases page shows day/month but no year in the fetched rendering): nightly "Mixxx 2.5.6-235-g0557274187" (02 Aug); v1.2 "MixxxPi64v1.2" Mixxx 2.5.3-11, "Install qt6-wayland so wayland is used instead of falling back to X" (12 Sep); v1.1 Mixxx 2.5.3, fuzzel menu, wvkeyboard, SSH disabled by default (05 Sep); v1.0 Mixxx 2.4 stable, waybar + udisks, nm-applet, syncthing/firefox/nautilus (20 Mar); v0.9.0 moved X→sway/Wayland, added preempt=full (25 Dec); v0.8.0 Debian 12 Bookworm, "Pi 5 preparation (untested)" (05 Nov); v0.7.0 Debian 11; v0.6.0 Mixxx 2.3 stable, KeyFinder, AAC; v0.5.0 vc4-fkms-v3d, performance governor. — [Releases](https://github.com/fayaaz/mixxx-pi-gen/releases)
- Mixxx 2.5.6 was released 2026-03-27, so the "2.5.6-235" nightly dates to 2 Aug 2026 → project active as of Aug 2026. — [Mixxx 2.5.6 news](https://mixxx.org/news/2026-03-27-mixxx-2_5_6-released/)
- Install wiki: [How to install](https://github.com/fayaaz/mixxx-pi-gen/wiki/How-to-install-on-your-Raspberry-Pi); Pi 3B+ compatibility discussion: [Discussion #33](https://github.com/fayaaz/mixxx-pi-gen/discussions/33)

**Forks / derivatives**
- JakeS-dot/mixxx-pi-gen-2.6 — fork of fayaaz aimed at Mixxx 2.6; README is largely inherited (still says "Mixxx 2.4 beta" while also saying Trixie), 902 commits (inherited history); no documented differences. — [GitHub](https://github.com/JakeS-dot/mixxx-pi-gen-2.6)
- pablo-feijo/bitedj-mixxx-pi-gen — "Raspberry Pi image with Custom Bite DJ / Mixxx fork". — [GitHub](https://github.com/pablo-feijo/bitedj-mixxx-pi-gen)
- NachoCF/mixxx-pi-gen, nevercast/mixxx-pi-gen — forks ("Raspberry Pi image for Mixxx"); activity not checked. — [NachoCF](https://github.com/NachoCF/mixxx-pi-gen), [nevercast](https://github.com/nevercast/mixxx-pi-gen)
- EmperorJack/mixxx-pi-config — "Instructions & config to build a standalone Mixxx DJ setup using a Raspberry Pi" (manual config, not an image builder). — [GitHub](https://github.com/EmperorJack/mixxx-pi-config)

**xsploit/PiFlex (most relevant prior art for an FLX-series appliance)**
- "Custom, performance-focused Raspberry Pi 5 OS image for standalone DJ hardware, with BiteDJ, FLX6 control, Rekordbox USB support, and EDMC integration." App is the xsploit/BiteDJ fork of Team Deckshark's BiteDJ, itself built on Mixxx; Qt 6, Linux only. — [PiFlex README](https://github.com/xsploit/PiFlex)
- Dev target: Raspberry Pi 5 (4 GB), official Touch Display 2 10-inch at 1920x1200 landscape, Pioneer DDJ-FLX6, Rekordbox-exported USB media. — [PiFlex README](https://github.com/xsploit/PiFlex)
- OS image: Debian 13 arm64 `minbase` built with Raspberry Pi `rpi-image-gen` v2.6.0; `linux-image-rpi-2712` (16 KiB pages); sway kiosk with crash recovery; graphical boot splash; "Direct ALSA operation without a PulseAudio or PipeWire server"; "CPU/IRQ tuning for BiteDJ audio and the FLX6 USB device"; iwd Wi-Fi, SSH, mDNS, Chromium, on-screen keyboard; automatic removable-media mounts; first-boot root expansion; "Hash-checked application updates and local rollback"; "Optional PREEMPT_RT kernel build configuration" (PREEMPT_RT enabled on the dev system). — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)
- Config is an rpi-image-gen YAML including `trixie-minbase.yaml`, a custom layer `pflx-runtime`, SSH pubkey-only. — [example config](https://github.com/xsploit/PiFlex/blob/main/os/config/piflex-os.example.yaml)
- Update mechanism: tarball + .sha256 + `apply-update.sh` run over SSH; allowlisted paths, verified rollback copy under `/var/backups/pflx` before replacing files; "Checksums detect corruption, not publisher authenticity." — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)
- Its own hardware acceptance gates (not yet all passed): display/touch orientation at 1920x1200; FLX6 MIDI + four-channel ALSA reconnection; "Two decks for at least 30 minutes at the selected latency with zero xruns"; loading/analyzing a track without interrupting playing decks; captured CPU affinity, FIFO priorities, temperature, throttling. "Generic QEMU does not faithfully emulate Pi 5 DSI, USB, or audio hardware." — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)
- Storage design doc (checkpoint 2026-09-04): mounts enumerated under `/media` and `/run/media`; drives identified by filesystem UUID; SD fallback; two-tap eject that never force/lazy-unmounts; 256 MiB free-space reserve. Explicitly "not physical USB-removal tests". — [storage-reliability.md](https://github.com/xsploit/PiFlex/blob/main/docs/storage-reliability.md)

**Older/other guides**
- DJ TechTools (2020-11-05): standalone DDJ-400 with Raspberry Pi + Mixxx. — [DJTT](https://djtechtools.com/2020/11/05/building-a-standalone-ddj-400-with-a-raspberry-pi-and-mixxx/)
- Mixxx blog guest article (2020-08-22) "DJ on the fly with Mixxx and Raspberry Pi". — [mixxx.org](https://mixxx.org/news/2020-08-22-portable-mixxx-setup/)
- Linux-Sound wiki page on Raspberry Pi real-time low-latency audio (older, general tuning). — [wiki.linuxaudio.org](https://wiki.linuxaudio.org/wiki/raspberrypi)

### Inferences
- For an FLX-10 appliance, the best starting points are: fayaaz/mixxx-pi-gen for a working Mixxx-on-Trixie/sway recipe (pi-gen stage), and PiFlex's os/ directory as a reference architecture for rpi-image-gen, IRQ/affinity tuning, removable-media handling and update/rollback. Neither is an off-the-shelf FLX-10 solution.
- fayaaz's image is a general "desktop-ish" DJ image (waybar, firefox, nautilus, syncthing in v1.0) rather than a hardened appliance: default password, writable root, no OTA — expect to strip/harden.
- Mixxx 2.6 is still beta as of this research (beta announced 2025-05-11; latest stable found is 2.5.6 on 2026-03-27), so an appliance should pin 2.5.x unless 2.6 features are required (UNVERIFIED that no 2.6.0 final exists — only search snippets checked).

### Gaps
- Could not retrieve stars, license SPDX, or exact last-commit dates via the GitHub API (blocked). pi-gen is BSD-3-Clause upstream (from memory; not verified here); fayaaz's license not verified.
- Did not search Patchbox OS (Blokas), MODEP, DietPi Mixxx, Zynthian-style images, or Hackaday/Pimoroni Pi DJ builds — not covered in this pass.
- No open-issue list for mixxx-pi-gen on Pi 5 was retrieved.

## Raspberry Pi OS status (2026), kernel and PREEMPT_RT

### Takeaway
Raspberry Pi OS is Debian 13 Trixie-based (since ~Oct 2025), Wayland/labwc by default, and moved from the 6.12 LTS to the 6.18 LTS kernel in the 2026-06-18 release. PREEMPT_RT is mainline since 6.12, but I found no evidence that Raspberry Pi ships an RT kernel package for Pi 5; projects either use `preempt=full` on the stock PREEMPT_DYNAMIC kernel (mixxx-pi-gen) or build their own RT kernel (PiFlex option, community repos).

### Cited Findings
- Raspberry Pi OS rebased on Debian 13 "Trixie" (reported 2025-10-02). — [Tux Machines](https://news.tuxmachines.org/n/2025/10/02/Raspberry_Pi_OS_Is_Now_Based_on_Debian_13_Trixie_with_Fresh_New.shtml); [Raspberry Pi news](https://www.raspberrypi.com/news/a-new-raspberry-pi-os-release/)
- Raspberry Pi OS 2026-06-18 release (reported 2026-06-19): kernel moves to Linux 6.18.34 LTS from 6.12 LTS; labwc updated to 0.9.7; "new default touchscreen associations"; RT kernel not mentioned. — [Phoronix](https://www.phoronix.com/news/Raspberry-Pi-OS-2026-06-18)
- Pi 5 kernel package is `linux-image-rpi-2712` with 16 KiB pages (used by PiFlex). — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)
- mixxx-pi-gen uses `preempt=full` on the standard kernel (i.e., the stock kernel supports PREEMPT_DYNAMIC switching) plus performance governor. — [mixxx-pi-gen README](https://github.com/fayaaz/mixxx-pi-gen)
- Community reports of 6.12 PREEMPT_RT on Pi 5 / CM5: LinuxCNC forum thread "RPi 5 with 6.12 PREEMPT_RT"; RPi forum "CM5 with kernel 6.12 and fully preemptible kernel"; RPi forum "PREEMPT_RT performance on Raspberry Pi 5" (page returned 404 on fetch 2026-09-23). — [LinuxCNC](https://forum.linuxcnc.org/9-installing-linuxcnc/54969-rpi-5-with-6-12-preempt-rt-using-posix-non-realtime); [RPi forum t=387261](https://forums.raspberrypi.com/viewtopic.php?t=387261); [RPi forum t=382231](https://forums.raspberrypi.com/viewtopic.php?t=382231)
- Community RT build scripts: remusmp/rpi-rt-kernel; by/RT-Kernel (64-bit RT kernel for Pi). — [remusmp](https://github.com/remusmp/rpi-rt-kernel); [by/RT-Kernel](https://github.com/by/RT-Kernel)
- Academic assessment of RT capabilities of Pi (OSPERT 2024 workshop paper). — [paper PDF](https://antonio.paolillo.be/publications/workshops/ecrtsOspert2024_dewit_rtlinux_paper.pdf)

### Inferences
- For DJ playback at ~5–10 ms buffers, `preempt=full` + `threadirqs` + rtirq-style IRQ priorities + performance governor on the stock kernel is likely sufficient and avoids maintaining a custom kernel; PREEMPT_RT is an option if xruns persist (PiFlex keeps it optional).
- Kernel 6.18 in current RPi OS means PREEMPT_RT can be enabled via Kconfig without out-of-tree patches (mainline since 6.12) — a custom `linux-image-rpi-2712` build with `CONFIG_PREEMPT_RT=y` is feasible in rpi-image-gen/pi-gen, but it forfeits apt kernel updates.

### Gaps
- No cyclictest latency numbers for Pi 5 retrieved (forum page 404).
- Did not confirm whether Raspberry Pi publishes an official `-rt` flavour package (search found none).
- Did not verify whether `threadirqs` is still harmful on Pi 5 (only Pi 3 panic is documented).

## Audio stack (ALSA vs JACK vs PipeWire), latency tuning

### Takeaway
Both Pi DJ appliances found (mixxx-pi-gen, PiFlex) favour a lean stack; PiFlex explicitly runs Mixxx/BiteDJ on direct ALSA without PipeWire/PulseAudio plus CPU/IRQ affinity and FIFO priority tuning. Hard latency/xrun numbers for Pi 5 + USB class-compliant DJ controllers were not found in this pass.

### Cited Findings
- PiFlex: "Direct ALSA operation without a PulseAudio or PipeWire server"; "CPU/IRQ tuning for BiteDJ audio and the FLX6 USB device"; acceptance requires "four-channel ALSA reconnection" and 30 min two-deck zero-xrun test; diagnostics capture "CPU affinity, FIFO priorities, temperature, throttling, and power state". — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md)
- mixxx-pi-gen: `preempt=full` and performance CPU governor by default. — [README](https://github.com/fayaaz/mixxx-pi-gen)
- Mixxx wiki "Adjusting Audio Latency" (general Linux guidance). — [Mixxx wiki](https://github.com/mixxxdj/mixxx/wiki/Adjusting-Audio-Latency)
- Mixxx issue #16077 "Support Lower Latency Setting of Audio Interfaces". — [GitHub issue](https://github.com/mixxxdj/mixxx/issues/16077)
- Mixxx forum thread on installing rtirq. — [Mixxx discourse](https://mixxx.discourse.group/t/how-to-install-rtirq/17502)
- Pi 5 USB audio issue with 176.4/352.8 kHz playback (raspberrypi/linux #5759) — high-rate edge case, not relevant at 44.1/48 kHz. — [GitHub issue](https://github.com/raspberrypi/linux/issues/5759)
- PiPedal (Pi guitar-effects app) maintains an audio-interface compatibility discussion — useful proxy for Pi 5 USB interface behaviour. — [pipedal #329](https://github.com/rerdavies/pipedal/discussions/329)

### Inferences
- Recommended baseline: Mixxx with PortAudio/ALSA direct to the controller's `hw:` device (the FLX-10's built-in interface), no PipeWire session server in the kiosk; rtirq or manual `chrt` of the xhci IRQ thread under `threadirqs`/`preempt=full`; performance governor; pin Mixxx engine away from the core handling USB IRQs (PiFlex pattern). JACK/PipeWire add value only if routing to other apps (e.g., streaming) is required.
- A DJ controller's 4-channel USB interface (master + headphones) must be opened as a single 4-channel device in Mixxx; PiFlex's "four-channel ALSA reconnection" gate indicates hot-replug handling is a real concern.

### Gaps
- No measured buffer sizes/xrun rates for Pi 5 with Mixxx found; no PipeWire vs ALSA comparison on Pi 5 found. Mark as open test items.

## Display and kiosk

### Takeaway
Touch Display 2 comes in 5" and 7" (720x1280, 5-point, 2-lane DSI) and, since 2026-07-22, a 10" 1200x1920 ten-point variant that needs 4-lane DSI and is Pi 5-only. Both Mixxx-appliance projects use sway as the kiosk compositor with Qt6 on Wayland and report working OpenGL waveforms.

### Cited Findings
- Touch Display 2 7" (Nov 2024, $60) and 5" (Aug 2025, $40): 720x1280 (native portrait), 5-point capacitive, MIPI DSI, 500 cd/m², powered from GPIO header 5V; in production until at least Jan 2030. — [CNX Software](https://www.cnx-software.com/2025/08/18/raspberry-pi-touch-display-2-gets-40-5-inch-variant-with-1280x720-resolution/)
- Touch Display 2 10" (announced 2026-07-22, $80): 1200x1920, native portrait, 10-finger touch, needs four DSI data lanes, powered from the host Pi, requires updated OS and EEPROM on Pi 5; "not compatible with Raspberry Pi 4 or earlier". Rotation via Control Centre "Screens" tab. — [Raspberry Pi news](https://www.raspberrypi.com/news/a-new-10-raspberry-pi-touch-display-2-available-now-at-80/)
- PiFlex runs the 10" in landscape at 1920x1200 under sway. — [PiFlex README](https://github.com/xsploit/PiFlex)
- mixxx-pi-gen v1.2: "Install qt6-wayland so wayland is used instead of falling back to X" — i.e. Mixxx 2.5 (Qt6) runs natively on Wayland/sway on Pi; "Working OpenGL waveforms" claimed. — [Releases](https://github.com/fayaaz/mixxx-pi-gen/releases); [README](https://github.com/fayaaz/mixxx-pi-gen)
- Mixxx issue #17113: crash (SIGSEGV) during waveform-type change inside fcitx5-qt QWindow teardown on Wayland — an input-method plugin interaction to avoid in kiosks. — [GitHub issue](https://github.com/mixxxdj/mixxx/issues/17113)
- Mixxx 2.5 moved to Qt6. — [AlternativeTo](https://alternativeto.net/news/2024/12/mixxx-2-5-brings-qt6-bpm-undo-enhanced-library-management-and-new-effects)

### Inferences
- sway (or cage for single-app) is the proven path; labwc (RPi OS default) should also work but is unproven for Mixxx kiosk in sources found. Qt EGLFS (no compositor) is not documented for Mixxx and is risky because Mixxx uses multiple top-level windows/dialogs.
- Exclude fcitx5 / QT_IM_MODULE in the kiosk environment; use a Wayland virtual keyboard (wvkbd as in mixxx-pi-gen, "wvkeyboard") instead.
- For a touch UI on an FLX-10 build: 7" 720x1280 is cramped for Mixxx skins (hence small-screen skins in mixxx-pi-gen); the 10" 1920x1200 is the natural fit on Pi 5.

### Gaps
- V3D 7.1 GL/GLES versions and which Mixxx waveform renderers (GLSL/RGB/"Simple"/QPainter) are fastest on Pi 5 were not verified in this pass.
- Qt multi-touch behaviour in Mixxx widgets on Wayland not researched; HDMI/Waveshare panels not covered.

## Performance, storage, appliance hardening, power

### Takeaway
Direct Pi 5 Mixxx performance numbers were not found; PiFlex targets a 4 GB Pi 5 for two decks. Power is well documented: only a 5 A (27 W) PD supply unlocks 1.6 A total USB current, otherwise 600 mA. Raspi-config's overlay FS on Trixie makes all mounted partitions read-only (open issue), relevant to music-library/database storage. rpi-image-gen (Mar 2025) is Raspberry Pi's newer declarative image builder and is already used for a DJ appliance (PiFlex).

### Cited Findings
**Power**
- "The Raspberry Pi 5 provides 1.6A of power to downstream USB peripherals when connected to a power supply capable of 5A at +5V (25W). When connected to any other compatible power supply, the Raspberry Pi 5 restricts downstream USB devices to 600mA." Check with `vcgencmd get_config usb_max_current_enable`; use an externally powered hub for higher needs. — [RPi documentation (power-supplies.adoc)](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/raspberry-pi/power-supplies.adoc)
- Raspberry Pi USB PD white paper on Pi 5. — [RP-009856 PDF](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-009856-WP-1-USB%20Power%20delivery%20on%20Raspberry%20Pi%205.pdf); 27W PSU brief (Oct 2023) — [RP-008245 PDF](https://pip.raspberrypi.com/documents/RP-008245-DS-27w-usb-c-power-supply-product-brief.pdf)
- 10" Touch Display 2 is "powered directly from the host Raspberry Pi" (adds to the 5 V budget). — [Raspberry Pi news](https://www.raspberrypi.com/news/a-new-10-raspberry-pi-touch-display-2-available-now-at-80/)

**Read-only root**
- Trixie raspi-config (v20250918) overlay FS makes additional fstab partitions (e.g. /storage) read-only too; issue opened 2025-10-25, open with no documented fix. — [raspi-config #288](https://github.com/rpi-distro/raspi-config/issues/288)
- Related: Bookworm feedback issue "Enabling Read Only File System changes all connected filesystems to read only" and raspi-config PR #225 proposing `/etc/overlayroot.local.conf` instead of cmdline.txt. — [bookworm-feedback #137](https://github.com/raspberrypi/bookworm-feedback/issues/137); [raspi-config PR #225](https://github.com/RPi-Distro/raspi-config/pull/225)

**Image builders**
- rpi-image-gen announced by Raspberry Pi (~2025-03-21/26) as "a tool to generate highly customised software images for Raspberry Pi devices". — [Raspberry Pi news](https://www.raspberrypi.com/news/introducing-rpi-image-gen-build-highly-customised-raspberry-pi-software-images/); [GitHub](https://github.com/raspberrypi/rpi-image-gen); [LWN](https://lwn.net/Articles/1015059/); [Hackaday 2025-03-26](https://hackaday.com/2025/03/26/build-customized-raspberry-pi-os-images-with-rpi-image-gen/); [Phoronix](https://www.phoronix.com/news/Raspberry-Pi-rpi-image-gen)
- PiFlex uses rpi-image-gen v2.6.0 with YAML config, `trixie-minbase` base, custom layer, first-boot root expansion, builds under WSL; mixxx-pi-gen uses pi-gen stages. — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md); [mixxx-pi-gen](https://github.com/fayaaz/mixxx-pi-gen)

**Updates / media**
- PiFlex: app-level update bundles with SHA-256 + verified rollback (not A/B OS updates); fayaaz v1.0 ships udisks for USB mounting. — [PiFlex OS guide](https://github.com/xsploit/PiFlex/blob/main/os/README.md); [Releases](https://github.com/fayaaz/mixxx-pi-gen/releases)

### Inferences
- Plan for the official 27 W PSU (or a 5 V/5 A PD source) as mandatory; an FLX-10 is typically self-powered from its own adapter, so USB budget mainly matters for USB sticks/SSDs + touchscreen — but verify FLX-10 draw.
- For power-cut safety, prefer a custom design (read-only root via overlayroot or A/B with RAUC/SWUpdate) over raspi-config's toggle, and keep the Mixxx database/settings on a separate writable partition with journaling (ext4 `data=journal` or f2fs) — the raspi-config overlay currently breaks that on Trixie.
- rpi-image-gen (minbase, declarative layers) is better suited than pi-gen for a lean appliance; Yocto/Buildroot offer stronger reproducibility/OTA (meta-rauc/mender) at much higher engineering cost and would require building Mixxx + Qt6 recipes.

### Gaps
- No Pi 5 Mixxx CPU-load, 4-deck, waveform FPS, or analysis-speed (BPM/key) benchmarks found; no Pi 5 thermal data under Mixxx.
- NVMe (M.2 HAT+) vs SD vs USB SSD comparison, exFAT/NTFS/HFS+ automount specifics, and boot-to-app timing were not researched in this pass.
- RAUC/Mender/SWUpdate specifics for Pi 5 and Yocto meta-raspberrypi / Buildroot Pi 5 support not verified.
