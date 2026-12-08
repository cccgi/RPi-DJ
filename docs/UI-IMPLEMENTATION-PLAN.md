# Dual-display DJ UI and FLX10 browser plan

> **Superseded for display hardware and FLX-10 Browse controls (2026-09-30).** See [the display profiles and dual-Browse execution plan](../plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md). The fixed 7-inch interface and single-encoder assertions below are historical and must not be used for implementation or acceptance. Exact left/right MIDI identities require independent capture on the user's FLX-10.

## Product contract

The 7-inch DSI panel is a fixed 800x480 performance view. It must never use a
skin whose minimum size exceeds that geometry. The 15-inch HDMI panel is a
fixed 1080x1920 portrait library view. Both displays belong to one Mixxx
process, one library, one controller manager, and one audio engine.

The browser is a single shared Mixxx library selection. The hardware does not
own separate A and B cursors: the selected row is shared, while the explicit
Load A and Load B buttons decide which deck receives that row. This prevents a
controller action and the visible portrait list from ever drifting apart.

## Canonical browser layout and navigation

The supplied Rekordbox Browser screenshot is the workflow reference. The
portrait browser has two permanent panes:

* **Left pane: Sources and folders.** It contains Internal Music, each mounted
  USB drive, All Tracks, playlists, crates, and nested playlist folders. The
  highlighted node is the active source. Folder nodes are navigation only;
  playlist and filesystem nodes supply the right pane.
* **Right pane: tracks and metadata.** It shows the tracks beneath the active
  left-pane node. Its columns are artwork/preview, title and artist, BPM, key,
  duration, rating, colour/tag, and loaded/playing deck indicators. It never
  becomes a second independent library.

The Browse encoder moves the shared highlight within the focused pane. `View`
always advances from the selected left node into its right-pane track table.
`Back` always reverses that path: tracks -> the same selected playlist or
folder node -> its parent folder -> each remaining ancestor -> the root source.
At root it is a no-op. Thus, the controller can traverse a deep playlist folder
tree or the Internal/USB filesystem without touch input, then return to the
track table to choose and Load A or Load B.

## FLX10 hardware contract

The deployed mapping was inspected on the Pi on 2026-09-25. These are the
actual MIDI bindings in `Pioneer-DDJ-FLX10.midi.xml`; future mapping changes
must retain them unless a recorded MIDI capture proves a hardware revision
differs.

| Physical control | MIDI | Existing Mixxx control | Required appliance behaviour |
| --- | --- | --- | --- |
| Browse encoder rotate | `0xB6 / 0x40` | `[Library] MoveVertical` | Move exactly one visible shared selection per detent in the focused pane. The portrait track row scrolls into view within 100 ms. |
| Load A | `0x96 / 0x46` | `[Channel1] LoadSelectedTrack` | Load the selected track to Deck A only. Obey `ProtectedLoad=1`; a protected deck must remain unchanged. |
| Load B | `0x96 / 0x47` | `[Channel2] LoadSelectedTrack` | Load the selected track to Deck B only. Obey `ProtectedLoad=1`; a protected deck must remain unchanged. |
| Back | `0x96 / 0x65` | `[Library] MoveFocusBackward` | Return from a playlist's tracks to that playlist's entry in the tree, then select its parent folder on the next press. It must never load, eject, or stop a track. |
| View | `0x96 / 0x7A` | `[Library] MoveFocusForward` | Move focus one level toward the track table. If HDMI is present, raise and focus the portrait browser; otherwise show the 7-inch browser overlay. It must never create a dialog. |

The controller therefore has one central Browse section and two deck-specific
load actions. Do not repurpose the encoder press as a deck load: the FLX10
already supplies clear, independent Load A/B controls, and using both patterns
would make accidental loads likely.

## Deterministic browser state machine

Implement browser navigation in the in-process Mixxx library window using this
state machine. It is the source of truth for both physical controls and touch.

| Current focus | Input | Next state / observable result |
| --- | --- | --- |
| Track table | Browse clockwise/counter-clockwise | Select next/previous eligible row and scroll it fully into view. |
| Playlist tree | Browse clockwise/counter-clockwise | Select next/previous tree item; do not alter the selected track. |
| Playlist track table | Back | Focus the playlist tree and select the same playlist that supplied the displayed tracks. Preserve the selected track and its scroll position. |
| Playlist tree, playlist selected | Back | Select that playlist's parent folder. Do not alter a loaded deck. |
| Playlist tree, folder selected | Back | Select that folder's parent folder. Do not enter or collapse the folder. |
| Playlist tree, top-level source selected | Back | No-op. |
| Search field with nonempty query | Back | Clear the query, restore its pre-search library source and selected row, then apply the ordinary Back transition for the restored source. |
| Playlist tree | View | Enter the selected source, focus the track table, select the first row only when no prior row can be restored. |
| Track table | View | Keep track-table focus and raise the portrait browser; no-op if already visible. |
| Any state | Load A / Load B | Invoke the respective existing `LoadSelectedTrack` control; retain selection and browser focus. |
| Any state | FLX10 disconnect/reconnect | Preserve the Mixxx selection and window state. Do not reset focus, close either display, or synthesize a load. |

