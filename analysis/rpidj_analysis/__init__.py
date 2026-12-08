"""RPi-DJ on-device track analysis (stem-free port of PulseCrate-AI's TrackSense features).

features.py : heavy per-track extraction (decode, beat grid, phrase key, vocal activity, phrase stats)
rules.py    : cheap rules on top of the features (sections, energy, auto cues); re-runnable with new params
See plans/TRACKSENSE-PORT.md.
"""
ANALYZER_VERSION = "0.1.0"
