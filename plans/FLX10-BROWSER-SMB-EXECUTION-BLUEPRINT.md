# FLX10 Browser and SMB execution blueprint — revision 1

> **Partial supersession (2026-09-30):** The SMB/media-path portions remain reference material. The asserted single Browse encoder, frozen `B6/40` as complete coverage, two-deck-only load behavior, and fixed 7-inch display are obsolete. Use [the current display/dual-Browse execution plan](DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md) and its MIDI evidence gate before assigning controller or display work.

## Scope and authority

This plan implements the screenshot-aligned browser and writable network-media
path. It is an additive plan: [EXECUTION-BLUEPRINT.md](EXECUTION-BLUEPRINT.md)
continues to govern audio, device identity, profile locks, and the non-root
performance session.

The installed checkout is `/srv/rpi-dj`. Workers may modify only the paths in
their assigned ticket. The target appliance runs all interactive Mixxx code as
`dj`; root is used only by the reviewed installer to install packages and unit
files. The source-of-truth library is Mixxx's model and database. No browser,
SMB, or ingest worker may open, write, or replace `mixxxdb.sqlite`.

### Required final behaviour

```text
Left pane: Internal / USB / playlists / folders     Right pane: selected node's tracks
Browse: move one shared highlight in focused pane   View: left pane -> right pane
Back: tracks -> same node -> parent -> root         Load A/B: selected right-pane track -> Channel 1/2
```

`Browse` is MIDI `B6/40`; `Load A` is `96/46`; `Load B` is `96/47`; `Back` is
`96/65`; `View` is `96/7A`. These observed bindings are immutable in this
revision. The Browser must remain visible and preserve selection when the FLX10
sleeps or disconnects.

### Execution order

```text
B.1 -> B.2 -> B.3 -> B.4 -> B.5 -> B.6
                         \-> B.7 -> B.8
P.1 -> P.2 -> P.3 -> B.9
B.4, B.6, B.8, B.9 are tests and may run in parallel with their implementation
ticket only after their contract ticket is complete.
```

`P.*` tickets are principal-only because they change upstream Mixxx C++/Qt
ownership and build integration. A cheap agent must stop and report blocked if
given a `P.*` ticket. All `B.*` tickets are suitable for one narrow agent.

```markdown
### Ticket [B.1]: Freeze browser and SMB contract

- **Ticket Objective**: Create the closed JSON contract that defines browser navigation, media paths, SMB visibility, and ingest timing.
- **Target File Paths**: `/srv/rpi-dj/spec/browser-smb-contract.json`
- **Context & Prerequisites**: Read `/srv/rpi-dj/docs/UI-IMPLEMENTATION-PLAN.md`, `/srv/rpi-dj/spec/contracts.json`, and `/srv/rpi-dj/config/appliance.env`; do not modify them.
- **Strict Logic & Implementation Rules**: Use JSON Schema draft 2020-12 with `additionalProperties:false` on every object. Require `schema_version:1`, `music_root:"/srv/rpi-dj-music"`, `incoming_dir:"/srv/rpi-dj-music/.incoming"`, `internal_dir:"/srv/rpi-dj-music/Internal"`, `usb_dir:"/srv/rpi-dj-music/USB"`, `share_name:"RPi-DJ Music"`, `ingest_stable_seconds:5`, `browser_visibility_seconds:10`, and the five exact MIDI status/data pairs in the scope section. Define `BrowserState` as `{focus:"tree"|"tracks",active_node_id:string,selected_track_id:string|null,ancestry:string[],search_query:string}`. Define an `IngestResult` with `status:"accepted"|"ignored"|"deferred"|"failed"`, `source_path`, `destination_path|null`, and nonempty `reason_code` for all non-accepted statuses. Reject paths containing `..`, control characters, or a path outside `music_root`. No defaults, comments, example passwords, or permissive `additionalProperties`.
- **Expected Input/Output Contract**: A valid standalone JSON Schema. Its `$id` is `https://rpi-dj.local/schema/browser-smb-contract-1.json`; schema validation accepts the canonical fixture supplied by B.2 and rejects an unknown field.
- **Automated Verification Command**: `python3 -c "import json; p='/srv/rpi-dj/spec/browser-smb-contract.json'; d=json.load(open(p)); assert d['$schema']=='https://json-schema.org/draft/2020-12/schema'; assert d['additionalProperties'] is False; assert d['properties']['schema_version']['const']==1"`
- **Intermediator Audit Rubric**: Verify every literal path and MIDI byte; reject a password, a database path, broad path regexes, unknown-object allowance, or an implied deck-specific browser cursor.
- **Self-Correction & Fallback Routine**: On JSON parse or schema failure, return only the validator error and the smallest invalid instance to the worker. If a required operating-system fact is unknown, stop with `CONTRACT_FACT_UNRESOLVED`; do not substitute a guessed package, mount option, or device name.
```

```markdown
### Ticket [B.2]: Test the pure browser navigation state machine

