# DDJ-1000 Pi trail: implications for FLX10

Research date: 2026-09-23. Status: Phase 1 supplement; documentation only. No driver, installer, firmware operation or USB capture was executed.

## Assessment

This is a high-priority reference for our FLX10-first architecture. It supplies a concrete investigation method and a closely related appliance design. It does not establish electrical/protocol equivalence or FLX10 compatibility. The first research pass missed this project; it should now be evaluated alongside Mixxx-pi-gen and the FLX10-specific mapping work.

## Trail and availability

In the August 23 Reddit discussion, the author describes comparing Windows Rekordbox USB captures with Linux captures and explicitly cautions: “Method transfers to the FLX10, the bytes won't.” The author also describes the work as unfinished and says FLX10 work would require access to that controller. [Original discussion](https://www.reddit.com/r/PioneerDJ/comments/1vw0yxb/ddj1000_on_a_raspberry_pi_4/)

The linked standalone [ddj1000-linux repository](https://github.com/ntamas94/ddj1000-linux) returned 404 during this review. That does not establish whether it was deleted, renamed or made private. A public snapshot survives inside [pioneered-by-ntamas](https://github.com/ntamas94/pioneered-by-ntamas). Its root README says that snapshot does not track the separate ongoing work. Do not assume it is the latest driver implementation.

## What the accessible project establishes

The public repository combines a DDJ-1000 mapping, jog-display bridge, audio changes and a Pioneered-derived four-deck interface. Licensing is separated: skin/toolkit GPL-3.0, kernel-derived audio GPL-2.0-only, and the Mixxx patch GPL-2.0-or-later. These are reported component terms, not a completed audit. [Project overview](https://github.com/ntamas94/pioneered-by-ntamas)

Release v1.2 identifies commit prefix `c21665b`, Mixxx 2.5.6, Pi4 images with two/four-deck profiles, 2 GB minimum and 4 GB recommended. It includes patched UI behavior and a workaround for simultaneous waveform-resize GPU hangs. The image enables SSH with published default credentials. Any future appliance derivative needs its own access configuration. This is a Pi4 release claim, not Pi5 or 1 GB qualification. [Release notes](https://github.com/ntamas94/pioneered-by-ntamas/releases/tag/v1.2)

## Audio, MIDI and HID are different integration layers

The embedded driver README describes vendor-specific audio on interface 0, class-compliant MIDI on interface 2, and HID on interface 3. It separates a DKMS audio quirk, a userspace bridge and a Mixxx mapping. The bridge handles screen authentication and display data; private SysEx carries Mixxx state. The documented output pairs are main 1–2, cue 3–4, and unused 5–6. It warns that an optional capture-holder stream can interfere with playback clock ownership. These are DDJ-1000 author findings, not FLX10 descriptors. [Embedded driver README](https://github.com/ntamas94/pioneered-by-ntamas/tree/main/ddj1000-linux)

The older audio README identifies device ID `2b73:0020` and describes a quirk supplying format, endpoint timing, implicit feedback and sample-rate initialization. It reports Pi4/Trixie testing. This gives us specific diagnostic categories to inspect if FLX10 audio fails; it does not authorize reusing those values. [Audio quirk notes](https://github.com/ntamas94/pioneered-by-ntamas/tree/main/ddj1000-audio)

**Unresolved source conflict:** the audio notes describe six capture channels, while the embedded driver README says capture is twelve-channel and explicitly flags an error/compensation in its quirk. Neither should be silently treated as a production-ready channel definition. The linked detailed DRIVER.md, ROADMAP.md and patch could not be retrieved through the available web tool; direct retrieval was also blocked by local network restrictions. Exact implementation correctness remains unverified. Preserve this conflict until an audited commit and captures resolve it.

## The skin needs an integration audit

The detailed skin document flags keyboard controls (`osk`, `osk_req`) and output switching (`audio_btn`) as disconnected in the described tree. It also warns that regenerating with `patch-skin-xz.py` can remove newer hand-edited features. This conflicts with broad feature claims elsewhere, potentially because of differing revisions. Its three-button stem mechanism requests rendered tracks through a bridge; that is distinct from native per-stem controls in Mixxx 2.6. Visible stem buttons do not prove simultaneous live separation or stem mixing. [Skin internals](https://github.com/ntamas94/pioneered-by-ntamas/blob/main/docs/the-skin.md)

Pin image, skin, mapping, bridge and Mixxx patch together before evaluating behavior. Test every visible action end to end. A layout hiding decks may not disable their engine work; explicitly measure both engine state and memory. This is our proposed audit procedure.

## Proposed reuse matrix

| Area | Reuse judgment | FLX10 work still required |
|---|---|---|
| Capture-comparison method | Strong reference | Capture known-good FLX10 sessions and align events |
| Kernel-quirk pattern | Conditional reference | First determine whether the chosen kernel already exposes correct audio; derive any missing descriptors/feedback from FLX10 evidence |
| DDJ-1000 constants and HID packets | Do not copy by analogy | Verify IDs, interfaces, endpoints, reports, authentication and timing |
| Mapping structure | Compare with existing FLX10 work | Audit against FLX10 MIDI messages, shift layers and feedback |
| Screen bridge architecture | Useful optional boundary | Evaluate FLX10-specific bridge, bounded queues, reconnect and crash isolation |
| Four-deck touch layout | High-priority candidate | Native panel resolution, touch search, controls and Pi5 resource tests |
| Pi4 image / overclock settings | Reference only | Rebuild for Pi5; do not transfer Pi4 clock/voltage settings |
| Stem workflow | Experimental reference | Define rendered-track switching versus multi-stem playback, then measure |

## FLX10 investigation sequence for a later phase

1. Inventory exact FLX10 firmware and Pi kernel; collect USB descriptors, ALSA capabilities and MIDI/HID enumeration. Start with the 2 GB Pi. Do not assume a kernel patch is required.
2. Record known-good controller startup and isolated actions on Windows with vendor software: idle, audio start/stop, main/cue, jog interaction, deck changes and display updates. Record the software/driver versions and event times.
3. Compare Linux behavior against those captures. Separate missing PCM enumeration, bad stream format, clock drift, incorrect routing and screen authentication. A screen saying no driver does not by itself diagnose audio failure.
4. If audio needs a quirk, derive the FLX10 format and feedback behavior from evidence; compare supported kernel versions before maintaining an out-of-tree patch. Keep a known-good boot image for later experiments.
5. Qualify audio/control first. Add screen rendering as an optional process and test its failure without interrupting playback. Explicitly coordinate access when multiple helpers use MIDI/HID.
6. Review this touch layout beside stock Pioneered, reuse only audited portions, and measure two/four-deck workload on 2 GB before testing 1 GB. Do not inherit background waveform generation without assessing contention.

## Confidence and remaining evidence

High confidence that the accessible project is a relevant architectural reference; medium confidence in its documented DDJ-1000 behavior; unverified FLX10 transferability and Pi5 performance. The Reddit account is first-person evidence, not an independent benchmark. Public documentation, release notes and current main can describe different states. Next review needs a complete readable source snapshot, precise revisions and FLX10 hardware observations. No author was contacted.
