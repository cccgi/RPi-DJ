"""rpi-dj-core engine: deck state, command router, safety rules and the Mix Point Link director, on top of the
patch-free bridge (link.py) and the patch-free loader (loader.py).

State comes from watched controls (Mixxx pushes changes) + playposition polled at 10 Hz. Every UI action is a
command here; the UI holds no state of its own (plan 3.3/3.4). Safety rules live here, not in the UI:
  * load lock: refuse a load into a deck that is playing, on air, or that the DJ locked;
  * needle search (seek) and memory-cue jumps only when the deck is paused;
  * shutdown only with an explicit confirmation flag and nothing on air (power_action.py checks again).
"""
from __future__ import annotations

import json
import os
import pickle
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .beatfx import BeatFx
from .colorfx import ColorFx
from .library import Library
from .link import Link
from .loader import PREVIEW, LoadError, Loader

DECKS = (1, 2, 3, 4)
PADS = range(1, 9)
MEMORY = range(17, 37)              # Mixxx has 36 hotcues; FLX-10 HOT CUE pads use 1-16 (its page 2 = 9-16,
                                    # rekordbox csv), memory cues 17-36 (was 9-36 until 2026-12-09: page 2 clobbered them)
DECK_KEYS = ("play", "track_loaded", "duration", "file_bpm", "bpm", "rate", "rateRange", "keylock",
             "sync_enabled", "sync_leader", "beatjump_size", "loop_enabled", "quantize", "volume", "pfl",
             "orientation", "end_of_track", "track_samplerate")
MIXER_KEYS = (("[Master]", "crossfader"), ("[Mixer Profile]", "xFaderMode"), ("[Mixer Profile]", "xFaderCurve"),
              ("[Recording]", "status"), ("[Microphone]", "talkover"), ("[Master]", "duckStrength"),
              ("[PreviewDeck1]", "play"), ("[PreviewDeck1]", "duration"))
RANGES = (0.06, 0.10, 0.16, 0.50)
JUMPS = (1, 2, 4, 8, 16, 32, 64)
XF_CURVES = {"smooth": (1, 1.0), "mid": (0, 4.0), "cut": (0, 1000.0)}       # (xFaderMode, xFaderCurve 0.6..1000)
TALK_LEVELS = {"low": 0.5, "mid": 0.75, "high": 0.9}                          # [Master] duckStrength
FLX10_ID = "2b73:0041"
POWER_SOCK = "/run/rpi-dj/power-action.sock"
FEATURES = Path("/var/lib/rpi-dj/library/features")
ANALYSIS = Path("/opt/rpi-dj/analysis")
EFFECTS_XML = Path("/var/lib/rpi-dj/profiles/2gb/mixxx/effects.xml")   # Mixxx 2.5 visible-effects order
MIXXX_ECHO = "org.mixxx.effects.echo"
JOG_MODES = ("wave", "art")                 # jogd: centre picture = RPi-DJ logo / the track's embedded cover art
JOG_MODE_NAMES = {"wave": "WAVEFORM + LOGO", "art": "WAVEFORM + COVER ART"}
JOG_ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5)    # x 150 columns/s; jogd caps zoom-in at 65000 columns per track (~1.45x at 5 min)
JOG_ZOOM_DEFAULT = 2
JOG_ZOOM_TICKS = 12                         # jog ticks per zoom step (a short nudge, not a full turn)
LOAD_MODES = ("normal", "locked", "free")      # LOAD LOCK button cycles these


AUDIO_BUFFER_FILE = Path("/var/lib/rpi-dj/audio-buffer")   # read by mixxx_resident.py before every Mixxx start
AUDIO_BUFFERS = {2: 2.9, 3: 5.8, 4: 11.6, 5: 23.2}          # Mixxx latency index -> ms (2^(n+5) frames @ 44.1 kHz)
MIXXX_BIN = "/usr/local/bin/mixxx-rpi-dj"     # symlink -> /opt/mixxx-2.6/bin/mixxx (2.5 fallback: /usr/bin/mixxx.rpi-dj-patched)


def audio_buffer_index() -> int:
    try:
        i = int(AUDIO_BUFFER_FILE.read_text().strip())
        return i if i in AUDIO_BUFFERS else 4
    except (OSError, ValueError):
        return 4


def flx10_unlocked() -> bool:
    """flx10_unlock.py (run by udev on every FLX-10 USB add) writes the unlocked device's '<bus>-<dev>' token."""
    try:
        tok = Path("/run/rpi-dj/flx10-ready").read_text().strip()
        for d in Path("/sys/bus/usb/devices").iterdir():
            idv = d / "idVendor"
            if idv.exists() and idv.read_text().strip() == "2b73" and (d / "idProduct").read_text().strip() == "0041":
                return tok == f"{(d / 'busnum').read_text().strip()}-{(d / 'devnum').read_text().strip()}"
    except OSError:
        pass
    return False


def G(n: int) -> str:
    return f"[Channel{n}]"


class CommandError(Exception):
    pass