- **Ticket Objective**: Write offline tests that lock the two-pane Browse, Back, View, and Load A/B behaviour before implementation.
- **Target File Paths**: `/srv/rpi-dj/tests/test_browser_navigation.py`
- **Context & Prerequisites**: B.1; the canonical browser rules in `/srv/rpi-dj/docs/UI-IMPLEMENTATION-PLAN.md`; no Pi, MIDI, Mixxx, database, or display access.
- **Strict Logic & Implementation Rules**: Import only `tools.browser_navigation`. Cover: root folder Back no-op; View of a tree playlist enters tracks; Back from tracks selects the same playlist; Back from playlist selects parent; repeated Back reaches root; Browse changes exactly one item per signed detent; Browse never changes deck target; Load A emits only `Channel1/LoadSelectedTrack`; Load B emits only `Channel2/LoadSelectedTrack`; Load is rejected with no selected track; search Back clears search and then applies the ordinary Back transition; disconnect/reconnect preserves a serialized state byte-for-byte. Assert every transition returns a new immutable state and a command list; do not assert implementation-private variables.
- **Expected Input/Output Contract**: `unittest` tests with a static fixture tree: `root -> EDM -> Festivals -> FP 2026`, plus `Internal` and `USB/Example-uuid`. Command dicts are exactly `{"group":"[Library]","key":"MoveVertical","value":-1|1}`, `{"group":"[Library]","key":"MoveFocusBackward"|"MoveFocusForward","value":1}`, or `{"group":"[Channel1]"|"[Channel2]","key":"LoadSelectedTrack","value":1}`.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_browser_navigation`
- **Intermediator Audit Rubric**: Reject skipped tests, tests requiring live Mixxx, a fake implementation embedded in the test, tests that accept an arbitrary number of encoder steps, or omission of the exact tracks -> node -> parent sequence.
- **Self-Correction & Fallback Routine**: If imports fail because B.3 has not landed, report `DEPENDENCY_B3_PENDING` and retain the test unchanged. If an expected transition is disputed, the principal changes B.1 first, then updates the test and implementation together.
```

```markdown
### Ticket [B.3]: Implement the controller-independent browser navigator

- **Ticket Objective**: Implement a pure Python state machine that translates controller or touch intents into the established Mixxx library control-object commands.
- **Target File Paths**: `/srv/rpi-dj/tools/browser_navigation.py`
- **Context & Prerequisites**: B.1 and B.2; provide the worker the B.2 test file and no other writable path.
- **Strict Logic & Implementation Rules**: Export `BrowserState`, `BrowserNode`, `BrowserCommand`, and `BrowserNavigator`. `BrowserNavigator.transition(state, intent, tree)` accepts only `BROWSE_UP`, `BROWSE_DOWN`, `VIEW`, `BACK`, `LOAD_A`, `LOAD_B`, `CLEAR_SEARCH`, `CONTROLLER_DISCONNECTED`, and `CONTROLLER_RECONNECTED`. It must not import Qt, ALSA, MIDI, subprocess, sqlite3, or Sway. `VIEW` switches from tree to tracks for the selected node. `BACK` from tracks switches to tree and selects the source node; from a tree node selects its parent; at root returns the identical state and no command. `LOAD_A/B` emits the respective exact command only when focus is tracks and `selected_track_id` is non-null. Never synthesize a `play`, `stop`, `eject`, keyboard event, or database operation. Raise `ValueError` for malformed input; never silently coerce it.
- **Expected Input/Output Contract**: Dataclasses are frozen. A successful transition returns `tuple[BrowserState, tuple[BrowserCommand, ...]]`. Serialization uses `to_dict()` with key order independent JSON values matching B.1. All control groups and keys are literals listed in B.2.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_browser_navigation && python3 -m py_compile /srv/rpi-dj/tools/browser_navigation.py`
- **Intermediator Audit Rubric**: Reject global mutable selection, deck-specific cursor state, hidden I/O, a direct SQLite import, keyboard emulation, error swallowing, or Browse acceleration. Acceleration may be proposed only after measured usability work, in a later contract revision.
- **Self-Correction & Fallback Routine**: Feed the smallest failing B.2 test to the worker. For any ambiguity around a tree node's parent, block with `TREE_PARENT_UNRESOLVED`; do not derive a parent from a display label.
```

```markdown
### Ticket [B.4]: Test completed-file media ingestion

