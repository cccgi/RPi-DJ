# Touchscreen UI & Pioneer Standalone Experience
**Owner Agent**: Claude (Touchscreen UI/UX Architect)

## Confirmed dual-display requirement — 2026-09-23

The user added an optional rotatable 15-inch HDMI playlist display alongside the 7-inch touchscreen. [Browser.png](Browser.png) and [Main.png](Main.png) are workflow references from the user's Mac/Rekordbox setup, not proof of existing Mixxx features. The [dual-display research and design](../docs/research/dual-display-workflow.md) supplements the single-screen guidance below: shared session across two native windows, independent display rotation, protected per-deck loading, controller navigation and a primary-screen fallback. Separate library-window support remains an engineering task; assess upstream's unmerged auxiliary QML proposal and BiteDJ's different UI architecture. Pixel sizes and 60 FPS below are design aspirations to validate against panel DPI and audio/memory constraints.

## Design Vision
Transform the Mixxx display into a dedicated Pioneer standalone interface (modeled after the CDJ-3000 and XDJ-RX3). The screen is mounted on top of or directly behind the Pioneer controller.

## Core Design Rules
1. **Zero Virtual Knobs**: All EQ, trim, headphone cue mix, volume faders, and crossfader controls are physically present on the DDJ hardware. Displaying virtual knobs on screen wastes valuable display area.
2. **Capacitive Touch Optimization**:
   - Minimum button touch targets: **48px x 48px** (ideally 64px for primary triggers).
   - High contrast, dark-mode color palette matching Pioneer DJ hardware aesthetics.
   - Large typography for Track Title, Artist, BPM, and Camelot Key.
3. **Stacked 60 FPS RGB Waveforms**:
   - Stacked visual alignment: Deck 1 (top) and Deck 2 (bottom) scrolling waveforms aligned at the center playhead.
   - 3-band frequency color coding: Blue (Highs/Cymbals), Amber/Green (Mids/Vocals), Red (Lows/Bass).
   - Pioneer-style beat phase meter above the waveforms indicating bar/beat sync.
4. **Touchscreen Library Browser**:
   - Full-width table with large rows (minimum 48px row height) for effortless finger scrolling.
   - Quick Sort buttons: BPM, Key, Artist, Title, Rating, Date Added.
   - Instant Search Bar: Tapping the search icon slides up the on-screen keyboard (`wvkbd`).
   - Dedicated "Load 1" and "Load 2" buttons per row.
5. **Virtual Keyboard (`wvkbd`)**:
   - Configured as an on-demand Wayland layer-shell surface.
   - Custom dark Pioneer theme with neon cue accents.
   - Automatically collapses when a track is loaded or the search field loses focus.
