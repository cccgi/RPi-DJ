"""Shared constants. Camelot tables and section colours are copied from PulseCrate-AI backend/config.py
and backend/tracksense_engine.py so results stay comparable."""
from typing import Any, Dict, Tuple

SR = 11025  # analysis rate: everything runs at 11,025 Hz mono (4x less RAM than 44.1 kHz)

PITCH_CLASSES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

CAMELOT_MAJOR = {
    "B": "1B", "F#": "2B", "C#": "3B", "Ab": "4B", "Eb": "5B", "Bb": "6B",
    "F": "7B", "C": "8B", "G": "9B", "D": "10B", "A": "11B", "E": "12B",
}
CAMELOT_MINOR = {
    "Ab": "1A", "Eb": "2A", "Bb": "3A", "F": "4A", "C": "5A", "G": "6A",
    "D": "7A", "A": "8A", "E": "9A", "B": "10A", "F#": "11A", "C#": "12A",
}

# Camelot number (1..12) -> (major root pitch-class index, relative minor root index)
CAMELOT_NUMBER_TO_ROOTS: Dict[int, Tuple[int, int]] = {}
for _i, _pc in enumerate(PITCH_CLASSES):
    CAMELOT_NUMBER_TO_ROOTS[int(CAMELOT_MAJOR[_pc][:-1])] = (_i, (_i - 3) % 12)

SECTION_COLORS: Dict[str, Dict[str, Any]] = {
    "trim":         {"hex": "#475569", "r": 71,  "g": 85,  "b": 105},
    "intro":        {"hex": "#28E214", "r": 40,  "g": 226, "b": 20},
    "verse":        {"hex": "#00B4FF", "r": 0,   "g": 180, "b": 255},
    "pre_chorus":   {"hex": "#38BDF8", "r": 56,  "g": 189, "b": 248},
    "chorus":       {"hex": "#F43F5E", "r": 244, "g": 63,  "b": 94},
    "post_chorus":  {"hex": "#FB7185", "r": 251, "g": 113, "b": 133},
    "buildup":      {"hex": "#FFB400", "r": 255, "g": 180, "b": 0},
    "drop":         {"hex": "#E61428", "r": 230, "g": 20,  "b": 40},
    "break":        {"hex": "#60A5FA", "r": 96,  "g": 165, "b": 250},
    "breakdown":    {"hex": "#3878FF", "r": 56,  "g": 120, "b": 255},
    "bridge":       {"hex": "#818CF8", "r": 129, "g": 140, "b": 248},
    "groove":       {"hex": "#10B981", "r": 16,  "g": 185, "b": 129},
    "instrumental": {"hex": "#14B8A6", "r": 20,  "g": 184, "b": 166},
    "outro":        {"hex": "#A03CFF", "r": 160, "g": 60,  "b": 255},
}


def camelot_compatible(a: str, b: str) -> bool:
    """Same key, relative major/minor, or +-1 on the wheel with the same letter."""
    try:
        na, la = int(a[:-1]), a[-1]
        nb, lb = int(b[:-1]), b[-1]
    except (ValueError, IndexError):
        return False
    if na == nb:
        return True
    d = abs(na - nb)
    return la == lb and d in (1, 11)