- **Ticket Objective**: Define the offline behavioural tests for accepting completed SMB copies and excluding partial or unsafe files from the library.
- **Target File Paths**: `/srv/rpi-dj/tests/test_media_ingest.py`
- **Context & Prerequisites**: B.1; no root privileges, Samba server, Mixxx process, or real USB drive.
- **Strict Logic & Implementation Rules**: Import only `tools.media_ingest`. Test accepted supported files after two equal size observations at least five seconds apart; `.part`, hidden files, symlinks, directories, unsupported extensions, over-root paths, changing sizes, and insufficient free space must not be accepted. Test a same-filesystem atomic rename from `.incoming` to `Internal/Artist/Track.ext`; cross-filesystem moves must copy to a same-directory temporary name, fsync, then atomically rename. Test a refresh request is emitted only after a completed destination exists. Test repeated events are idempotent and cannot create duplicate requests. Use temporary directories and a fake clock; never call `sleep`.
- **Expected Input/Output Contract**: Fixtures use `.wav`, `.flac`, `.mp3`, `.ogg`, `.m4a`, and `.aiff` as supported extensions. Assert `IngestResult` exactly matches B.1 and refresh requests are `{"kind":"refresh_directory","path":"/srv/rpi-dj-music/Internal/..."}`.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_media_ingest`
- **Intermediator Audit Rubric**: Reject tests that merely check filename suffixes, use real files outside a temporary directory, accept a partial transfer, sleep, or fake atomicity by replacing `rename` with a no-op mock.
- **Self-Correction & Fallback Routine**: If platform rename semantics differ, preserve the failing trace and change only the implementation's copy-plus-rename branch. Never weaken the two-observation or atomic-final-name rule.
```

```markdown
### Ticket [B.5]: Implement bounded media ingest and refresh queue

- **Ticket Objective**: Implement the local service logic that promotes completed SMB files from staging and queues a directory refresh for the Mixxx browser bridge.
- **Target File Paths**: `/srv/rpi-dj/tools/media_ingest.py`
- **Context & Prerequisites**: B.1 and B.4; read `/srv/rpi-dj/tools/contracts.py` for safe JSON/file conventions. The worker owns no systemd, Samba, mount, or Mixxx source file.
- **Strict Logic & Implementation Rules**: Provide a CLI `--root /srv/rpi-dj-music --queue /run/rpi-dj/media-refresh.jsonl --scan-once`. Scan only `.incoming`, use `lstat`, reject symlinks, and never follow a path outside root. A candidate needs two nonzero equal `st_size` observations separated by five monotonic seconds before promotion. Create destination parents mode `0775`; create temporary output mode `0664`; call `fsync` on file and parent directory before reporting accepted. Preserve the extension and basename after validation; on collision suffix ` (1)`, ` (2)`, and so on before extension. Append one compact JSON refresh request with an exclusive file lock and fsync; never contact Mixxx, Sway, MIDI, or SQLite directly. Limit one run to 500 candidates and return nonzero only for an internal service error, not an ignored file.
- **Expected Input/Output Contract**: Expose `scan_once(root: Path, queue: Path, now_ns: int) -> list[IngestResult]`. Queue records are `{ "schema_version":1, "kind":"refresh_directory", "path":string, "completed_monotonic_ns":integer }`. All paths are absolute POSIX paths under root.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_media_ingest && python3 -m py_compile /srv/rpi-dj/tools/media_ingest.py`
- **Intermediator Audit Rubric**: Reject polling the whole music tree, direct Mixxx database writes, `shutil.move` without a same-directory final rename, unbounded scans, permissive file permissions, shell interpolation, or treating a `close_write` notification alone as a complete network transfer.
- **Self-Correction & Fallback Routine**: For a test failure, preserve the source file and queue and return the failing result object. For queue corruption, rotate only the corrupted queue to a timestamped evidence file and block the service; never discard it or re-scan completed files blindly.
```

```markdown
### Ticket [B.6]: Package the ingest service and test its unit definitions

