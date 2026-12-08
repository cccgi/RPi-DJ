# Storage, Media Ingestion & Rekordbox Compatibility
**Owner Agent**: Hermes (Library Management & Storage Integration Engineer)

## Mission
Enable DJs to plug in any standard Rekordbox-formatted USB drive (FAT32, exFAT, or HFS+) and immediately browse playlists, view pre-rendered waveforms, and trigger hot-cues without requiring laptop re-analysis.

## File Format Support

| Format | Origin | Structure | Ingestion Method |
| :--- | :--- | :--- | :--- |
| `PIONEER/rekordbox/export.pdb` | Rekordbox v5 & legacy CDJ export | Proprietary DeviceSQL binary database | Native Mixxx Pioneer importer |
| `PIONEER/rekordbox/exportLibrary.db` | Rekordbox v6 / v7 / CDJ-3000 | SQLCipher-encrypted SQLite | Python sidecar using `pyrekordbox` / `rbox` |
| `PIONEER/USBANLZ/PNA****.DAT` | Rekordbox track analysis | Binary ANLZ chunk stream (waveforms, beatgrids) | Ingested directly into Mixxx waveform cache |
| `PIONEER/MySetting.DAT` | User hardware preferences | Binary config block | Maps user preferences (fader curves, vinyl mode) |

## Automount & Lifecycle Daemon (`rpi-dj-storage-daemon`)
1. **Udev Detection**: Udev rule monitors USB block device insertion (`ID_BUS=usb`).
2. **Mounting**: Auto-mounts the partition under `/media/dj-usb-[UUID]` with read-optimized caching options (`noatime`).
3. **Database Detection & Sync**:
   - Inspects partition for `PIONEER/rekordbox/`.
   - Triggers Mixxx's Rekordbox rescan or fires the `pyrekordbox` extraction service.
   - Synchronizes playlists, cue points, and memory loops into Mixxx's internal library.
4. **Safe Eject Protocol**:
   - Hardware or touch UI "Eject USB" button flushes dirty filesystem buffers and unmounts cleanly, providing visual on-screen confirmation before safe physical removal.
