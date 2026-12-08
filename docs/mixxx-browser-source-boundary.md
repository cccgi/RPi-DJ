# Mixxx Browser Source Extension Boundary Audit

Decision: supported

## 1. Upstream Class & Ownership Audit

Mixxx 2.5.0 upstream source (pinned commit `9d2f6f67d457389c4d3b9db11789939e6f809c5f`) was audited against the installed appliance binary (`93e835d1471fac0d985781f38e2e40889620d34601a2b2563227767ace60142f`).

### 1.1 Core Classes and Files
* **Main Window Creation**:
  - `src/mixxxmainwindow.h` / `src/mixxxmainwindow.cpp`: `MixxxMainWindow` inherits `QMainWindow`. Instantiated on application startup, coordinates top-level views and skin parsing.
* **Core Services & Library Lifecycle**:
  - `src/coreservices.h` / `src/coreservices.cpp`: `CoreServices` owns `std::shared_ptr<Library> m_pLibrary` and `PlayerManager`. Ensures a single unified library and track collection instance across the lifetime of the process.
* **Library Management & Models**:
  - `src/library/library.h` / `src/library/library.cpp`: `Library` (inherits `QObject`) owns `parented_ptr<SidebarModel> m_pSidebarModel` and `m_pLibraryControl`.
  - Exposes `bindSidebarWidget(WLibrarySidebar*)` and `bindLibraryWidget(WLibrary*, KeyboardEventFilter*)`.
  - Re-emits feature signals like `showTrackModel(TrackModel*)` to registered table views.
* **Navigation Tree & Sidebar View**:
  - `src/widget/wlibrarysidebar.h` / `src/widget/wlibrarysidebar.cpp`: `WLibrarySidebar` inherits `QTreeView` and `WBaseWidget`. Consumes `SidebarModel`.
  - `src/library/sidebarmodel.h` / `src/library/sidebarmodel.cpp`: `SidebarModel` inherits `QAbstractItemModel`. Manages tree items for crates, playlists, internal files, and removable USB directories.
* **Track Table & Selection**:
  - `src/widget/wtracktableview.h` / `src/widget/wtracktableview.cpp`: `WTrackTableView` inherits `WLibraryTableView` (`QTableView`). Manages track row rendering, single-row selection via standard Qt `QItemSelectionModel`, and loading tracks to decks via `loadSelectedTrackToGroup(group, play)`.
  - `src/widget/wlibrary.h` / `src/widget/wlibrary.cpp`: `WLibrary` inherits `QStackedWidget`. Houses `WTrackTableView` and other registered views under view keys (e.g. `m_sTrackViewName`).
* **Hardware & Control Object Mapping**:
  - `src/library/librarycontrol.h` / `src/library/librarycontrol.cpp`: `LibraryControl` binds:
    - `[Library] MoveVertical`: ControlEncoder for vertical item navigation in the focused widget (sidebar or track table).
    - `[Library] MoveFocusForward`: ControlPushButton moving focus forward (Sidebar -> Tracks Table).
    - `[Library] MoveFocusBackward`: ControlPushButton moving focus backward (Tracks Table -> Sidebar).
    - `[Channel1] LoadSelectedTrack` & `[Channel2] LoadSelectedTrack`: Triggers `slotLoadSelectedTrackToGroup(group, false)` on the active `WTrackTableView`.

---

## 2. In-Process Shared Library Window Architecture

### 2.1 Single Model / Dual View Architecture
Rather than running a separate process or querying `mixxxdb.sqlite` from an external viewer (which would violate SQLite concurrency invariants and create database locks), the portrait browser is implemented as an auxiliary in-process top-level `QWidget` window (`app_id: rpi-dj-browser`).

1. **Qt Model Sharing**:
   - Both `SidebarModel` and `TrackModel` are standard `QAbstractItemModel` subclasses.
   - Qt model/view architecture natively supports multiple views observing a single model.
   - The auxiliary portrait browser instantiates an auxiliary `WLibrarySidebar` (or synchronized `QTreeView`) and auxiliary `WTrackTableView` connected to the exact same `m_pSidebarModel` and active `TrackModel`.
2. **Selection Model Synchronization**:
   - Selection transitions emitted by physical controller detents (`B6/40`, `96/65`, `96/7A`) route directly through `LibraryControl` on the Qt GUI thread.
   - Both views share selection state or subscribe to selection changed signals, maintaining byte-for-byte state alignment with `tools/browser_navigation.py`.
