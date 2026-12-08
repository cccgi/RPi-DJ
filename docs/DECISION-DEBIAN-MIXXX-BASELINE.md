# Decision: Debian Mixxx baseline

## Status

Accepted for Phase 1 on the Raspberry Pi 5 target.

## Decision

The executable Phase 1 runtime contract is Mixxx semantic version `2.5.0`.
The target is Debian 13.5 (Trixie) arm64. Its signed configured Debian
repository installed the package `mixxx` at exact package version
`2.5.0+dfsg-3+b1`.

`RPI_DJ_MIXxx_VERSION` and the `platform-lock.data.mixxx_version` contract
therefore require exactly `2.5.0`. The captured platform lock must record the
full Debian package version in its `packages` entry and the installed binary
hash. Preflight rejects a different Mixxx semantic version, a package mismatch,
or a binary hash mismatch.

## Rationale

The project requires a stable Mixxx 2.5 baseline. The signed, arm64 Debian
package is reproducible on the current device and is the only currently
qualified runtime. A source build is not an equivalent replacement until it
has an independently captured and passing platform lock.

## Deferred candidate

Mixxx `2.5.6` remains a future source or cross-build candidate. It is not
installed, not part of the Phase 1 executable contract, and not qualified for
hardware-gate or performance claims. Promotion requires a separate build
artifact, pinned source identity, package/binary hashes, and a passing
platform-lock and preflight run on the target.
