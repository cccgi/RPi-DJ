#!/usr/bin/env python3
"""FLX-10 hardware coverage audit: every control rekordbox knows vs what RPi-DJ handles.

Reference = rekordbox's own DDJ-FLX10 map (Contents/Resources/MidiMappings/DDJ-FLX10.midi.csv of the user's
rekordbox.app; read from its path, never copied into this repo). Each row is expanded to concrete MIDI messages:
  * input "SSDD" + deck columns 0..3  -> status low nibble = deck column (channels 1-4)
  * Pad rows: deck columns 7,9,11,13 (8,10,12,14 = SHIFT) are the pad MIDI channels
  * a deck column holding 4 hex digits is the full message for that deck (e.g. LOAD 9646..9649)
  * KnobSliderHiRes = 14-bit: MSB at data1, LSB at data1+0x20
  * rows starting with '#' are hardware messages rekordbox ignores (listed, not required)
Ours = Mixxx XML <control> (status, midino) + script runtime handlers + rpi-dj-core flxinput.py (aseqdump reader).

Usage: python3 tools/flx10_mapping_audit.py <DDJ-FLX10.midi.csv> [out.md]
"""
from __future__ import annotations

import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / "controllers/flx10/Pioneer-DDJ-FLX10.midi.xml"
HEX4 = re.compile(r"[0-9A-Fa-f]{4}")


def rb_rows(path: Path):
    rows, section = [], ""
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.reader(f):
            if not r or not any(x.strip() for x in r):
                continue
            if r[0].startswith("@") or r[0].startswith("#name"):
                continue
            if r[0].startswith("# ") and not any(x.strip() for x in r[1:]):
                section = r[0][2:].strip()
                continue
            r += [""] * (15 - len(r))
            rows.append({"section": section, "ignored": r[0].startswith("#"), "name": r[0].lstrip("#") or r[1],
                         "function": r[1], "type": r[2], "input": r[3], "in_decks": r[4:8],
                         "output": r[8], "out_decks": r[9:13], "option": r[13], "comment": r[14]})
    return rows


def expand(code: str, decks: list, typ: str):
    """-> list of (deck or None, status, data1) for one row's input or output column."""
    out = []
    if any(HEX4.fullmatch(d or "") for d in decks):
        for i, d in enumerate(decks):
            if HEX4.fullmatch(d or ""):
                out.append((i + 1, int(d[:2], 16), int(d[2:], 16)))
        return out
    if not HEX4.fullmatch(code or ""):
        return out
    st, d1 = int(code[:2], 16), int(code[2:], 16)
    if any(d.strip().isdigit() for d in decks):
        for i, d in enumerate(decks):
            if d.strip().isdigit():
                out.append((i + 1, (st & 0xF0) | int(d), d1))
    else:
        out.append((None, st, d1))
    if typ == "KnobSliderHiRes":
        out += [(dk, s, d + 0x20) for dk, s, d in out]
    return out


def ours():
    handled = {}                                         # (status, data1) -> where
    root = ET.parse(XML).getroot()
    for c in root.iter("control"):
        st, no = int(c.findtext("status"), 16), int(c.findtext("midino"), 16)
        handled.setdefault((st, no), f"xml {c.findtext('group')} {c.findtext('key') or ''}".strip())
    for st in range(0x97, 0x9F):                         # script init: pads (midino 0 is bound in the XML)
        for no in range(1, 128):                         # all 8 pad modes since 2026-12-09
            handled.setdefault((st, no), "js padInputHandler")
    for no in range(0x14, 0x18):
        handled.setdefault((0x9F, no), "js timeModeHandler")
    core = {(0xB6, 0x40): "core browse", (0x96, 0x46): "core LOAD L", (0x96, 0x47): "core LOAD R",
            (0x96, 0x65): "core BACK", (0x96, 0x7A): "core VIEW", (0xB4, 0x02): "core fx level",
            (0xB4, 0x22): "core fx level LSB", (0x94, 0x46): "core fx on/off state",
            (0x94, 0x47): "core fx on", (0x94, 0x43): "core fx release", (0x94, 0x4A): "core BEAT<",
            (0x94, 0x4B): "core BEAT>", (0x94, 0x66): "core fx AUTO", (0x94, 0x6B): "core fx TAP"}
    for n in range(0x20, 0x2E):
        core[(0x94, n)] = "core fx select"
    for n in range(0x10, 0x17):
        core[(0x94, n)] = "core fx ch"
    for ch in range(4):
        core[(0xB0 + ch, 0x1F)] = "core jog zoom (SHIFT+jog)"
        core[(0x90 + ch, 0x3C)] = "core deck select state"
        for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0x7A, 0x7B, 0x7C, 0x7D, 0x7E, 0x7F, 0x00):
            core[(0x90 + ch, n)] = "core jog mode (SHIFT+PAGE)"
    for n, what in ((0x48, "core LOAD deck 3"), (0x49, "core LOAD deck 4"), (0x66, "core Area"),
                    (0x67, "core Tag"), (0x68, "core Related")):
        core[(0x96, n)] = what
    for n in list(range(0x00, 0x06)) + list(range(0x08, 0x0E)):
        core[(0x96, n)] = "core colorfx load"
    for ch in range(4):
        for n, what in ((0x51, "CUE CALL <"), (0x53, "CUE CALL >"), (0x3D, "MEMORY"), (0x3E, "DELETE"),
                        (0x59, "MIX POINT SELECT <"), (0x5A, "MIX POINT SELECT >"), (0x49, "MPL EXIT"),
                        (0x42, "MPL DECK"), (0x4A, "MPL LINK"), (0x43, "MPL SILENT")):
            core[(0x90 + ch, n)] = "core " + what
    for k, v in core.items():
        handled[k] = (handled[k] + " + " + v) if k in handled else v
    outs = {(int(o.findtext("status"), 16), int(o.findtext("midino"), 16)) for o in root.iter("output")}
    return handled, outs