- **Ticket Objective**: Add systemd units that trigger bounded staging scans without delaying Mixxx startup or running as root unnecessarily.
- **Target File Paths**: `/srv/rpi-dj/rootfs/etc/systemd/system/rpi-dj-media-ingest.service`, `/srv/rpi-dj/rootfs/etc/systemd/system/rpi-dj-media-ingest.path`, `/srv/rpi-dj/tests/test_media_ingest_units.py`
- **Context & Prerequisites**: B.5; the service executable path is `/usr/local/libexec/rpi-dj/media_ingest.py`; no Samba configuration dependency.
- **Strict Logic & Implementation Rules**: The service is `Type=oneshot`, `User=dj`, `Group=dj`, `UMask=0002`, and starts only after `local-fs.target`. It invokes the Python file with literal arguments from B.5. Set `NoNewPrivileges=yes`, `PrivateTmp=yes`, `ProtectSystem=strict`, `ReadWritePaths=/srv/rpi-dj-music /run/rpi-dj`, `ProtectHome=yes`, and `TimeoutStartSec=30`. The path unit watches only `/srv/rpi-dj-music/.incoming`, starts after local filesystems, and is enabled by `multi-user.target`. It must not have `RequiredBy=mixxx`, `Before=mixxx`, or any restart loop. Tests parse unit text and assert every literal listed here.
- **Expected Input/Output Contract**: `systemd-analyze verify` succeeds when the three files are placed under a temporary root. The service leaves a queue record for accepted files and exits successfully for ignored files.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_media_ingest_units && systemd-analyze verify /srv/rpi-dj/rootfs/etc/systemd/system/rpi-dj-media-ingest.service /srv/rpi-dj/rootfs/etc/systemd/system/rpi-dj-media-ingest.path`
- **Intermediator Audit Rubric**: Reject `User=root`, recursive `PathChanged` watches over all music, dependency on USB availability, restart flooding, missing filesystem confinement, or a unit that starts Mixxx.
- **Self-Correction & Fallback Routine**: For a unit parse failure, return `systemd-analyze` output to the worker. If the installed OS lacks a used hardening directive, remove only that directive after recording the OS version and retain all remaining confinement.
```

```markdown
### Ticket [B.7]: Add an authenticated writable Samba share

- **Ticket Objective**: Define the appliance Samba configuration for secure read/write access to internal and mounted USB music paths.
- **Target File Paths**: `/srv/rpi-dj/rootfs/etc/samba/smb.conf`, `/srv/rpi-dj/tests/test_samba_config.py`
- **Context & Prerequisites**: B.1; read the host's original `/etc/samba/smb.conf` only to preserve required distribution include directives. The Pi presently has no active `smbd`; do not assume an existing share.
- **Strict Logic & Implementation Rules**: Keep `[global]` minimal and set `server min protocol = SMB2_10`, `map to guest = Never`, `disable netbios = yes`, `smb ports = 445`, `ea support = yes`, and `vfs objects = catia fruit streams_xattr`. Create exactly one `[RPi-DJ Music]` share with `path = /srv/rpi-dj-music`, `read only = no`, `browseable = yes`, `guest ok = no`, `valid users = rpi`, `force group = dj`, `create mask = 0664`, `directory mask = 0775`, `force create mode = 0660`, `force directory mode = 0770`, `inherit permissions = yes`, and `hide dot files = yes`. Do not set `force user`, `wide links`, `follow symlinks`, `write list`, `public`, or `encrypt passwords = no`. The installer, not this ticket, creates or updates the Samba password interactively through `smbpasswd`; never store credentials in this repository.
- **Expected Input/Output Contract**: `testparm -s` returns zero and reports the exact share path. The test performs text assertions and, when `testparm` is installed, executes it against a copied temporary config.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_samba_config && testparm -s /srv/rpi-dj/rootfs/etc/samba/smb.conf >/dev/null`
- **Intermediator Audit Rubric**: Reject guest access, SMB1, password fields, broad writable shares, symlink traversal, root ownership overrides, a share rooted at `/`, and a configuration that exposes Mixxx profiles or evidence.
- **Self-Correction & Fallback Routine**: If `testparm` identifies a distro-incompatible option, record it and ask the principal for a versioned exception. Do not delete authentication or path restrictions to make the parser pass.
```

```markdown
### Ticket [B.8]: Implement UUID-stable removable-media mount policy