`View` is a focus-and-visibility action, not a modal window launcher. The
browser owns a `visible` flag and Sway places that existing in-process window
on HDMI when available. The fallback is the fixed-size 7-inch browser overlay.

## Display architecture

### 7-inch performance view

Replace the present LateNight skin, which requires 1280x668, with a forked
legacy XML skin derived from LateNightMini or Pioneered and locked to 800x480.
The view contains two deck strips, transport, BPM/key, cue status, concise
waveforms, mixer/EQ state, and one large browser-status affordance. It does
not show a permanent track table. Decks 3/4 are a later page selected by FLX10
deck-layer controls.

Acceptance: no clipping at 800x480, touch targets at least 44 logical pixels,
and all modal dialogs are disabled or routed to a recoverable setup screen.

### 15-inch portrait browser

Replace `library_display.py` with an auxiliary Mixxx `QWidget` window in the
same process. Reuse Mixxx's library models and selection model rather than
opening `mixxxdb.sqlite` from another process.

Layout at 1080x1920:

* Header: active playlist, search state, track count, and a permanent
  `BROWSE` / `TREE` focus indicator.
* Left 300px: All Tracks, History, Crates, Playlists, and filesystem sources.
  The focus item uses a blue edge treatment.
* Centre/right: 26--32 high-contrast rows, with 28px primary title and 20px
  secondary artist/label text.
* Columns: load/played marker, artwork or compact waveform preview, title and
  artist, BPM, key, duration, rating, colour/tag, and optional year/genre.
* Selected row: blue fill. Loaded-to-A and loaded-to-B markers remain visible;
  playing rows use a distinct green text/icon treatment.
* Footer: `BROWSE = select`, `BACK = tree/search back`, `VIEW = tracks`,
  `LOAD A/B = load selected`.

Waveform preview and artwork are cached and disabled automatically under memory
pressure; metadata, selection, and load controls remain available.

## Implementation sequence

1. **Lock the MIDI evidence.** Capture press and release events for Browse,
   Load A, Load B, Back, View, and shift-modified variants from the connected
   FLX10. Store the capture as a versioned fixture. Reject a mapping deployment
   if it differs from the table above without an explicit compatibility note.
2. **Restore and fork the mapping without changing identities.** The deployed
   `Pioneer-DDJ-FLX10-script.js` is currently zero bytes, so restore its
   versioned source before enabling any XML entries that use `script-binding`.
   Keep the XML control objects above. Add browser bridge code only where it is
   needed to notify the browser window of visibility/focus and to rate-limit
   encoder repaint work. It must not emulate keyboard input or write SQLite.
3. **Create the browser bridge.** In the Mixxx fork, expose the existing
   library selection and focused-pane state to the auxiliary QWidget. Every
   controller and touch action calls the same bridge method, then the view
   subscribes to model signals to repaint.
4. **Build the portrait browser.** Implement the two-pane tree/table widget,
   table columns, large typography, loaded/playing indicators, and the HDMI
   placement rule. The 7-inch overlay uses the same bridge and model.
5. **Add protected-load feedback.** If Mixxx rejects a load because a deck is
   playing, leave the row selected and show a nonmodal 2-second `Deck A/B is
   protected` banner in both views.
6. **Run hardware acceptance.** Verify every state-machine row with both HDMI
   present and absent, then repeat after FLX10 sleep/wake. The Mixxx process
   and both display states must survive controller loss.

## Non-negotiable verification

* The library window must not write Mixxx's SQLite database outside Mixxx.
* A controller disconnect may degrade audio but may not remove either display.
* No hidden modal may block startup; every startup dialog is an acceptance
  failure.
* One encoder detent changes one visible selection within 100 ms; Load A/B
  target only their own deck and respect `ProtectedLoad=1`.
* Back and View never alter transport state or load a track.
* The 2GB profile must run with no swap activity during the library benchmark.

## Network media ingest and SMB contract

Expose one authenticated SMB share, `RPi-DJ Music`, rooted at
`/srv/rpi-dj-music`. It presents this stable layout:

| Shared path | Purpose |
| --- | --- |
| `Internal/` | Music held on the Pi's internal storage. |
| `USB/<volume-label>-<uuid>/` | A mounted removable drive; the UUID keeps the browser source stable when it is reconnected. |
| `.incoming/` | Private staging area for network copies. It is hidden from Mixxx and ordinary SMB browsing. |

Samba uses an authenticated non-root account, disables guest access and SMB1,
and grants group-writable files (`0664`) and directories (`0775`) to the
performance account. The SMB service must start after local storage mounts,
but Mixxx must not wait for a removable drive or for a network client.

Network copies enter `.incoming/`. A local ingest service accepts only regular
supported media files after an `IN_CLOSE_WRITE` or rename event and a stable
size check, then atomically moves each completed file into `Internal/` or the
selected USB volume. It asks Mixxx's in-process library bridge to refresh only
that destination directory; it never writes the Mixxx database. The new track
must appear in its active Browser source within 10 seconds of the completed
move. A partial copy, unsupported file, or failed scan remains out of the
browser and is reported in the appliance log.

Mounted `Internal/` and each `USB/*` directory are registered Mixxx music
directories. On USB removal the left-pane node becomes unavailable and tracks
are retained as missing library entries; playlists and analysis data are never
deleted. On reconnection, the UUID-matched node is restored and refreshed.
