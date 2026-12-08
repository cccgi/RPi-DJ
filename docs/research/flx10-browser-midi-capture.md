# FLX-10 dual-Browse live MIDI capture: 2026-10-01

Status: **D1 partially complete**. Primary gate (two distinct physical
rotaries, confirmed event sequences) is satisfied. Deck-layer-selector
identity and shift variants remain open; see "Unresolved gaps" below and in
`evidence/flx10-browser-capture.json`.

## Method

The FLX-10 was woken by the user (it auto-sleeps/disconnects after ~10
minutes idle). Captured live via `aseqdump -p 24:0` against the real ALSA
sequencer client the hardware creates (`client 24: 'DDJ-FLX10'`), while the
user performed a fixed, numbered sequence of physical actions one at a time
with a short pause between each, relayed turn-by-turn in chat so capture
output could be matched to a specific action. Four capture sessions were run
(one empty due to a mid-window disconnect, three with data); see the JSON
evidence file for the full event log. Exact fixes applied to get this far are
in `docs/ORCHESTRATION-PROGRESS.md`'s 2026-10-01 entry (the FLX-10's ALSA
card and MIDI device were not enumerating at all at the start of this
session — see "ALSA/MIDI enumeration fix" below).

## ALSA/MIDI enumeration fix (prerequisite, not part of D1 itself)

Before any MIDI could be captured, neither the FLX-10's sound card nor its
MIDI device appeared in `aplay -l` / `aconnect -l`, despite `lsusb` showing it
enumerated. `dmesg` showed the real cause:

```
snd-usb-audio 1-2:1.0: cannot find the slot for index 0 (range 0-1), error: -16
usb 1-2: cannot create card instance 0
```

`/etc/modprobe.d/rpi-dj-audio.conf` (added in the 2026-09-25 session) forced
`options snd_usb_audio index=0`, intended to make the FLX-10 always land on a
predictable ALSA card index. But `vc4hdmi0` (the Pi's own HDMI audio)
legitimately claims index 0 at every boot, before the FLX-10 even connects —
so the forced index collided and `snd-usb-audio` failed to create the card
at all, for both audio AND MIDI (USB MIDI is a substream of the same USB
Audio Class card, so when card creation fails, both fail together).

Fixed by: `modprobe -r snd_usb_audio && modprobe snd_usb_audio index=-1`
(auto-assign instead of forcing 0), then a USB rebind
(`echo 1-2 > .../unbind` / `bind`) to force re-probe without a full reboot.
The FLX-10 landed at card index 2 (`DDJFLX10`), and both the ALSA card and
the `DDJ-FLX10 MIDI 1` sequencer client (client 24) came up immediately.
`/etc/modprobe.d/rpi-dj-audio.conf` was updated to `index=-1` permanently;
Mixxx's existing device matching is name-based (`"DDJ-FLX10: USB Audio"`),
not index-based, so this is safe regardless of which index the card actually
lands on after a reboot.

## Confirmed findings

| Control | Physical action | MIDI | Matches deployed mapping? |
| --- | --- | --- | --- |
| Browse rotary, **either side** | rotate CW one detent | `B6 40 01` (CC ch6 ctrl64 val1) | Yes — `0xB6/0x40` already bound to `[Library] MoveVertical` |
| Browse rotary, **either side** | rotate CCW one detent | `B6 40 7F` (CC ch6 ctrl64 val127) | Yes, same binding |
| Left Browse knob | press (load) | `96 46 7F` (Note on ch6 note70) | Yes — `0x96/0x46` already bound to `[Channel1] LoadSelectedTrack` |
| Right Browse knob | press (load) | `96 47 7F` (Note on ch6 note71) | Yes — `0x96/0x47` already bound to `[Channel2] LoadSelectedTrack` |
| Back | press | `96 65 7F` (Note on ch6 note101) | Yes — matches `0x96/0x65` |
| View | press | `96 7A 7F` (Note on ch6 note122) | Yes — matches `0x96/0x7A` |

**The two physical Browse rotaries share one MIDI identity.** Rotating the
left knob and rotating the right knob produce byte-for-byte identical
messages. This is the "acceptable" case the execution plan names explicitly:
"If both send the same MIDI identity, that is acceptable: both must be shown
to produce events during independent physical capture and both must move the
shared selection." Both requirements are now satisfied by direct hardware
evidence — no XML/script change is needed to make both physical rotaries
drive the shared Browser selection, because they already, electrically,
drive the identical control.

**There is no separate physical Load A/B button.** Confirmed directly by the
user: pressing the Browse rotary itself is how a track loads. Left press →
left-side deck (1 or 3, depending on active layer); right press → right-side
deck (2 or 4). An initial reading of an earlier, messier capture pass
suggested different notes (72/73) for knob-press than for "Load A/B" — this
was investigated and discarded after a clean, isolated repeat test (press
left 3x, then right 3x, nothing else) gave a fully consistent result of
`0x46`/`0x47`, matching the deployed mapping. The earlier 72/73 reading is
recorded in the evidence file as a superseded/discarded observation, not
trusted as fact — logged for transparency, not hidden.

**Practical implication for B2**: the currently deployed
`Pioneer-DDJ-FLX10.midi.xml` bindings for Browse, Load A, Load B, Back, and
View do not need to change. The reason the browser has not felt usable is
the architecture gap already identified in this plan and in
`docs/ORCHESTRATION-PROGRESS.md` — `portrait_browser.py`'s dead
`AlsaMidiListener` and the lack of a Mixxx-owned model bridge (B1) — not a
wrong or missing MIDI binding.

## Unresolved gaps (do not guess these)

1. **Deck-layer-selector identity.** The capture of channels 0–3 / notes
   60 and 114 was messy: on/off pairs didn't match up cleanly (e.g. a
   `Note on ch2 note114` paired with a `Note off ch2 note60`), most likely
   because the user pressed two things close together or there's
   LED-feedback traffic mixed into the same capture. This needs a dedicated
   follow-up: press exactly one layer-selector button, wait a full second,
   repeat for all four layer states, nothing else pressed. Recorded as raw
   decoded lines in the evidence file, explicitly flagged as unresolved.
2. **Whether the Load-button notes change per active layer.** Only verified
   at the default layer (1/2). Needs a capture of knob-press while layer 3/4
   is explicitly selected, to know whether the controller itself
   disambiguates or whether Mixxx-side layer tracking must redirect
   `[Channel1]`/`[Channel2]` to `[Channel3]`/`[Channel4]`.
3. **No raw hex byte dump was taken** (`amidi --dump`); `raw_bytes` in the
   evidence file are deterministic reconstructions from `aseqdump`'s decoded
   view, which is unambiguous for Control Change and Note On but leaves the
   exact Note Off status byte (`0x80` vs `0x90`/velocity 0) unverified.
4. **Shift-modified variants** of all five frozen controls were not
   captured — the FLX-10's ~10-minute auto-sleep limited the available
   window.

## Next steps

- A short follow-up hardware session (FLX-10 awake, ~5 minutes) focused
  narrowly on gaps 1 and 2 above would close D1 fully.
- B1 (Mixxx-owned model bridge) can now proceed without waiting on any
  further rotary-identity question — that part of D1's gate is satisfied.
  B2 (routing the MIDI into the bridge) can also proceed for Browse/Load/
  Back/View using the confirmed bindings above, but should treat deck-layer
  routing as blocked on gap 2 until the follow-up capture.