- **Ticket Objective**: Define and test the mount-manager logic that exposes supported USB filesystems beneath the shared USB tree without making an absent drive block the appliance.
- **Target File Paths**: `/srv/rpi-dj/tools/media_mount.py`, `/srv/rpi-dj/tests/test_media_mount.py`
- **Context & Prerequisites**: B.1; B.5; provide fake `lsblk --json` and `findmnt --json` fixtures. This ticket does not install a udev rule or format media.
- **Strict Logic & Implementation Rules**: Accept only one partition with a nonempty UUID and filesystem type `exfat`, `vfat`, `ext4`, or `ntfs3`. Map it to `/srv/rpi-dj-music/USB/<sanitized-label>-<uuid>` where label uses `[A-Za-z0-9._-]`, replaces every other character with `_`, and has 48 characters maximum. Reject duplicate UUID, no UUID, ambiguous multi-partition block device, unsupported filesystem, existing mount outside the target tree, and a target escaping `USB/`. On add, return a mount plan that uses noexec,nodev,nosuid and group `dj`; on removal, return an unmount plan and a `refresh_directory` request but never delete the directory or library metadata. Do not auto-format, repair, or mount encrypted/unknown media.
- **Expected Input/Output Contract**: Export `plan_add(lsblk_json, findmnt_json, root) -> MountPlan` and `plan_remove(...) -> UnmountPlan`. Plans are data only, with argv arrays rather than shell strings. Test every rejected condition and deterministic label sanitization.
- **Automated Verification Command**: `python3 -m unittest -v tests.test_media_mount && python3 -m py_compile /srv/rpi-dj/tools/media_mount.py`
- **Intermediator Audit Rubric**: Reject shell commands, label-based identity without UUID, auto-formatting, mounting the whole disk when a partition is present, mounting unknown filesystems, `777` permissions, or removal logic that erases a directory.
- **Self-Correction & Fallback Routine**: Any unexpected `lsblk` shape blocks with `USB_LAYOUT_UNSUPPORTED` and preserves raw JSON. The principal must approve a new supported layout before implementation changes.
```

```markdown
### Ticket [P.1]: Pin and audit the Mixxx source extension boundary

- **Ticket Objective**: Produce a locked Mixxx 2.5 source manifest and a minimal source-level design for a second in-process portrait library window sharing the existing library model.
- **Target File Paths**: `/srv/rpi-dj/inputs/mixxx-browser-source-lock.json`, `/srv/rpi-dj/docs/mixxx-browser-source-boundary.md`
- **Context & Prerequisites**: Principal-only. Read `/srv/rpi-dj/docs/UI-IMPLEMENTATION-PLAN.md`, B.1, and the exact source used by the installed `/usr/bin/mixxx`. Obtain a pinned 40-character Mixxx 2.5 commit and record source SHA256. Do not modify the installed binary or controller mapping.
- **Strict Logic & Implementation Rules**: The design must identify the exact upstream files/classes that own `WLibrary`, `WLibrarySidebar`, table selection, `[Library] MoveVertical`, `MoveFocusBackward`, `MoveFocusForward`, and main-window creation. It must specify how a single library model is observed by a top-level portrait `QWidget`, without a second Mixxx process, a second database connection, keyboard injection, or cross-thread GUI access. It must define a queued refresh API consumed from B.5 and an HDMI-present/absent display fallback. It must include an ownership diagram and a list of exact source paths for P.2. If the source cannot safely share the required model, stop with `MIXXX_SHARED_LIBRARY_WINDOW_UNSUPPORTED`; do not propose a polling SQLite viewer.
- **Expected Input/Output Contract**: Lock JSON `{schema_version:1, mixxx_version:string, commit:string, source_sha256:string, installed_binary_sha256:string, source_paths:string[]}` with no unknown fields; boundary document has a `Decision: supported|blocked` line and an exact mutation list.
- **Automated Verification Command**: `python3 -c "import json,re; d=json.load(open('/srv/rpi-dj/inputs/mixxx-browser-source-lock.json')); assert re.fullmatch('[0-9a-f]{40}',d['commit']); assert re.fullmatch('[0-9a-f]{64}',d['source_sha256']); assert d['source_paths']"`
- **Intermediator Audit Rubric**: Reject source labels without a commit/hash, a second Mixxx process, a direct SQLite reader, hand-wavy file names, or a plan that allows a cheap worker to choose Qt object ownership.
- **Self-Correction & Fallback Routine**: If the classes differ from research, update the boundary document with observed source evidence and mark blocked. The user/principal chooses either an upstream contribution path or a reduced browser scope; no code is started from guessed paths.
```

```markdown
### Ticket [P.2]: Implement and unit-test the in-process portrait browser window

