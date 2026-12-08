#!/usr/bin/env python3
"""RPi-DJ display profile contract and resolver.

Resolves the desired display profile (``single15_waveform7``,
``dual15_waveform7``, ``single15_only``, ``Auto``, or ``no_large_display``)
against a live Sway ``get_outputs``/``get_inputs`` snapshot and a small
persisted-state document, producing a validated assignment object that a
later, separate ticket (D3, ``tools/apply_display_profile.py``) applies via
Sway commands.

This module is deliberately read-only and side-effect free: it takes parsed
JSON/dict input and returns a plain ``dict`` result. All I/O (reading the
live Sway IPC snapshot, reading/writing the persisted desired-profile file)
happens in the thin CLI wrapper in ``main()``, mirroring the pattern used by
``tools/media_mount.py`` in this repository.

Product contract (see plans/DISPLAY-PROFILES-DUAL-BROWSE-EXECUTION.md,
"Product contract" section and ticket D2):

- ``single15_waveform7``: one 15-inch HDMI, landscape, full Mixxx. No
  Browser output. The 7-inch DSI, if present, shows the waveform/transport/
  health-only auxiliary view -- never a library table, never full Mixxx.
- ``dual15_waveform7``: first 15-inch HDMI landscape = full Mixxx; second
  15-inch HDMI portrait = same-process Browser; DSI (if present) = the same
  waveform-only auxiliary view. If the second HDMI disappears, this falls
  back to ``single15_waveform7`` behavior for the session while the desired
  preference is preserved.
- ``single15_only``: one 15-inch HDMI, landscape, full Mixxx. This is the
  explicit operator choice to *not* use the DSI auxiliary surface even when
  it is physically present -- unlike the other two profiles, DSI presence
  never adds an auxiliary assignment here.
- ``Auto``: a meta "desired" value only, never an effective profile. It
  resolves to ``dual15_waveform7`` when two usable HDMI outputs are present,
  else ``single15_waveform7``.
- ``no_large_display``: safety fallback when no usable 15-inch-class HDMI
  output exists at all. Audio/session stay alive; this resolver never maps
  full Mixxx or the library to DSI to simulate a "large display" profile.

Matching rules:

- Outputs are identified by connector name (e.g. ``HDMI-A-1``) plus EDID
  ``make``/``model``/``serial``, never by a guessed HDMI index.
- A monitor with no usable serial (``None``, empty, or the literal string
  ``"Unknown"``) cannot be told apart from an identical sibling by EDID
  alone. Disambiguating that case is delegated to the persisted
  ``role_by_connector`` mapping (see below) -- this is what the ticket means
  by "resolve identical serial-less monitors with a persisted port
  assignment".
- A monitor with a usable serial keeps its assigned role even if it is
  physically moved to a different connector (the "swapped ports" case),
  because identity is looked up by ``role_by_serial`` first.
- The main output must be a usable 15-inch-class HDMI output in *landscape*
  orientation. DSI outputs are never eligible as main, and a portrait-only
  HDMI is never promoted to main.
- The resolver never assigns the same physical output to two roles
  (main/browser/auxiliary are always distinct names when all three are set).
- DSI, when selected, is only ever ``auxiliary_mode: "waveform"``. It is
  never a candidate for main or browser.
- A touch input is only ever reported in ``touch_identifier`` when it will
  be mapped to the auxiliary output; it is never associated with main or
  browser, because non-touch 15-inch panels must not imply touch support and
  the DSI touch panel must never steal Browser/full-Mixxx focus (see
  docs/ORCHESTRATION-PROGRESS.md steps 9-10 for the historical touch
  coordinate mapping bug this is designed to avoid repeating).
- This module never touches audio and never raises for ordinary missing
  hardware (missing cable, missing DSI panel, malformed/missing EDID
  fields); it only raises ``DisplayProfileError`` for malformed calling
  contracts (bad profile name, non-list outputs/inputs).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

PROFILE_SINGLE15_WAVEFORM7 = "single15_waveform7"
PROFILE_DUAL15_WAVEFORM7 = "dual15_waveform7"
PROFILE_SINGLE15_ONLY = "single15_only"
PROFILE_AUTO = "Auto"
PROFILE_NO_LARGE_DISPLAY = "no_large_display"

# Valid values for the *desired* (persisted operator preference) field.
DESIRED_PROFILES = (
    PROFILE_SINGLE15_WAVEFORM7,
    PROFILE_DUAL15_WAVEFORM7,
    PROFILE_SINGLE15_ONLY,
    PROFILE_AUTO,
    PROFILE_NO_LARGE_DISPLAY,
)

# Valid values for the *effective* (actually resolved this session) field.
# "Auto" is a meta-profile and is never itself an effective outcome.
EFFECTIVE_PROFILES = (
    PROFILE_SINGLE15_WAVEFORM7,
    PROFILE_DUAL15_WAVEFORM7,
    PROFILE_SINGLE15_ONLY,
    PROFILE_NO_LARGE_DISPLAY,
)

AUXILIARY_MODE_WAVEFORM = "waveform"

_PORTRAIT_TRANSFORMS = frozenset({"90", "270"})

_EMPTY_ASSIGNMENT: dict[str, Any] = {
    "desired": None,
    "effective": None,
    "main_output": None,
    "browser_output": None,
    "auxiliary_output": None,
    "main_transform": None,
    "browser_transform": None,
    "auxiliary_mode": None,
    "touch_identifier": None,
    "reason": "",
}


class DisplayProfileError(ValueError):
    """Raised only for a malformed calling contract, never for absent hardware."""

    def __init__(self, message: str, code: str = "DISPLAY_PROFILE_ERROR") -> None:
        super().__init__(message)
        self.code = code


def _clean_str(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()


def _edid_identity(output: dict[str, Any]) -> tuple[str, str, str | None]:
    """Return (make, model, serial) with an absent/placeholder serial as None."""
    make = _clean_str(output.get("make"))
    model = _clean_str(output.get("model"))
    raw_serial = _clean_str(output.get("serial"))
    serial: str | None = raw_serial if raw_serial and raw_serial.lower() != "unknown" else None
    return make, model, serial


def _is_dsi(name: str) -> bool:
    return name.upper().startswith("DSI")


def _has_usable_mode(output: dict[str, Any]) -> bool:
    mode = output.get("current_mode")
    if not isinstance(mode, dict):
        return False
    width, height = mode.get("width"), mode.get("height")
    return isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0


def _active_usable_outputs(outputs: list[Any]) -> list[dict[str, Any]]:
    """All active, usable-mode outputs (any connector type), sorted by name."""
    result: list[dict[str, Any]] = []
    for item in outputs:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name:
            continue
        if not item.get("active"):
            continue
        if not _has_usable_mode(item):
            continue
        result.append(item)
    result.sort(key=lambda o: o["name"])
    return result


def _hdmi_candidates(outputs: list[Any]) -> list[dict[str, Any]]:
    """Active, usable-mode, non-DSI outputs: the only eligible main/browser pool."""
    return [o for o in _active_usable_outputs(outputs) if not _is_dsi(o["name"])]


def _dsi_candidates(outputs: list[Any]) -> list[dict[str, Any]]:
    """Active, usable-mode DSI outputs: the only eligible auxiliary pool."""
    return [o for o in _active_usable_outputs(outputs) if _is_dsi(o["name"])]


def _orientation(output: dict[str, Any]) -> str:
    transform = _clean_str(output.get("transform")) or "normal"
    return "portrait" if transform in _PORTRAIT_TRANSFORMS else "landscape"


def _persisted_role(output: dict[str, Any], persisted_state: dict[str, Any]) -> str | None:
    """Look up a persisted main/browser role: serial identity first, then port."""
    make, model, serial = _edid_identity(output)
    role_by_serial = persisted_state.get("role_by_serial")
    if serial and isinstance(role_by_serial, dict):
        key = f"{make}|{model}|{serial}"
        role = role_by_serial.get(key)
        if role in ("main", "browser"):
            return role
    role_by_connector = persisted_state.get("role_by_connector")
    if isinstance(role_by_connector, dict):
        role = role_by_connector.get(output.get("name"))
        if role in ("main", "browser"):
            return role
    return None


def _touch_inputs(inputs: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in inputs:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "touch":
            continue
        identifier = item.get("identifier")
        if isinstance(identifier, str) and identifier:
            result.append(item)
    result.sort(key=lambda i: i["identifier"])
    return result


def _pick_main(
    hdmi_candidates: list[dict[str, Any]],
    persisted_state: dict[str, Any],
) -> dict[str, Any] | None:
    """Pick the landscape 15-inch-class HDMI main output, or None.

    The main output must be landscape; a persisted "main" role on a portrait
    output is not honored, because the product contract requires the main
    surface to always be landscape full Mixxx.
    """
    landscape_pool = [o for o in hdmi_candidates if _orientation(o) == "landscape"]
    for o in landscape_pool:
        if _persisted_role(o, persisted_state) == "main":
            return o
    return landscape_pool[0] if landscape_pool else None


def _pick_second(
    hdmi_candidates: list[dict[str, Any]],
    persisted_state: dict[str, Any],
    exclude_name: str,
) -> dict[str, Any] | None:
    """Pick the second HDMI output for the portrait Browser, or None.

    The second output does not need to already report a portrait transform;
    ``tools/apply_display_profile.py`` is responsible for rotating it via an
    explicit, named ``output <name> transform ...`` command.
    """
    pool = [o for o in hdmi_candidates if o["name"] != exclude_name]
    for o in pool:
        if _persisted_role(o, persisted_state) == "browser":
            return o
    return pool[0] if pool else None


def _pick_auxiliary(
    dsi_candidates: list[dict[str, Any]],
    touch_inputs: list[dict[str, Any]],
) -> tuple[str | None, str | None, str | None]:
    """Pick the DSI auxiliary output and its touch identifier, or (None, None, None)."""
    if not dsi_candidates:
        return None, None, None
    aux = dsi_candidates[0]
    touch_identifier = touch_inputs[0]["identifier"] if touch_inputs else None
    return aux["name"], AUXILIARY_MODE_WAVEFORM, touch_identifier


def resolve_profile(
    desired: str,
    outputs: list[Any],
    inputs: list[Any],
    persisted_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve the desired display profile into a validated assignment.

    Pure function: no I/O, no side effects, idempotent for identical inputs.
    Never raises for missing/absent hardware; only raises
    ``DisplayProfileError`` for a malformed calling contract.
    """
    if desired not in DESIRED_PROFILES:
        raise DisplayProfileError(f"unknown desired profile: {desired!r}", code="UNKNOWN_PROFILE")
    if not isinstance(outputs, list):
        raise DisplayProfileError("outputs must be a list", code="INVALID_OUTPUTS")
    if not isinstance(inputs, list):
        raise DisplayProfileError("inputs must be a list", code="INVALID_INPUTS")
    state = persisted_state if isinstance(persisted_state, dict) else {}

    main_transform_cfg = state.get("main_transform") if isinstance(state.get("main_transform"), str) else "normal"
    browser_transform_cfg = state.get("browser_transform") if isinstance(state.get("browser_transform"), str) else "270"

    hdmi_candidates = _hdmi_candidates(outputs)
    dsi_candidates = _dsi_candidates(outputs)
    touch_inputs = _touch_inputs(inputs)

    result = dict(_EMPTY_ASSIGNMENT)
    result["desired"] = desired

    def _no_large_display(reason: str) -> dict[str, Any]:
        result["effective"] = PROFILE_NO_LARGE_DISPLAY
        result["reason"] = reason
        return result

    def _apply_waveform_single(main: dict[str, Any], *, reason_prefix: str) -> dict[str, Any]:
        result["effective"] = PROFILE_SINGLE15_WAVEFORM7
        result["main_output"] = main["name"]
        result["main_transform"] = main_transform_cfg
        aux_name, aux_mode, touch_id = _pick_auxiliary(
            [o for o in dsi_candidates if o["name"] != main["name"]], touch_inputs
        )
        result["auxiliary_output"] = aux_name
        result["auxiliary_mode"] = aux_mode
        result["touch_identifier"] = touch_id
        aux_part = f" auxiliary={aux_name}" if aux_name else ""
        result["reason"] = f"{reason_prefix}: main={main['name']}{aux_part}"
        return result

    def _apply_waveform_dual(main: dict[str, Any], second: dict[str, Any], *, reason_prefix: str) -> dict[str, Any]:
        result["effective"] = PROFILE_DUAL15_WAVEFORM7
        result["main_output"] = main["name"]
        result["main_transform"] = main_transform_cfg
        result["browser_output"] = second["name"]
        result["browser_transform"] = browser_transform_cfg
        aux_name, aux_mode, touch_id = _pick_auxiliary(
            [o for o in dsi_candidates if o["name"] not in (main["name"], second["name"])], touch_inputs
        )
        result["auxiliary_output"] = aux_name
        result["auxiliary_mode"] = aux_mode
        result["touch_identifier"] = touch_id
        aux_part = f" auxiliary={aux_name}" if aux_name else ""
        result["reason"] = f"{reason_prefix}: main={main['name']} browser={second['name']}{aux_part}"
        return result

    if desired == PROFILE_NO_LARGE_DISPLAY:
        return _no_large_display(
            "no_large_display explicitly selected; audio/session remain active, "
            "no large-display surface is assigned"
        )

    if desired == PROFILE_SINGLE15_WAVEFORM7:
        main = _pick_main(hdmi_candidates, state)
        if main is None:
            return _no_large_display(
                "NO_USABLE_OUTPUT: no usable landscape 15-inch-class HDMI output "
                "found; audio/session left running"
            )
        return _apply_waveform_single(main, reason_prefix="resolved single15_waveform7")

    if desired == PROFILE_SINGLE15_ONLY:
        main = _pick_main(hdmi_candidates, state)
        if main is None:
            return _no_large_display(
                "NO_USABLE_OUTPUT: no usable landscape 15-inch-class HDMI output "
                "found; audio/session left running"
            )
        result["effective"] = PROFILE_SINGLE15_ONLY
        result["main_output"] = main["name"]
        result["main_transform"] = main_transform_cfg
        # Explicit operator choice: never assign the DSI auxiliary here, even
        # when a DSI panel is physically present.
        result["auxiliary_output"] = None
        result["auxiliary_mode"] = None
        result["touch_identifier"] = None
        result["reason"] = (
            f"resolved single15_only: main={main['name']} "
            "(DSI auxiliary intentionally not assigned)"
        )
        return result

    if desired == PROFILE_DUAL15_WAVEFORM7:
        main = _pick_main(hdmi_candidates, state)
        if main is None:
            return _no_large_display(
                "NO_USABLE_OUTPUT: no usable landscape 15-inch-class HDMI output "
                "found; audio/session left running"
            )
        second = _pick_second(hdmi_candidates, state, main["name"])
        if second is None:
            fallback = _apply_waveform_single(main, reason_prefix="resolved single15_waveform7 fallback")
            fallback["reason"] = (
                "second HDMI output missing: retained dual15_waveform7 as the "
                "desired preference but resolved single15_waveform7 behavior "
                f"for this session (main={main['name']})"
            )
            return fallback
        return _apply_waveform_dual(main, second, reason_prefix="resolved dual15_waveform7")

    # PROFILE_AUTO: meta-profile, never itself an effective value.
    main = _pick_main(hdmi_candidates, state)
    if main is None:
        return _no_large_display(
            "AUTO_RESOLVED: no usable landscape 15-inch-class HDMI output found; "
            "audio/session left running"
        )
    second = _pick_second(hdmi_candidates, state, main["name"])
    if second is not None:
        resolved = _apply_waveform_dual(main, second, reason_prefix="AUTO_RESOLVED to dual15_waveform7")
    else:
        resolved = _apply_waveform_single(main, reason_prefix="AUTO_RESOLVED to single15_waveform7")
    resolved["desired"] = PROFILE_AUTO
    return resolved


def _load_json_arg(value: str) -> Any:
    path = Path(value)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RPi-DJ display profile resolver")
    parser.add_argument("--desired", required=True, choices=DESIRED_PROFILES)
    parser.add_argument("--outputs", required=True, help="Path to get_outputs JSON, or raw JSON")
    parser.add_argument("--inputs", required=True, help="Path to get_inputs JSON, or raw JSON")
    parser.add_argument(
        "--state",
        default="{}",
        help="Path to persisted display-profile state JSON, or raw JSON",
    )
    args = parser.parse_args(argv)

    try:
        outputs = _load_json_arg(args.outputs)
        inputs = _load_json_arg(args.inputs)
        state = _load_json_arg(args.state)
        assignment = resolve_profile(args.desired, outputs, inputs, state)
        print(json.dumps(assignment, indent=2))
        return 0
    except DisplayProfileError as exc:
        sys.stderr.write(f"display_profile error [{exc.code}]: {exc}\n")
        return 1
    except (json.JSONDecodeError, OSError) as exc:
        sys.stderr.write(f"display_profile input error: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