class Engine:
    def __init__(self, link: Optional[Link] = None, lib: Optional[Library] = None):
        self.lib = lib or Library()
        self.link = link or Link(on_change=self._on_change, on_hello=self._on_hello)
        if link is not None:
            link.on_change, link.on_hello = self._on_change, self._on_hello
        self.loader = Loader(self.link, self.lib)
        self.v = self.link.values                     # (group, key) -> value, kept current by the link
        self.pos: Dict[int, float] = {n: 0.0 for n in DECKS}
        self.track_of: Dict[int, Optional[str]] = {n: None for n in DECKS}
        self._ident_tried: Dict[int, float] = {}       # deck -> duration already tried by the slow-loop identify
        # Rolling snapshot of loaded decks (track id, position fraction), so ANY Mixxx restart (FLX-10 wake from
        # standby, crash) reloads them, not only the restarts the core asks for. 2026-12-08: deck 3 was lost on a wake.
        self._last_loaded: Dict[int, Tuple[str, float]] = {}
        self._hello_at = 0.0
        # normal = a playing deck is protected (off-air: 2nd LOAD within 4 s replaces); locked = never load;
        # free ("UNLOCKED") = LOAD always replaces, even a playing on-air deck
        self.lock: Dict[int, str] = {n: "normal" for n in DECKS}
        self.loading: Dict[int, bool] = {n: False for n in DECKS}
        self._load_arm: Dict[int, float] = {}          # deck -> time of a refused load into a playing, off-air deck
        self.flx_present = False
        self.flx_audio = False                        # FLX-10 vendor-unlocked (else silent + "NO AUDIO DRIVER")
        self.audio_buf = audio_buffer_index()
        self._restore: Dict[int, Tuple[str, float]] = {}   # decks to reload after an engine restart we caused
        self.mixxx_ok = False
        self.toast: Tuple[float, str] = (0.0, "")
        self.mix: Optional[Dict[str, Any]] = None     # armed/running Mix Point Link
        self._mix_stop = threading.Event()
        self.automix: Dict[str, Any] = {"on": False, "mixes": 0, "next": "", "msg": "", "log": []}
        # FLX-10 jog screens (drawn by rpi-dj-jogd from this state): SHIFT + PAGE </> cycles that deck's display mode
        # (the stock FLX-10 gesture, manual p.33/43), SHIFT + jog zooms per deck. VIEW belongs to the browser.
        self.jog: Dict[str, Any] = {"mode": {str(n): JOG_MODES[0] for n in DECKS},
                                    "zoom": {str(n): JOG_ZOOM_DEFAULT for n in DECKS},
                                    # SYSTEM-tab A/B tests on the real jog screens (jogd reads them from state):
                                    # variant = xx 27 Digital Marker byte set A-D, grid = xx 2f beats | dense | none
                                    "variant": "C", "grid": "beats"}
        self._jog_ticks: Dict[int, int] = {n: 0 for n in DECKS}
        self._am_stop = threading.Event()
        self._am_thread: Optional[threading.Thread] = None
        self.version = 0                             # bumps on every state change (UI redraw hint)
        # FLX-10 BEAT FX section -> Pro Club FX in effect unit 1 (beatfx.py); pushed to Mixxx once it answers
        self.beatfx = BeatFx(self.link, self._effect_index, self.say, self.v, self.on_air)
        self.colorfx = ColorFx(self.link, self._effect_index, self.say)   # FLX-10 SOUND COLOR FX buttons
        self.mp_sel: Dict[int, Dict[str, Any]] = {}  # Mix Point Link: section the DJ picked per deck (SELECT </>)
        self.beatfx.reset_after_restart()
        self._watch_all()
        threading.Thread(target=self._poll_loop, name="poll", daemon=True).start()
        threading.Thread(target=self._slow_loop, name="slow", daemon=True).start()

    # ------------------------------------------------------------------ state plumbing
    def _watch_all(self) -> None:
        keys: List[Tuple[str, str]] = []
        for n in DECKS:
            keys += [(G(n), k) for k in DECK_KEYS]
            keys += [(G(n), f"hotcue_{i}_status") for i in PADS]
            keys += [(G(n), f"hotcue_{i}_position") for i in MEMORY]
        keys += list(MIXER_KEYS)
        self.link.watch(keys)

    def _on_hello(self) -> None:
        self.say("Mixxx restarted · reconnected")
        self._hello_at = time.monotonic()
        self.beatfx.reset_after_restart()
        if not self._restore and self._last_loaded:
            self._restore = dict(self._last_loaded)  # restart we did not cause: bring back what was loaded
        if self._restore:
            threading.Thread(target=self._restore_decks, args=(dict(self._restore),), daemon=True).start()
            self._restore = {}

    def _restore_decks(self, decks: Dict[int, Tuple[str, float]]) -> None:
        """Reload the tracks that were on the decks before an engine restart we caused (audio buffer change)."""
        time.sleep(4)                                  # let Mixxx finish its library/controller start-up
        for n, (tid, frac) in sorted(decks.items()):
            for _ in range(3):
                try:
                    self.load(n, tid)
                    self.link.set([(G(n), "playposition", frac)])
                    break
                except Exception:                      # noqa: BLE001 -- engine still waking up: retry
                    time.sleep(3)
        self.say("Decks restored")

    def set_audio_buffer(self, idx: int) -> Dict[str, Any]:
        """Audio buffer size (SYSTEM tab). Mixxx applies a buffer only when it opens the device, so this saves the
        choice (mixxx_resident.py writes it into soundconfig.xml before each start) and restarts Mixxx; loaded decks
        come back at the same position. Refused while any deck plays: the restart is a ~10 s audio gap."""
        if idx not in AUDIO_BUFFERS:
            raise CommandError("bad buffer size")
        if any(self.v.get((G(n), "play"), 0) > 0 for n in DECKS):
            raise CommandError("Stop all decks first · changing the buffer restarts the audio engine (~10 s)")
        if idx == self.audio_buf:
            return {"index": idx, "ms": AUDIO_BUFFERS[idx], "restarted": False}
        tmp = AUDIO_BUFFER_FILE.with_suffix(".tmp")
        tmp.write_text(f"{idx}\n")
        tmp.replace(AUDIO_BUFFER_FILE)
        self.audio_buf = idx
        self.restart_engine(f"Audio buffer {AUDIO_BUFFERS[idx]} ms · restarting the audio engine…")
        return {"index": idx, "ms": AUDIO_BUFFERS[idx], "restarted": True}

    def restart_engine(self, why: str = "Restarting the audio engine…") -> Dict[str, Any]:
        """Restart Mixxx (e.g. after installing effects or changing the buffer): remembers loaded decks + positions,
        SIGTERMs Mixxx, the supervisor relaunches it, _on_hello reloads the decks. Refused while any deck plays."""
        if any(self.v.get((G(n), "play"), 0) > 0 for n in DECKS):
            raise CommandError("Stop all decks first · this restarts the audio engine (~10 s)")
        self._restore = {}
        for n in DECKS:
            dur = self.v.get((G(n), "duration"), 0.0)
            if dur > 0 and not self.track_of.get(n):
                self._identify(n)                       # core restarted after the load: learn the track first
            if dur > 0 and self.track_of.get(n):
                self._restore[n] = (self.track_of[n], min(1.0, self.pos[n] / dur))
        out = subprocess.run(["pgrep", "-f", "^" + MIXXX_BIN], capture_output=True, text=True)
        for pid in out.stdout.split():
            try:
                os.kill(int(pid), signal.SIGTERM)       # the supervisor relaunches it
            except (OSError, ValueError):
                pass
        self.say(why)
        self.version += 1
        return {"restarted": True, "decks": sorted(self._restore)}

    def _on_change(self, key: Tuple[str, str], value: float) -> None:
        self.version += 1
        g, k = key
        if not g.startswith("[Channel"):
            return
        n = int(g[8:-1])
        if k == "duration":
            threading.Thread(target=self._identify, args=(n,), daemon=True).start()
        elif k == "play" and value > 0:
            tid = self.track_of.get(n)
            if tid:
                self.lib.add_history(tid)

    def _identify(self, n: int) -> None:
        """Which track is on deck n -- also for loads done on the FLX-10 itself."""
        time.sleep(0.3)                                # let file_bpm follow duration
        dur = self.v.get((G(n), "duration"), 0.0)
        bpm = self.link.get1(G(n), "file_bpm")
        t = self.lib.identify(dur, bpm) if dur > 0 else None
        self.track_of[n] = t["id"] if t else None
        self.version += 1

    def _poll_loop(self) -> None:
        while True:
            t0 = time.monotonic()
            loaded = [n for n in DECKS if self.v.get((G(n), "duration"), 0) > 0]
            if loaded:
                r = self.link.get([(G(n), "playposition") for n in loaded], timeout=0.3)
                for n in loaded:
                    p = r[(G(n), "playposition")]
                    if p is not None:
                        self.pos[n] = max(0.0, p) * self.v.get((G(n), "duration"), 0.0)
                self.version += 1
            time.sleep(max(0.02, 0.1 - (time.monotonic() - t0)))

    def _slow_loop(self) -> None:
        last_full = time.monotonic()
        while True:
            try:
                out = subprocess.run(["lsusb", "-d", FLX10_ID], capture_output=True, text=True, timeout=5)
                self.flx_present = out.returncode == 0 and bool(out.stdout.strip())
            except (OSError, subprocess.TimeoutExpired):
                pass
            self.flx_audio = self.flx_present and flx10_unlocked()
            ok = self.link.ping(timeout=1.5)
            if ok:                                     # audio health for SYSTEM (polled: usage changes every buffer)
                r = self.link.get([("[Master]", "latency"), ("[Master]", "audio_latency_usage"),
                                   ("[Master]", "audio_latency_overload_count")], timeout=1.0)
                for k, val in r.items():
                    if val is not None:
                        self.v[k] = val
            # Mixxx came back, or every 30 s: re-send all watches; the W replies carry current values, so any
            # change lost on the way heals itself.
            if ok and (not self.mixxx_ok or time.monotonic() - last_full > 30):
                self.link.rewatch_all()
                last_full = time.monotonic()
            self.mixxx_ok = ok
            if ok and time.monotonic() - self._hello_at > 20:   # snapshot (not while a restore is settling)
                for n in DECKS:
                    dur = self.v.get((G(n), "duration"), 0.0)
                    if dur > 0 and self.track_of.get(n):
                        self._last_loaded[n] = (self.track_of[n], min(1.0, self.pos[n] / dur))
                    elif dur <= 0:
                        self._last_loaded.pop(n, None)
            if ok:                                     # decks loaded before this core started: identify them once
                for n in DECKS:
                    dur = self.v.get((G(n), "duration"), 0.0)
                    if dur > 0 and not self.track_of.get(n) and self._ident_tried.get(n) != dur:
                        self._ident_tried[n] = dur
                        self._identify(n)
            self.version += 1
            time.sleep(3)

    # ------------------------------------------------------------------ jog screens (VIEW / SHIFT + jog)
    def jog_view(self, n: int = 0, step: int = 1, mode: str = "") -> str:
        """SHIFT + PAGE </>: previous/next jog screen mode of deck n (n = 0: all decks), or set one."""
        decks = [n] if n in DECKS else list(DECKS)
        cur = self.jog["mode"][str(decks[0])]
        nxt = mode if mode in JOG_MODES else JOG_MODES[(JOG_MODES.index(cur) + step) % len(JOG_MODES)]
        for d in decks:
            self.jog["mode"][str(d)] = nxt
        self.say(("Jog screens" if len(decks) > 1 else f"Deck {decks[0]} jog screen") + ": " + JOG_MODE_NAMES[nxt])
        return nxt

    def jog_zoom(self, n: int, ticks: int) -> None:
        """SHIFT + jog turn: zoom that deck's jog waveform one step per JOG_ZOOM_TICKS (CW = zoom in)."""
        if n not in DECKS:
            return
        t = self._jog_ticks[n] + ticks
        steps, self._jog_ticks[n] = int(t / JOG_ZOOM_TICKS), t - int(t / JOG_ZOOM_TICKS) * JOG_ZOOM_TICKS
        if not steps:
            return
        i = max(0, min(len(JOG_ZOOMS) - 1, self.jog["zoom"][str(n)] + steps))
        if i != self.jog["zoom"][str(n)]:
            self.jog["zoom"][str(n)] = i
            self.say(f"Deck {n} jog zoom {JOG_ZOOMS[i]:g}x")

    def say(self, msg: str) -> None:
        self.toast = (time.time(), msg)
        self.version += 1

    # ------------------------------------------------------------------ snapshot
    def on_air(self, n: int) -> bool:
        if self.v.get((G(n), "play"), 0) <= 0 or self.v.get((G(n), "volume"), 1.0) < 0.02:
            return False
        xf, orient = self.v.get(("[Master]", "crossfader"), 0.0), self.v.get((G(n), "orientation"), 1.0)
        if orient == 0 and xf >= 0.99:
            return False
        if orient == 2 and xf <= -0.99:
            return False
        return True

    def _cue_sec(self, n: int, samples: float) -> float:
        sr = self.v.get((G(n), "track_samplerate"), 0.0) or 44100.0
        return samples / 2.0 / sr                     # hotcue positions are stereo samples

    def deck(self, n: int) -> Dict[str, Any]:
        g, v = G(n), self.v
        tid = self.track_of[n]
        t = self.lib.by_id.get(tid) if tid else None
        dur = v.get((g, "duration"), 0.0)
        mem = sorted(round(self._cue_sec(n, v[(g, f"hotcue_{i}_position")]), 3) for i in MEMORY
                     if v.get((g, f"hotcue_{i}_position"), -1) >= 0)
        return {
            "n": n, "loaded": dur > 0, "loading": self.loading[n], "track_id": tid,
            "title": (t or {}).get("title") or ("Unknown track" if dur > 0 else ""),
            "artist": (t or {}).get("artist", ""), "key": (t or {}).get("key") or "",
            "key_last": (t or {}).get("key_last") or "", "energy": (t or {}).get("energy") or 0,
            "bpm": round(v.get((g, "bpm"), 0.0), 2), "file_bpm": round(v.get((g, "file_bpm"), 0.0), 2),
            "duration": dur, "pos": self.pos[n], "play": v.get((g, "play"), 0) > 0,
            "range": v.get((g, "rateRange"), 0.08), "keylock": v.get((g, "keylock"), 0) > 0,
            "sync": v.get((g, "sync_enabled"), 0) > 0, "jump": v.get((g, "beatjump_size"), 4.0),
            "loop": v.get((g, "loop_enabled"), 0) > 0, "on_air": self.on_air(n), "lock": self.lock[n] == "locked", "load_mode": self.lock[n],
            "pads": [v.get((g, f"hotcue_{i}_status"), 0) > 0 for i in PADS], "memory": mem,
        }

    def snapshot(self) -> Dict[str, Any]:
        v = self.v
        mode, curve = v.get(("[Mixer Profile]", "xFaderMode"), 0), v.get(("[Mixer Profile]", "xFaderCurve"), 1.0)
        xf = min(XF_CURVES, key=lambda k: abs(XF_CURVES[k][0] - mode) * 10 + abs(XF_CURVES[k][1] - curve) / 100)
        duck = v.get(("[Master]", "duckStrength"), 0.9)
        talk = min(TALK_LEVELS, key=lambda k: abs(TALK_LEVELS[k] - duck))
        m = self.mix
        return {
            "t": time.time(), "version": self.version,
            "decks": {str(n): self.deck(n) for n in DECKS},
            "mixer": {"xfader": v.get(("[Master]", "crossfader"), 0.0), "xf_curve": xf,
                      "rec": v.get(("[Recording]", "status"), 0) > 0,
                      "talkover": v.get(("[Microphone]", "talkover"), 0) > 0, "talk_level": talk,
                      "preview": v.get(("[PreviewDeck1]", "play"), 0) > 0},
            "flx": self.flx_present, "flx_audio": self.flx_audio, "mixxx": self.mixxx_ok,
            "audio": {"buffer": self.audio_buf, "ms": AUDIO_BUFFERS[self.audio_buf],
                      "latency_ms": round(v.get(("[Master]", "latency"), 0.0), 1),
                      "usage": round(v.get(("[Master]", "audio_latency_usage"), 0.0), 3),
                      "overloads": int(v.get(("[Master]", "audio_latency_overload_count"), 0.0))},
            "toast": {"at": self.toast[0], "msg": self.toast[1]},
            "automix": {k: self.automix.get(k) for k in ("on", "mixes", "next", "msg")},
            "jog": {"mode": dict(self.jog["mode"]), "zoom": {k: JOG_ZOOMS[i] for k, i in self.jog["zoom"].items()},
                    "variant": self.jog["variant"], "grid": self.jog["grid"]},
            "beatfx": self.beatfx.state(),
            "mix": None if not m else {k: m.get(k) for k in ("state", "a", "b", "style", "style_name", "bars",
                                                            "a_t0", "b_t0", "a_section", "b_section", "progress",
                                                            "notes")},
            "library": self.lib.counts(),
        }

    # ------------------------------------------------------------------ commands
    def _press(self, g: str, k: str) -> None:
        self.link.set([(g, k, 1), (g, k, 0)])

    def load(self, n: int, track_id: str) -> Dict[str, Any]:
        t = self.lib.by_id.get(str(track_id))
        if not t:
            raise CommandError("unknown track")
        if self.lock[n] == "locked":
            raise CommandError(f"Deck {n} is load-locked")
        if self.v.get((G(n), "play"), 0) > 0 and self.lock[n] == "free":
            self.link.set([(G(n), "play", 0)])              # UNLOCKED: replace the playing track at once
            time.sleep(0.05)
        elif self.v.get((G(n), "play"), 0) > 0:
            # On air (audible at master) = never replaced. Playing but silent at master (fader down / crossfaded
            # out) = second LOAD within 4 s overrides: stop the deck, then load (Mixxx refuses loads into playing decks).
            if self.on_air(n):
                self._load_arm.pop(n, None)
                raise CommandError(f"Deck {n} is on air · set its LOAD LOCK to UNLOCKED to replace it")
            armed = self._load_arm.pop(n, 0.0)
            if time.monotonic() - armed > 4.0:
                self._load_arm[n] = time.monotonic()
                raise CommandError(f"Deck {n} is playing (not on air) · press LOAD again to replace")
            self.link.set([(G(n), "play", 0)])
            time.sleep(0.05)
        self._load_arm.pop(n, None)
        self.loading[n] = True
        self.version += 1
        try:
            r = self.loader.load(n, t["path"])
        except LoadError as e:
            raise CommandError(str(e))
        finally:
            self.loading[n] = False
        self.track_of[n] = t["id"]
        self.say(f"Loaded “{t.get('title', '')}” to Deck {n}")
        return r

    def _hotcue_near(self, n: int, sec: float, tol: float) -> Optional[int]:
        best, bd = None, tol
        for i in MEMORY:
            p = self.v.get((G(n), f"hotcue_{i}_position"), -1)
            if p >= 0 and abs(self._cue_sec(n, p) - sec) <= bd:
                best, bd = i, abs(self._cue_sec(n, p) - sec)
        return best

    def deck_cmd(self, n: int, cmd: str, arg: Any = None) -> None:
        g, v = G(n), self.v
        paused = v.get((g, "play"), 0) <= 0
        if cmd == "play":                                   # arg None = toggle, else 0/1 (FLX-10 has PLAY; tests use this)
            if v.get((g, "duration"), 0) <= 0:
                raise CommandError("No track on this deck")
            self.link.set([(g, "play", (1 if paused else 0) if arg is None else (1 if arg else 0))])
        elif cmd == "seek":                                 # arg = fraction 0..1
            if not paused:
                raise CommandError("Needle search works only while the deck is paused")
            self.link.set([(g, "playposition", max(0.0, min(1.0, float(arg))))])
        elif cmd == "range":
            cur = v.get((g, "rateRange"), 0.08)
            nxt = next((r for r in RANGES if r > cur + 1e-3), RANGES[0])
            self.link.set([(g, "rateRange", nxt)])
        elif cmd == "keylock":
            self.link.set([(g, "keylock", 0 if v.get((g, "keylock"), 0) > 0 else 1)])
        elif cmd == "jump":                                 # arg = +1 / -1
            cur = v.get((g, "beatjump_size"), 4)
            i = min(range(len(JUMPS)), key=lambda j: abs(JUMPS[j] - cur))
            i = max(0, min(len(JUMPS) - 1, i + (1 if int(arg) > 0 else -1)))
            self.link.set([(g, "beatjump_size", JUMPS[i])])
        elif cmd == "memory":
            if v.get((g, "duration"), 0) <= 0:
                raise CommandError("No track on this deck")
            free = next((i for i in MEMORY if v.get((g, f"hotcue_{i}_position"), -1) < 0), None)
            if free is None:
                raise CommandError(f"All {len(MEMORY)} memory cues used")
            self._press(g, f"hotcue_{free}_set")
        elif cmd == "memory_delete":                        # arg = seconds, or None = nearest to the position
            i = self._hotcue_near(n, self.pos[n] if arg is None else float(arg), 1e9 if arg is None else 0.05)
            if i is None:
                raise CommandError("No memory cue to delete")
            self._press(g, f"hotcue_{i}_clear")
        elif cmd == "memory_go":                            # arg = seconds
            if not paused:
                raise CommandError("Memory cues jump only while paused")
            i = self._hotcue_near(n, float(arg), 0.05)
            if i is None:
                raise CommandError("Memory cue not found")
            self._press(g, f"hotcue_{i}_goto")
        elif cmd == "cue_call":                             # FLX-10 MEMORY CUE CALL < / > (arg -1 / +1)
            cues = sorted((self._cue_sec(n, p), i) for i in MEMORY
                          if (p := v.get((g, f"hotcue_{i}_position"), -1)) >= 0)
            now = self.pos[n]
            pick = ([c for c in cues if c[0] < now - 0.25][-1:] if int(arg) < 0 else
                    [c for c in cues if c[0] > now + 0.25][:1])
            if not pick:
                raise CommandError("No memory cue " + ("before" if int(arg) < 0 else "after") + " this point")
            self._press(g, f"hotcue_{pick[0][1]}_goto")
        elif cmd == "mp_select":                            # FLX-10 MIX POINT SELECT < / > (arg -1 / +1)
            tid = self.track_of.get(n)
            if not tid or not (FEATURES / f"{tid}.pkl").exists():
                raise CommandError(f"Deck {n}: no TrackSense analysis for Mix Point Link")
            secs = [sc for sc in self._view(tid).sections if sc.get("end_sec", 0) > self.pos[n]]
            if not secs:
                raise CommandError(f"Deck {n}: no section left")
            cur = self.mp_sel.get(n)
            i = next((k for k, sc in enumerate(secs) if cur and sc.get("start_sec") == cur.get("start_sec")), None)
            i = (0 if int(arg) > 0 else len(secs) - 1) if i is None else max(0, min(len(secs) - 1, i + int(arg)))
            self.mp_sel[n] = dict(secs[i])
            sc = secs[i]
            self.say(f"Deck {n} MIX POINT: {str(sc.get('label') or sc.get('kind', '')).upper()} "
                     f"at {sc.get('start_sec', 0):.0f} s")
        elif cmd == "mp_clear":
            self.mp_sel.pop(n, None)
        elif cmd == "grid_earlier":
            self._press(g, "beats_translate_earlier")
        elif cmd == "grid_later":
            self._press(g, "beats_translate_later")
        elif cmd == "grid_set_downbeat":
            self._press(g, "beats_translate_curpos")
        elif cmd == "tap":
            self._press(g, "bpm_tap")
        elif cmd == "lock":                                 # LOAD LOCK -> LOCKED -> UNLOCKED -> LOAD LOCK
            self.lock[n] = LOAD_MODES[(LOAD_MODES.index(self.lock[n]) + 1) % len(LOAD_MODES)]
            self.say({"normal": f"Deck {n}: normal load protection", "locked": f"Deck {n}: LOAD LOCKED",
                      "free": f"Deck {n}: UNLOCKED · LOAD replaces even a playing track"}[self.lock[n]])
        else:
            raise CommandError(f"unknown deck command {cmd}")
        self.version += 1

    def mixer_cmd(self, cmd: str, arg: Any = None) -> None:
        v = self.v
        if cmd == "xf_curve":
            mode, curve = XF_CURVES[str(arg)]
            self.link.set([("[Mixer Profile]", "xFaderMode", mode), ("[Mixer Profile]", "xFaderCurve", curve)])
        elif cmd == "talkover":
            self.link.set([("[Microphone]", "talkover", 0 if v.get(("[Microphone]", "talkover"), 0) > 0 else 1)])
        elif cmd == "talk_level":
            self.link.set([("[Master]", "duckStrength", TALK_LEVELS[str(arg)])])
        elif cmd == "rec":
            self._press("[Recording]", "toggle_recording")
        elif cmd == "lock_all":
            on = not all(m == "locked" for m in self.lock.values())
            for n in DECKS:
                self.lock[n] = "locked" if on else "normal"
        elif cmd == "preview":                              # arg = track id; None or playing = stop
            if v.get((PREVIEW, "play"), 0) > 0 or arg is None:
                self.link.set([(PREVIEW, "play", 0)])
            else:
                t = self.lib.by_id.get(str(arg))
                if not t:
                    raise CommandError("unknown track")
                try:
                    self.loader.load(0, t["path"], to_preview=True)
                except LoadError as e:
                    raise CommandError(str(e))
                self.link.set([(PREVIEW, "playposition", 0.3), (PREVIEW, "play", 1)])
        else:
            raise CommandError(f"unknown mixer command {cmd}")
        self.version += 1

    def power(self, action: str, confirmed: bool = False) -> Dict[str, Any]:
        if action not in ("standby", "wake", "shutdown"):
            raise CommandError("bad power action")
        if action == "shutdown" and any(self.on_air(n) for n in DECKS):
            raise CommandError("A deck is playing on air · stop it before shutting down")
        req: Dict[str, Any] = {"action": action}
        if action == "shutdown":
            req["confirmed"] = bool(confirmed)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        try:
            s.connect(POWER_SOCK)
            s.sendall((json.dumps(req) + "\n").encode())
            return json.loads(s.makefile().readline() or "{}")
        except OSError as e:
            raise CommandError(f"power service: {e}")
        finally:
            s.close()

    # ------------------------------------------------------------------ Mix Point Link / MIX NOW
    def _analysis(self):
        if str(ANALYSIS) not in sys.path:
            sys.path.insert(0, str(ANALYSIS))
        from rpidj_analysis import automix, director, mpl, rules    # lazy: numpy is loaded only when mixing
        return automix, director, mpl, rules

    def _view(self, tid: str):
        automix, director, mpl, rules = self._analysis()
        with open(FEATURES / f"{tid}.pkl", "rb") as fh:
            f = pickle.load(fh)
        params = json.loads((ANALYSIS / "t0_params.json").read_text())
        r = rules.analyze(f, params)
        t = self.lib.by_id.get(tid) or {}
        return mpl.TrackView(tid, f["bpm"], f["beats"], f["downbeat_sec"], f["music_end"], r["sections"],
                             r["energy"], t.get("title", tid))

    def _find_effect(self, knobs: int = 4, buttons: int = 2, unit: int = 4, slot: int = 1) -> Optional[int]:
        """Same signature search as bridge/mixxx_bridge.Bridge.find_effect (Echo = 4 knobs + 2 buttons)."""
        s = f"[EffectRack1_EffectUnit{unit}_Effect{slot}]"
        for i in range(1, 41):
            self.link.set([(s, "loaded_effect", i)])
            time.sleep(0.1)
            r = self.link.get([(s, "loaded_effect"), (s, "num_parameters"), (s, "num_button_parameters")])
            if r[(s, "loaded_effect")] != i:
                return None
            if r[(s, "num_parameters")] == knobs and r[(s, "num_button_parameters")] == buttons:
                return i
        return None

    @staticmethod
    def _effect_index(effect_id: str) -> Optional[int]:
        """1-based position of an effect in Mixxx's visible list (= [..._EffectN],loaded_effect value). The Pro Club
        FX pack sits first in effects.xml, so the old knob/button signature search no longer finds Mixxx's Echo."""
        try:
            import xml.etree.ElementTree as ET
            vis = ET.parse(EFFECTS_XML).getroot().find("VisibleEffects")
            ids = [e.findtext("Id") for e in (vis if vis is not None else [])]
            return ids.index(effect_id) + 1 if effect_id in ids else None
        except (OSError, ET.ParseError):
            return None

    # ------------------------------------------------------------------ Automix 2.0 (continuous)
    def automix_cmd(self, action: str) -> Dict[str, Any]:
        """start: keep mixing deck 1 <-> deck 2 with Smart Match picks; each transition = Mix Point Link 'link'
        (TrackSense out-section of A, phrase-snapped, best in-section of B, auto Crossfader FX style).
        stop: no new transitions; an armed one is cancelled, a running one finishes."""
        if action == "start":
            if self._am_thread and self._am_thread.is_alive():
                return dict(self.automix)
            self._am_stop.clear()
            self.automix.update({"on": True, "msg": "starting", "next": ""})
            self._am_thread = threading.Thread(target=self._automix_run, name="automix", daemon=True)
            self._am_thread.start()
            self.say("AUTOMIX 2.0 on")
        elif action == "stop":
            self._am_stop.set()
            if self.mix and self.mix.get("state") == "armed":
                self.mix_cancel()
            self.automix.update({"on": False, "msg": "off", "next": ""})
            self.say("AUTOMIX off · the playing track keeps going")
        else:
            raise CommandError("automix action is start or stop")
        self.version += 1
        return dict(self.automix)

    def _am_note(self, msg: str) -> None:
        self.automix["msg"] = msg
        self.automix["log"] = (self.automix.get("log") or [])[-49:] + [f"{time.strftime('%H:%M:%S')} {msg}"]
        self.version += 1

    def _am_candidates(self, tid: str, played: List[str]) -> List[str]:
        automix = self._analysis()[0]
        pool = [t for t in self.lib.tracks if t["id"] not in played and t.get("bpm")
                and float(t.get("duration_sec") or 0) >= 120 and (FEATURES / f"{t['id']}.pkl").exists()]
        ranked = automix.smart_match(self.lib.by_id.get(tid) or {}, pool, limit=12)
        return [r["id"] for r in ranked]

    def _automix_run(self) -> None:
        played: List[str] = []
        stop = self._am_stop
        try:
            while not stop.is_set():
                if self.mix and self.mix.get("state") in ("armed", "mixing"):
                    stop.wait(0.5)
                    continue
                playing = [n for n in (1, 2) if self.v.get((G(n), "play"), 0) > 0]
                if not playing:
                    # nothing on: start deck 1 (its track if it has TrackSense features, else a pick) centred
                    tid = self.track_of.get(1)
                    dur1 = self.v.get((G(1), "duration"), 0.0)
                    if not tid or not (FEATURES / f"{tid}.pkl").exists() or self.pos[1] > dur1 - 45.0:
                        pool = [t["id"] for t in self.lib.tracks if (FEATURES / f"{t['id']}.pkl").exists()
                                and float(t.get("duration_sec") or 0) >= 120]
                        if not pool:
                            self._am_note("no tracks with TrackSense analysis")
                            break
                        self.load(1, pool[int(time.time()) % len(pool)])
                    self.link.set([("[Master]", "crossfader", 0.0), (G(1), "volume", 1.0), (G(1), "play", 1)])
                    self._am_note("started deck 1")
                    stop.wait(2.0)
                    continue
                a = playing[0]
                b = 2 if a == 1 else 1
                ta = self.track_of.get(a)
                if not ta:
                    self._am_note(f"deck {a} track is not from the library · automix waits")
                    stop.wait(3.0)
                    continue
                if ta not in played:
                    played.append(ta)
                if self.v.get((G(b), "play"), 0) > 0:           # B still running (manual play): wait
                    stop.wait(1.0)
                    continue
                ok, last = False, ""
                for cid in self._am_candidates(ta, played[-40:]):
                    if stop.is_set():
                        break
                    t = self.lib.by_id.get(cid) or {}
                    try:
                        if self.track_of.get(b) != cid:
                            self.load(b, cid)
                        p = self.mix_start(a, b, mode="link", style="auto")
                    except CommandError as e:
                        last = str(e)
                        continue
                    ok = True
                    self.automix["next"] = f"{t.get('title', '')} · {t.get('artist', '')}"
                    self._am_note(f"D{a}->D{b} {p.get('style_name')} {p.get('bars')} bars · "
                                  f"{p.get('a_section')} -> {p.get('b_section')} at {p.get('a_t0', 0):.0f}s")
                    played.append(cid)
                    break
                if not ok:
                    self._am_note(f"no LINK plan from deck {a} ({last}) · trying MIX NOW")
                    try:
                        self.mix_start(a, b, mode="now", style="auto")
                    except CommandError as e:
                        self._am_note(f"MIX NOW failed: {e}")
                        stop.wait(5.0)
                        continue
                while not stop.is_set() and self.mix and self.mix.get("state") in ("armed", "mixing"):
                    stop.wait(0.5)
                st = (self.mix or {}).get("state")
                if st == "done":
                    self.automix["mixes"] = int(self.automix.get("mixes") or 0) + 1
                    self._am_note(f"mix {self.automix['mixes']} done · deck {b} on")
                elif not stop.is_set():
                    self._am_note(f"mix ended: {st}")
                    stop.wait(2.0)
        except Exception as e:                                  # never die silently
            self._am_note(f"automix error: {type(e).__name__}: {e}")
        finally:
            self.automix["on"] = False
            self.version += 1

    def mix_start(self, a: int, b: int, mode: str = "now", style: str = "auto") -> Dict[str, Any]:
        """mode 'now' = start at A's next phrase line >= 4 s away; 'link' = A's auto out-section (Automix 2.0)."""
        if self.mix and self.mix.get("state") in ("armed", "mixing"):
            raise CommandError("A mix is already running · CANCEL first")
        ta, tb = self.track_of.get(a), self.track_of.get(b)
        if not ta or not tb:
            raise CommandError("Both decks need a track from the library")
        if self.v.get((G(a), "play"), 0) <= 0:
            raise CommandError(f"Play Deck {a} first · the mix goes out of the playing deck")
        if self.v.get((G(b), "play"), 0) > 0:
            raise CommandError(f"Deck {b} is already playing")
        if not (FEATURES / f"{ta}.pkl").exists() or not (FEATURES / f"{tb}.pkl").exists():
            raise CommandError("No analysis for one of the tracks")
        automix, director, mpl, rules = self._analysis()
        A, B = self._view(ta), self._view(tb)
        now = self.pos[a]
        if mode == "now":
            nb = A.beat_of(now + 4.0)
            start_beat = 16 * int(-(-nb // 16))                     # next phrase line (ceil to 16 beats)
            t0 = A.time_of(start_beat)
            cur = next((s for s in A.sections if s["start_sec"] <= t0 < s["end_sec"]), None)
            a_sec = dict(cur or {"kind": "groove", "label": "Now", "end_sec": A.music_end})
            a_sec["start_sec"] = t0
            p = automix.plan_next(A, B, from_sec=now, style=style, a_sec=a_sec, b_sec=self.mp_sel.get(b))
        else:                                               # sections picked with the FLX-10 SELECT buttons win
            a_pick = self.mp_sel.get(a)
            if a_pick and a_pick.get("start_sec", 0) < now + 8.0:
                a_pick = None                               # already passed: back to the auto out-section
            p = automix.plan_next(A, B, from_sec=now + 8.0, style=style, a_sec=a_pick, b_sec=self.mp_sel.get(b))
        if p is None:
            raise CommandError("No mix plan fits from here")
        self._mix_stop.clear()
        self.mix = {"state": "armed", "a": a, "b": b, "style": p["style"], "style_name": p.get("style_name"),
                    "bars": p["blend_beats"] // 4, "a_t0": p["a_t0"], "b_t0": p["b_t0"],
                    "a_section": p.get("a_section"), "b_section": p.get("b_section"), "progress": 0.0,
                    "notes": p.get("notes")}
        threading.Thread(target=self._mix_run, args=(p, A, B, a, b), name="mix", daemon=True).start()
        self.say(f"MIX {self.mix['style_name'] or p['style']} armed · starts at {p['a_t0']:.0f} s")
        return dict(self.mix)

    def mix_cancel(self) -> None:
        self._mix_stop.set()
        self.say("Mix cancelled · both decks left as they are, finish by hand")

    def _mix_run(self, p, A, B, a: int, b: int) -> None:
        automix, director, mpl, rules = self._analysis()
        ga, gb = G(a), G(b)
        try:
            a_dur, b_dur = self.v.get((ga, "duration"), 0), self.v.get((gb, "duration"), 0)
            echo_ix = (self._effect_index(MIXXX_ECHO) or self._find_effect(4, 3)) if p["style"] == "echo" else None
            d = director.Director(p, ga, gb, b_native_bpm=B.bpm, echo_index=echo_ix)
            self.link.set([(ga, "quantize", 1), (gb, "quantize", 1)])
            self.link.set(d.prepare(b_dur))
            if self.v.get((ga, "sync_enabled"), 0) <= 0:
                self.link.set([(ga, "sync_enabled", 1)])
            total = max(1, p["blend_beats"])
            while not self._mix_stop.is_set():
                t0 = time.monotonic()
                r = self.link.get([(ga, "playposition"), (gb, "playposition"), (gb, "play")], timeout=0.2)
                if any(x is None for x in r.values()):
                    time.sleep(0.05)
                    continue
                ta = r[(ga, "playposition")] * a_dur
                tb = r[(gb, "playposition")] * b_dur
                a_beat = (ta - p["a_t0"]) / A.beat
                b_beat = (tb - p["b_t0"]) / B.beat * p["tempo_mult"] if r[(gb, "play")] else None
                cmds = d.tick(a_beat, b_beat)
                if cmds:
                    self.link.set(cmds)
                if a_beat >= 0 and self.mix:
                    self.mix["state"] = "mixing"
                    self.mix["progress"] = round(min(1.0, max(a_beat, b_beat or 0) / total), 3)
                    self.version += 1
                if d.done():
                    if self.mix:
                        self.mix["state"] = "done"
                    self.say(f"Mix done · Deck {b} is on")
                    return
                time.sleep(max(0.0, 0.05 - (time.monotonic() - t0)))
            if self.mix:
                self.mix["state"] = "cancelled"
        except Exception as e:                       # never leave the UI thinking a mix still runs
            if self.mix:
                self.mix["state"] = "error"
            self.say(f"Mix error: {e}")