- **Ticket Objective**: Add the locked Mixxx source extension that renders the shared library tree and metadata table in a portrait top-level window.
- **Target File Paths**: Exact paths listed by P.1 in `/srv/rpi-dj/docs/mixxx-browser-source-boundary.md`; `/srv/rpi-dj/patches/mixxx/0001-rpi-dj-portrait-browser.patch`
- **Context & Prerequisites**: Principal-only; P.1 must be `Decision: supported`; provide the pinned source checkout, existing Mixxx tests, B.1 state/command contract, and B.5 refresh queue format.
- **Strict Logic & Implementation Rules**: Use the existing library model and selection model; no cloned data source. The window has a permanent tree left pane and track table right pane, 28px primary/20px secondary text, and visible focus, selected, loaded-A, loaded-B, and playing states. It receives the exact B.3 intents through Mixxx control objects and has no independent cursor. It reads B.5's queue, validates paths under music root, refreshes only the named registered directory, and atomically acknowledges queue records after success. It creates no modal dialog. HDMI removal hides the portrait window and activates the 7-inch library overlay; reappearance restores the same state. All GUI mutations occur on the Qt GUI thread.
- **Expected Input/Output Contract**: A clean patch applies to P.1's pinned commit; source build exposes a top-level window with app id/title `rpi-dj-browser`; a JSON status endpoint or test seam reports B.1 `BrowserState` and last completed refresh request.
- **Automated Verification Command**: `git -C /srv/rpi-dj/cache/sources/mixxx apply --check /srv/rpi-dj/patches/mixxx/0001-rpi-dj-portrait-browser.patch && cmake --build /srv/rpi-dj/cache/build/mixxx --target test --parallel 2`
- **Intermediator Audit Rubric**: Reject a second Mixxx engine, another SQLite connection, polling all media, UI work from a worker thread, a modal error box, hardcoded output geometry, direct coupling to Samba, or a patch that changes unrelated audio/controller code.
- **Self-Correction & Fallback Routine**: On compile/test failure, provide the exact compiler/test output and touched hunk to the principal worker. After three source fixes, stop and revise P.1; do not rewrite the existing library architecture opportunistically.
```

```markdown
### Ticket [P.3]: Integrate the FLX10 mapping with the portrait browser bridge

- **Ticket Objective**: Restore the nonempty FLX10 script and wire the five frozen controller actions to the shared Mixxx browser state without changing their MIDI identities.
- **Target File Paths**: `/srv/rpi-dj/controllers/flx10/Pioneer-DDJ-FLX10.midi.xml`, `/srv/rpi-dj/controllers/flx10/Pioneer-DDJ-FLX10-script.js`, `/srv/rpi-dj/tests/fixtures/flx10-browser-midi.json`
- **Context & Prerequisites**: Principal-only; B.1, B.3, P.2, and a recorded hardware MIDI capture. The deployed script was observed as zero bytes; obtain its versioned source before editing.
- **Strict Logic & Implementation Rules**: Preserve `B6/40`, `96/46`, `96/47`, `96/65`, and `96/7A`. Rotation sends one signed B.3 intent per detent. Back/View invoke only the B.3 transition appropriate to current browser state. Load buttons retain exact `LoadSelectedTrack` groups; script logic must not replace them with synthetic buttons. Ignore MIDI release events for one-shot buttons. Clear modifier state on disconnect/init. Do not send SysEx, vendor requests, keepalives, keyboard events, or library database operations. Record every parsed event in the fixture with status, data byte, intent, and expected control command.
- **Expected Input/Output Contract**: Valid Mixxx `.midi.xml`, nonempty UTF-8 `.js`, and fixture JSON with all five inputs in press/release or both encoder directions. A missing capture blocks this ticket.
- **Automated Verification Command**: `test -s /srv/rpi-dj/controllers/flx10/Pioneer-DDJ-FLX10-script.js && xmllint --noout /srv/rpi-dj/controllers/flx10/Pioneer-DDJ-FLX10.midi.xml && python3 -m json.tool /srv/rpi-dj/tests/fixtures/flx10-browser-midi.json >/dev/null`
- **Intermediator Audit Rubric**: Reject changed MIDI numbers, browse-press loading, duplicate function prefixes, top-level side effects, hidden launch/restart logic, unrecorded MIDI assumptions, or mapping code that catches and ignores exceptions.
- **Self-Correction & Fallback Routine**: For mapping-load errors, compare the parser error to the pinned original XML and script; repair only the named entry. If live bytes conflict with the fixture, preserve the capture and return to B.1 for a contract revision.
```

```markdown
### Ticket [B.9]: Install, verify, and test the appliance media path end-to-end

