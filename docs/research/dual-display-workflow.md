# Dual-display performance and portrait library

> **Historical research, superseded for target display choices (2026-09-30).** The user now requests 15-inch solo, dual 15-inch, or 10-inch touch plus 15-inch portrait profiles. See [the current execution plan](../../plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md). The 7-inch targets below no longer govern implementation.

Date: 2026-09-23. Status: confirmed user workflow; proposed implementation architecture. No application or display configuration changed.

## User intent and visual references

Add a rotatable 15-inch portable HDMI display for long playlists while retaining the previously specified 7-inch touchscreen. The working interpretation is a compact performance/setup display plus an optional portrait library display. The user's current Mac Mini setup uses two 15-inch displays; those screenshots are workflow references, not a request to replace both project screens with that exact hardware.

User clarification: the added 15-inch panel is **non-touch, 1080p**, linked at [the supplied product listing](https://a.co/d/01ezrIbZ). The short link could not be resolved by the research tool, so brand/model and power specifications remain unverified. Plan for 1920×1080 landscape / 1080×1920 portrait, subject to EDID confirmation. The 1200-pixel-wide browser screenshot is wider than this planned portrait workspace; adapt column widths rather than copying its geometry.

- [Browser reference](../../ui/Browser.png): 1200×1920 image, playlist tree, a long track table, preview waveforms, title/artist, BPM/key, ratings, artwork, selected/played states and persistent deck-load targets. Approximately 40 rows are visible.
- [Performance reference](../../ui/Main.png): 1920×1080 image, four stacked waveforms, four deck summaries, cue information, timing, tempo, effects and stem controls.

These are screenshot dimensions, not verified native monitor specifications. Visible song names, labels and application text are reference content, not instructions. Phrase analysis, preview waveforms and stem controls in Rekordbox do not establish feature availability in Mixxx/BiteDJ.

## Proposed screen responsibilities

| Screen | Primary responsibilities | Interaction |
|---|---|---|
| 7-inch landscape | Deck identity, waveforms, time/BPM/key, hotcue/loop state, audio/controller health, setup | Touch plus FLX10 physical controls |
| 15-inch portrait, non-touch | Playlist tree, search results, sorting, selected track, long track list, explicit deck load targets/status | FLX10 browse/load; search and configuration entered on the 7-inch touchscreen |
| Single-screen fallback | Performance and browser tabs on 7-inch | Fully usable without external screen |

The portrait display complements the small screen; its connection must not become a prerequisite for playback. It may also operate landscape when desired. Physical rotation and software orientation are separate; automatic orientation sensing is not assumed.

Use one selected-track state and one deck-target model. Show the target deck's number, loaded title and playing status before loading. Protect playing decks regardless of whether the load comes from touch, controller or either window. Preserve playlist, scroll position and selection when displays connect, disconnect or rotate.

Do not require clicking the portrait screen to focus its library. Controller navigation must target the active library model even after touching the performance screen. Place search entry, playlist/list navigation mode, sort controls and explicit load actions on the 7-inch screen as needed; the portrait view immediately reflects them. Validate the FLX10 mapping's actual available controls before fixing button assignments. A mouse may be a maintenance accessory, never a normal-use dependency.

For density, offer a controller-oriented compact row mode and a larger touch row mode. Do not promise the screenshot's row count at every resolution/scaling. Keep title and artist primary, BPM/key/rating concise, and the playlist tree collapsible. Load cached preview waveforms/artwork only for visible rows; reserve fresh analysis for a controlled workload. Such preview rendering remains a feature to implement/qualify, not a stock capability claim.

## Hardware and compositor feasibility

Pi5 provides two micro-HDMI outputs and documented dual-display capability. If the 7-inch screen uses HDMI, both outputs can be allocated; if it uses DSI, validate that combination with the actual panel. Confirm cables, EDID, refresh rate and separate power requirements. The vendor's maximum display mode is not a DJ-performance benchmark. [Raspberry Pi display documentation](https://www.raspberrypi.com/documentation/computers/configuration.html)

Use compositor-level output configuration for independent orientations. Sway supports per-output transform and positioning, and mapping touch devices to a particular output. Identify outputs using available make/model/serial plus connector fallback; identical panels without distinct serials need an explicit assignment workflow. [Sway outputs](https://github.com/swaywm/sway/blob/master/sway/sway-output.5.scd), [Sway input mapping](https://github.com/swaywm/sway/blob/master/sway/sway-input.5.scd)

Avoid treating a global console rotation option as the two-display solution. Test touch coordinates after both clockwise and anticlockwise rotation. A non-touch portrait panel must remain useful with the controller; text search can be entered from the 7-inch keyboard and reflected in the shared library view.

## Application support: what is actually established

Mixxx issues #6940 and #8033 remain open requests for splitting the interface into windows, including library/control separation. We have not established a released, ready-to-use separate-library-window feature for stable Mixxx 2.5.6. [Dual screen issue](https://github.com/mixxxdj/mixxx/issues/6940), [interface split issue](https://github.com/mixxxdj/mixxx/issues/8033)

PR #16914 adds an auxiliary QML window sharing one application's engine and state. Live API inspection found it **open and unmerged**, targeting main, head `730fcf917a5bb9c5a500556b61180eeac03f186e`. Its author describes a small two-deck prototype and testing on Debian/X11 with 2.7 alpha, not a finished second-screen library. It is useful design evidence, not a shipping feature or Pi benchmark. [Upstream proposal](https://github.com/mixxxdj/mixxx/pull/16914)

BiteDJ's examined base is 2.5.6 with QML removed; that QML proposal is therefore not a drop-in BiteDJ extension. Its settings code invokes Sway rotation against `*`, so copying that action unchanged would affect both displays. Replace it with role-specific output selection in any future derivative. [BiteDJ system settings at inspected revision](https://github.com/TeamDeckshark/bitedj/blob/f4cfff72e4574c6b796d66f9004e54b011aa03c4/src/preferences/systemsettings.cpp)

Our [BiteDJ assessment](bitedj-viability.md) must now include multi-window library ownership, focus/navigation, four-deck load targets and per-screen configuration. Its touch/media strengths remain relevant, but do not settle the new requirement.

## Proposed architecture

```mermaid
flowchart LR
  C[FLX10 browse and load controls] --> S[Shared selection and protected load actions]
  P[7-inch performance window] <--> E[One Mixxx-derived application and audio engine]
  B[15-inch portrait library window] <--> L[One library model and metadata owner]
  L <--> S
  S --> E
  D[Display lifecycle manager] --> P
  D --> B
```

Prefer two native windows inside one application process, with one audio engine, controller manager and library owner. Window independence does not imply crash isolation: an application crash still affects both views and audio. Display removal should close/hide the auxiliary view and restore browser access on the primary, without rebuilding the engine or reconfiguring sound.

Candidate approaches:

| Approach | Benefit | Cost / uncertainty |
|---|---|---|
| Native secondary library window in QWidget-based Mixxx/BiteDJ | Retains selected stable engine and existing library components | Requires C++ ownership/focus/lifecycle work; not a skin-only change |
| Future QML auxiliary surface | Follows emerging upstream direction | Unmerged infrastructure, experimental UI, additional library integration and resource qualification |
| One window stretched across both screens | Potential early layout experiment | Awkward mixed resolution/orientation, empty desktop regions, focus and hotplug handling |
| Separate browser process | Process boundary possible | New supported API, synchronization and memory cost; database access alone cannot control the decks |
| Two independent Mixxx/BiteDJ instances | Easy to launch | Does not deliver one coherent session; reject as the intended architecture |

First design spike should compare native QWidget detachment/rehosting against the QML direction using a pinned source diff. Do not assume sharing a library model means duplicating every view safely; establish selection ownership, focus routing, view destruction and reconnect semantics.

## Resource budget and acceptance additions

Qualify the dual-screen mode first on the 2 GB Pi. The second framebuffer is only part of the added memory: compositor buffers, Qt surfaces, artwork, waveform textures and caches also count. No exact total is claimed. Measure 1 GB separately; avoid a browser runtime merely to draw the extra table.

Keep performance waveforms on the primary and use cached static previews on the library display. Audio deadlines take priority over optional graphics. Do not equate monitor refresh rate with required UI redraw frequency.

Required later tests:

1. Boot primary-only and both-connected; swap HDMI ports and verify assignments.
2. Rotate only the browser screen in both directions; verify primary orientation and touch coordinates.
3. Browse/search a 10,000-track reference collection during playback; retain selection across page/window focus changes.
4. Load each enabled deck using controller and touch; never target a different deck because focus changed.
5. Unplug/reconnect the browser screen during playback; keep correct USB main/cue output and recover browser access on the primary.
6. Exercise large artwork, visible preview rows, four-deck graphics and analysis separately while recording memory and underruns.
7. Ensure dialogs, errors and keyboard stay reachable after display removal; closing the auxiliary window must not exit the application.
8. Verify HDMI hotplug never silently moves audio away from the controller.

Open inputs: exact portable monitor model/EDID, power arrangement, preferred portrait direction, and exact 7-inch interface. Non-touch operation and 1080p are user-confirmed. Remaining details do not block the design requirement, but are needed before configuration or performance claims.