# Rows rekordbox maps that are deliberately NOT a Mixxx control, with the reason (reviewed 2026-12-09).
NOT_APPLICABLE = {
    "PeerUsbPortName.USBA": "state: which USB port the other computer uses (rekordbox PC-to-PC DJ); one host here",
    "PeerUsbPortName.USBB": "state: as USB A",
    "DualDeckState13": "state: the FLX-10 runs DUAL DECK itself (it sends both decks' notes); nothing to do",
    "DualDeckState24": "state: as 1/3",
    "MicFXState": "state of the FLX-10's ON-BOARD mic effect (not processed by the host)",
    "MicFXLevel": "level of the FLX-10's ON-BOARD mic effect",
    "ShiftFuncDisp": "state: the unit shows its SHIFT functions on its own screens",
    "JogIndicatorInterval": "rekordbox internal timing parameter (FFFx = not MIDI)",
    "JogRatency": "rekordbox internal timing parameter (FFFx = not MIDI)",
    "MidiOutInterval": "rekordbox internal timing parameter (FFFx = not MIDI)",
}
# Utility settings rekordbox SENDS to the unit (its Preferences > Controller page); the unit keeps its own values.
SETTING_PREFIX = ("illumination",)


def main() -> int:
    csv_path = Path(sys.argv[1])
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs/research/flx10-control-coverage.md"
    rows = rb_rows(csv_path)
    handled, outs = ours()
    lines, missing, ign_missing, out_missing, na = [], [], [], [], []
    for r in rows:
        msgs = expand(r["input"], r["in_decks"], r["type"])
        if not msgs:
            continue
        miss = [(dk, s, d) for dk, s, d in msgs if (s, d) not in handled]
        status = "OK" if not miss else ("PART" if len(miss) < len(msgs) else "MISSING")
        where = sorted({handled[(s, d)] for _, s, d in msgs if (s, d) in handled})
        rec = (r, status, msgs, miss, where)
        lines.append(rec)
        if status != "OK":
            if r["name"] in NOT_APPLICABLE or r["section"] in SETTING_PREFIX:
                na.append(rec)
            else:
                (ign_missing if r["ignored"] else missing).append(rec)
    for r in rows:
        if r["ignored"]:
            continue
        om = expand(r["output"], r["out_decks"], r["type"])
        if om and not any((s, d) in outs for _, s, d in om):
            out_missing.append((r, om))

    def m(msgs):
        return " ".join(f"{s:02X}{d:02X}" for _, s, d in msgs[:4]) + (" …" if len(msgs) > 4 else "")

    md = ["# FLX-10 control coverage: rekordbox's map vs RPi-DJ", "",
          "Generated by `tools/flx10_mapping_audit.py` from rekordbox's own `DDJ-FLX10.midi.csv` (input side) and",
          "our Mixxx XML, script runtime handlers and core `flxinput.py`. Re-run after every mapping change.", "",
          f"* rekordbox rows with a MIDI input: **{len(lines)}**",
          f"* fully handled: **{sum(1 for x in lines if x[1] == 'OK')}**",
          f"* NOT handled (rekordbox uses them): **{len(missing)}**",
          f"* not applicable to Mixxx (states / unit settings, reasons in section 1b): {len(na)}",
          f"* not handled, rekordbox ignores them too (`#` rows): {len(ign_missing)}",
          f"* rekordbox outputs our XML never sends: {len(out_missing)} (script-driven LEDs are not counted here)", "",
          "## 1. Controls rekordbox uses that we do NOT handle", "",
          "| section | name | hardware (function) | type | MIDI (deck 1..4) | missing | comment |",
          "|---|---|---|---|---|---|---|"]
    for r, st, msgs, miss, where in missing:
        md.append(f"| {r['section']} | {r['name']} | {r['function']} | {r['type']} | {m(msgs)} | "
                  f"{st} {m(miss)} | {r['comment']} |")
    md += ["", "## 1b. Not applicable (deliberately not mapped)", "",
           "| name | MIDI | reason |", "|---|---|---|"]
    for r, st, msgs, miss, where in na:
        why = NOT_APPLICABLE.get(r["name"]) or ("unit utility setting rekordbox sends TO the FLX-10 "
                                                "(the unit keeps its own); 9F45 AutoStandby is a wake-issue lead")
        md.append(f"| {r['name']} | {m(msgs)} | {why} |")
    md += ["", "## 2. LED / indicator / setting outputs rekordbox sends that our XML never sends", "",
           "| section | name | type | MIDI out | comment |", "|---|---|---|---|---|"]
    for r, om in out_missing:
        md.append(f"| {r['section']} | {r['name']} | {r['type']} | {m(om)} | {r['comment']} |")
    md += ["", "## 3. Full table (every rekordbox input row)", "",
           "| status | section | name | function | MIDI | handled by |", "|---|---|---|---|---|---|"]
    for r, st, msgs, miss, where in lines:
        md.append(f"| {st}{' (rb-ignored)' if r['ignored'] else ''} | {r['section']} | {r['name']} | "
                  f"{r['function']} | {m(msgs)} | {'; '.join(where)[:90]} |")
    dest.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"rows {len(lines)}  ok {sum(1 for x in lines if x[1] == 'OK')}  missing {len(missing)}  "
          f"n/a {len(na)}  rb-ignored-missing {len(ign_missing)}  outputs-missing {len(out_missing)}  -> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