3. **No Cross-Thread GUI Access**:
   - All GUI updates and model index changes execute exclusively on the Qt GUI thread.
   - Ingest refresh events dispatched from worker threads or file monitors are delivered via Qt queued signal/slot connections (`Qt::QueuedConnection`).

---

## 3. Queued Refresh API (B.5 Ingest Integration)

The background media ingest service (`tools/media_ingest.py`) appends refresh records to `/run/rpi-dj/media-refresh.jsonl`:
```json
{"schema_version": 1, "kind": "refresh_directory", "path": "/srv/rpi-dj-music/Internal", "completed_monotonic_ns": 1234567890}
```

The in-process portrait browser bridge consumes this queue safely:
1. **File Watcher Seam**: A `QFileSystemWatcher` observes `/run/rpi-dj/media-refresh.jsonl`.
2. **Path Verification**: Paths are validated to strictly reside within `/srv/rpi-dj-music` and contain no traversal (`..`) or control characters.
3. **Targeted Refresh**: Mixxx refreshes only the specified directory via `TrackCollectionManager::startDirectoryScan(path)`, avoiding expensive full-library scans.
4. **Atomic Acknowledgment**: Processed records are acknowledged via queue truncation or line-offset tracking.

---

## 4. HDMI Display Topology & Fallback

* **HDMI Connected (1080x1920)**:
  - Sway places `rpi-dj-browser` fullscreen on `HDMI-A-1`.
  - Mixxx main window remains fullscreen on `DSI-2` (800x480).
* **HDMI Disconnected / Sleep**:
  - `QGuiApplication::screenRemoved` detects display disconnection.
  - The portrait browser window is hidden.
  - View commands (`0x96 / 0x7A`) trigger the fallback 800x480 library overlay on `DSI-2` without crashing or restarting Mixxx.
  - Upon reconnection of HDMI, the portrait browser window is restored with identical selection and scroll position.

---

## 5. Architectural Ownership Diagram

```mermaid
graph TD
    CS[CoreServices] -->|owns| L[Library]
    L -->|owns| SM[SidebarModel]
    L -->|owns| LC[LibraryControl]
    L -->|manages| TM[TrackModel]

    MMW[MixxxMainWindow (DSI-2 800x480)] -->|embeds| WL[WLibrary / 2-Deck Skin]
    WL -.->|observes| SM
    WL -.->|observes| TM

    PBW[PortraitBrowserWindow (HDMI-A-1 1080x1920)] -->|embeds| PW_Tree[Portrait WLibrarySidebar]
    PBW -->|embeds| PW_Table[Portrait WTrackTableView]
    PW_Tree -->|observes| SM
    PW_Table -->|observes| TM

    FLX10[Pioneer DDJ-FLX10 Hardware] -->|MIDI 0xB6/40, 0x96/65, 0x96/7A| LC
    LC -->|updates focus & selection| SM
    LC -->|updates focus & selection| TM
    LC -->|LoadSelectedTrack 0x96/46, 0x96/47| DECK[Channel 1 / Channel 2 Decks]

    INGEST[rpi-dj-media-ingest] -->|writes /run/rpi-dj/media-refresh.jsonl| Q[Refresh Queue]
    PBW -->|QFileSystemWatcher| Q
    Q -->|scans specific directory| L
```

---

## 6. Exact Mutation List for Ticket [P.2]

1. `src/library/library.h` / `src/library/library.cpp`:
   - Expose accessor for `SidebarModel*` and `TrackModel*` for auxiliary views.
   - Expose directory-targeted refresh slot `slotRefreshDirectory(const QString& path)`.
2. `src/library/librarycontrol.h` / `src/library/librarycontrol.cpp`:
   - Wire state navigation seamlessly across auxiliary views.
3. `src/mixxxmainwindow.h` / `src/mixxxmainwindow.cpp`:
   - Initialize and manage lifetime of `PortraitBrowserWindow` top-level widget.
   - Handle display connect/disconnect signals.
4. `src/widget/wportraitbrowser.h` / `src/widget/wportraitbrowser.cpp` (New in patch):
   - Two-pane portrait widget layout (300px tree left, track table right).
   - High contrast 28px/20px typography, focus indicator, and queue file observer.