- **Ticket Objective**: Extend the existing installer and acceptance tests so SMB, ingest, removable media, and Browser visibility are deployed only after their static checks pass.
- **Target File Paths**: `/srv/rpi-dj/tools/install.py`, `/srv/rpi-dj/tests/test_install.py`, `/srv/rpi-dj/tools/acceptance.py`, `/srv/rpi-dj/tests/test_acceptance.py`
- **Context & Prerequisites**: B.5 through B.8 and P.2/P.3 are complete and independently reviewed. Read the existing installer before editing; retain all prior audio/profile behaviour.
- **Strict Logic & Implementation Rules**: Installer validates every source file, schema, unit, and Samba config before writing anything. It installs `samba` and required filesystem packages only through an orchestrator-approved package lock; it does not run an unpinned network package upgrade. It creates only `Internal`, `USB`, and `.incoming` beneath music root with ownership `root:dj` and modes `0775`, `0775`, and `0770` respectively. It enables `smbd` and the ingest path unit only after `testparm` and unit verification pass. It prompts the operator through `smbpasswd` without logging a password. Acceptance tests use temporary roots and assert: a complete staged WAV reaches Internal, emits one refresh, becomes visible through the P.2 seam within ten seconds, preserves selected browser state, and an absent USB never prevents Mixxx UI startup. No test may require real speakers or a real network client.
- **Expected Input/Output Contract**: Installer returns a structured JSON result with `status`, `changed_paths`, `enabled_units`, and `reason_codes`. Acceptance emits an additional `browser_smb` check with `pass|fail|blocked`, preserving the existing overall acceptance contract.
- **Automated Verification Command**: `python3 -m unittest discover -s /srv/rpi-dj/tests -v && python3 -m py_compile /srv/rpi-dj/tools/install.py /srv/rpi-dj/tools/acceptance.py`
- **Intermediator Audit Rubric**: Reject destructive migration, package upgrades, password logging, implicit Samba guest account creation, changed audio routing, a test that accepts only an on-disk file without browser visibility, or an installer that writes before validation.
- **Self-Correction & Fallback Routine**: Restore files from the installer backup if deployment validation fails, retain the failure JSON, and disable only newly enabled `rpi-dj-media-ingest.path`/`smbd` units. Never stop Mixxx, delete music, alter USB media, or roll back audio files as a recovery shortcut.
```

## Intermediator enforcement rules

1. Give one `B.*` ticket and only its named writable files to each cheap agent.
2. Require the literal verification command and inspect the diff before accepting a ticket.
3. Reject any direct Mixxx SQLite access, second Mixxx instance, keyboard emulation, guest SMB, SMB1, credential in a file/log, or USB formatting action.
4. Reject an implementation that changes MIDI identities or turns Browse press into Load A/B.
5. Preserve the UI when FLX10 disappears. A controller event must never terminate Sway, the Browser, or Mixxx solely because USB is absent.
6. Treat an unsupported source-sharing boundary as blocked, not as approval for a polling file viewer.
7. Do not install Samba packages, write `/etc`, enable a unit, or run `smbpasswd` until B.9 validation has passed and the installer presents its exact changes.
8. Every retry must address a named failing test or command. After three failed implementation attempts, stop and escalate with the smallest failure transcript.
