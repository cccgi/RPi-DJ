# Collaboration and handoff

Date: 2026-09-23. This is a proposed division of work for the four collaborators named by the user. Claude, Gemini and Hermes have **not** been contacted, run or represented as authors by Codex. Codex used internal research subagents and consolidated their reports.

## Confirmed user constraints

Additional requirement: a rotatable 15-inch HDMI playlist display alongside the 7-inch touchscreen, inspired by the user's Mac/Rekordbox dual-screen screenshots. See [dual-display workflow](research/dual-display-workflow.md). Reevaluate UI-base selection and add explicit native multi-window, per-output rotation, input mapping and hotplug recovery research. Existing single-screen UI guidance is incomplete for this mode; preserve it as the fallback design.

Confirmed panel details: **non-touch, 1080p**, [product link](https://a.co/d/01ezrIbZ); exact model unavailable from short-link lookup. Design controller-driven portrait browsing with search entry on the 7-inch touchscreen. Do not require pointer focus or clicking the secondary screen.

FLX10 first, FLX4 next. Available Pi 5 RAM: 1 GB and 2 GB. Available touchscreen: 7-inch, [product link](https://a.co/d/000LwWUd), exact specifications not yet verified. Four decks are desirable; stems should be explored if hardware permits. Proposed initial bench target: FLX10, 2 GB Pi, two ordinary decks. These priorities supersede any generic recommendation to begin with FLX4.

## Shared working rules

1. Read README, blueprint, decision records and your relevant research report before work.
2. Phase 1 permits research and design documents only. No implementation, device configuration, image flashing or purchases are authorized by this handoff.
3. Distinguish upstream documentation, author claims, inference and reproduced hardware evidence.
4. Cite primary URLs with access date. Pin commits/tags for reproducible work; moving main/latest pages are discovery references only.
5. Own a bounded area, preserve others' edits, and record unresolved disagreements. Never silently convert a proposed decision into an accepted one.
6. An open pull request, supported Windows/macOS mode or impressive demo does not certify Linux/Pi compatibility.
7. Do not contact maintainers or post findings externally without user authorization.

## Proposed ownership

| Collaborator | Responsibility | Concrete review output | Cross-review |
|---|---|---|---|
| Codex | System integration, requirements and decision ledger | Consolidated architecture, scope and acceptance gates | Resolve cross-track contradictions |
| Claude | Controller/audio compatibility | Independent FLX4/FLX10 evidence audit and routing/initialization test specification | Challenge platform/audio assumptions |
| Gemini | Pi platform and touch experience | Image/build reproducibility review, graphics/display/power assessment and touch workflow critique | Challenge lifecycle and performance targets |
| Hermes | Library interoperability and validation | Format/license review, metadata fixtures specification and failure/recovery audit | Challenge claims of parity and test sufficiency |

Names indicate suggested project roles, not capability assumptions about particular models. Reassign freely to fit tools and hardware access.

## Ready-to-use review briefs

**Claude:** Review docs/research/controller-compatibility.md and ADR-002/004. Independently verify upstream mapping status, firmware references and Linux audio evidence. Separate control support from USB audio and jog-display support. Return a corrected capability matrix and precise tests for unresolved paths. Do not implement mappings.

**Gemini:** Review docs/research/platform-and-appliance.md and ADR-003/005/007. Compare current Mixxx-pi-gen with official builders using exact revisions. Identify required graphics/touch components and power topology for the user's eventual hardware. Review every keyboard-free workflow and recovery state. Return proposed corrections and a build manifest specification, not scripts.

**Hermes:** Review docs/research/engines-and-library.md and ADR-006. Check each candidate's actual role/license and distinguish exported Rekordbox media from a desktop database. Design metadata fidelity fixtures and audit VALIDATION.md for missing failure modes. Return supported/unsupported/unknown fields and a prioritized test backlog. Do not modify a real music library.

## Evidence and dispute template

For each finding record: identifier; claim; controller/version scope; source URL and access date; exact revision if available; evidence class; uncertainty; proposed decision impact; next validation action; owner. If sources disagree, retain both claims with dates and explain why one governs. Hardware observations must include the complete run record from VALIDATION.md.

## Phase 1 review backlog

BiteDJ review: read the [pinned source assessment](research/bitedj-viability.md) and ADR-008. Claude should assess FLX10 mapping/audio integration; Gemini should audit two-to-four-deck touch changes and the scheduling/OS assumptions; Hermes should review USB metadata ownership, corrupted-store replacement and the unresolved stem workflow. Codex consolidates the choice between a full fork and selective reuse. No implementation is authorized by these review briefs.

New cross-track priority: review the [DDJ-1000 transfer assessment](research/ddj1000-transfer-to-flx10.md). Claude should audit USB/audio/HID transfer assumptions; Gemini should compare the touch skin and image against the existing platform shortlist; Hermes should review revision consistency and whether stem controls implement the claimed workflow. The separate driver URL is inaccessible, and embedded audio notes conflict on capture channel count; those are explicit evidence gaps.

| Priority | Open item | Owner proposed | Closure condition |
|---|---|---|---|
| P0 | Complete power, cooling, storage and display inventory | User + Codex | Exact panel and peripheral details recorded; controller order and RAM are already confirmed |
| P0 | FLX10 Linux audio topology and initialization | Claude | Credible reproducible evidence or explicit hardware gate retained |
| P0 | Agree first measurable feature tier | User + Codex | Review proposed two-deck FLX10 gate; four decks and stems are confirmed expansion interests |
| P1 | Exact image and Mixxx version combination | Gemini | Pinned candidate manifest with known limitations |
| P1 | Display dimensions, orientation and touch workflows | Gemini | Chosen target and complete workflow review |
| P1 | Library size/formats and migration needs | Hermes | Representative fixture plan and import boundary |
| P1 | Redistributable asset/dependency inventory | Hermes | License/provenance issues flagged before reuse |
| P1 | Recovery/update design proportional to first release | Codex + Gemini | Agreed recovery path and test plan |

## Phase 1 completion and next authorization

The research package is complete when the three investigations, synthesis, proposed decisions and validation plan are present and internally consistent. Architecture acceptance additionally requires stakeholder review; hardware feasibility requires future experiments. These are distinct statuses.

After review, the next requested phase should start with G0–G3 on available hardware, not simultaneous implementation of every subsystem. The research conclusions remain useful if a compatibility gate fails: they identify the fallback, scope change or additional investigation needed.
