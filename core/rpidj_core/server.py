"""rpi-dj-core socket API: newline-delimited JSON on /run/rpi-dj/ui.sock (mode 0660, group dj).

client -> core  {"id": 7, "op": "load", "deck": 1, "track": "ab12..."}
core -> client  {"id": 7, "ok": true, "result": {...}}   or   {"id": 7, "ok": false, "error": "..."}
core -> client  {"ev": "state", "state": {...}}          pushed at most 10x/s while something changes, else 1x/s

ops: snapshot | search q source sort f_bpm f_key | track track | waveform track n | load deck track |
     deck n cmd arg | mixer cmd arg | mix a b mode style | mix_cancel | tag track |
     ("id" is always the request id; a track id travels as "track")
     browse_set (source q sort f_bpm f_key) | browse_move delta | browse_page start count |
     browse_load deck | power action confirmed |
     jog deck ticks step mode variant grid | beatfx ev | automix action | co_get keys | co_set sets
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Dict, Set

from .browser import SOURCES, VIEW_NAMES, Browser
from .engine import DECKS, CommandError, Engine
from .flxinput import FlxInput

SOCK = "/run/rpi-dj/ui.sock"


class Server:
    def __init__(self, engine: Engine, path: str = SOCK):
        self.e = engine
        self.b = Browser(engine.lib)
        self.path = path
        self.clients: Set[asyncio.StreamWriter] = set()
        self.layer = {"L": 1, "R": 2}            # FLX-10 deck layer per side (Browse-knob load target)
        self.loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------------ helpers
    def state(self) -> Dict[str, Any]:
        s = self.e.snapshot()
        s["browser"] = self.b.state()
        s["flx_layer"] = dict(self.layer)
        return s

    def _reference(self) -> None:
        decks = [self.e.deck(n) for n in DECKS]
        ref = next((d for d in decks if d["on_air"] and d["track_id"]), None) or \
            next((d for d in decks if d["play"] and d["track_id"]), None)
        self.b.set_reference(ref["bpm"] if ref else None, ref["key"] if ref else None)

    async def _blocking(self, fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    async def handle_op(self, m: Dict[str, Any]) -> Any:
        op = m.get("op")
        e, b = self.e, self.b
        if op == "snapshot":
            return self.state()
        if op == "search":
            return e.lib.search(q=m.get("q", ""), source=m.get("source", "all"), sort=m.get("sort", "title"))
        if op == "track":
            return e.lib.track(m["track"])
        if op == "waveform":
            return await self._blocking(e.lib.waveform, m["track"], int(m.get("n", 200)))
        if op == "load":
            return await self._blocking(e.load, int(m["deck"]), str(m["track"]))
        if op == "deck":
            return e.deck_cmd(int(m["n"]), m["cmd"], m.get("arg"))
        if op == "mixer":
            return await self._blocking(e.mixer_cmd, m["cmd"], m.get("arg"))
        if op == "mix":
            return await self._blocking(e.mix_start, int(m["a"]), int(m["b"]), m.get("mode", "now"),
                                        m.get("style", "auto"))
        if op == "automix":                   # {"action": "start" | "stop"} continuous Automix 2.0
            return e.automix_cmd(str(m.get("action", "")))
        if op == "jog":     # {"deck": n (0 = all), "ticks": +-n (zoom), "step": +-1 or "mode": "wave"|"art" (display)}
            n = int(m.get("deck") or 0)
            if n and m.get("ticks"):
                self.e.jog_zoom(n, int(m["ticks"]))
            if "mode" in m or "step" in m:
                self.e.jog_view(n, int(m.get("step", 1)), str(m.get("mode") or ""))
            if m.get("variant") in ("A", "B", "C", "D", "E"):          # jog screen A/B tests (SYSTEM tab)
                self.e.jog["variant"] = m["variant"]
                self.e.say(f"Jog marker test {m['variant']}")
            if m.get("grid") in ("beats", "dense", "none"):
                self.e.jog["grid"] = m["grid"]
                self.e.say(f"Jog beat grid: {m['grid'].upper()}")
            self.e.version += 1
            return {k: (dict(v) if isinstance(v, dict) else v) for k, v in self.e.jog.items()}
        if op == "beatfx":                    # {"ev": ["fx_on"] | ["fx_select", 3] | ...} same events as the FLX-10
            e.beatfx.event(tuple(m["ev"]))
            return e.beatfx.state()
        if op == "automix_log":
            return list(e.automix.get("log") or [])
        if op == "mix_cancel":
            return e.mix_cancel()
        if op == "tag":
            r = e.lib.toggle_tag(str(m["track"]))
            b.refresh()
            return r
        if op == "browse_set":
            b.set(**{k: m[k] for k in ("source", "q", "sort", "f_bpm", "f_key", "view") if k in m})
            return b.state()
        if op == "browse_move":
            b.move(int(m.get("delta", 1)))
            return b.state()
        if op == "browse_page":
            return {"rev": b.rev, "start": int(m.get("start", 0)),
                    "items": b.page(int(m.get("start", 0)), int(m.get("count", 50)))}
        if op == "browse_load":
            cur = b.current()
            if not cur:
                raise CommandError("Nothing selected")
            return await self._blocking(e.load, int(m["deck"]), cur["id"])
        if op == "co_get":                    # diagnostics: read raw Mixxx controls [[group, key], ...]
            keys = [(str(g), str(k)) for g, k in m["keys"]][:400]
            r = await self._blocking(lambda: e.link.get(keys, timeout=float(m.get("timeout", 0.5))))
            return [r[k] for k in keys]
        if op == "audio_buffer":              # SYSTEM tab: index 2..5 (2.9 / 5.8 / 11.6 / 23.2 ms)
            return await self._blocking(e.set_audio_buffer, int(m["index"]))
        if op == "engine_restart":            # restart Mixxx keeping loaded decks (refused while playing)
            return await self._blocking(e.restart_engine)
        if op == "co_set":                    # diagnostics: set raw Mixxx controls [[group, key, value], ...]
            e.link.set([(str(g), str(k), float(v)) for g, k, v in m["sets"]][:50])
            return True
        if op == "power":
            return await self._blocking(e.power, m["action"], bool(m.get("confirmed", False)))
        raise CommandError(f"unknown op {op}")

    # ------------------------------------------------------------------ FLX-10 browse controls (phase 5)
    def flx_event(self, ev: tuple) -> None:
        """Called from the flx-input thread; hop onto the event loop."""
        if self.loop:
            self.loop.call_soon_threadsafe(self._flx, ev)

    def _flx(self, ev: tuple) -> None:
        kind, b, e = ev[0], self.b, self.e
        if kind == "browse":
            b.move(int(ev[1]))
        elif kind == "load":
            deck = self.layer[ev[1]]
            asyncio.create_task(self._answer(None, {"op": "browse_load", "deck": deck}))
        elif kind == "back":                       # BACK = out of search/filters, back to the whole library
            b.set(q="", f_bpm=False, f_key=False, source="all")
            e.say("Browser: all tracks")
        elif kind == "view":                       # VIEW = next HDMI browser display mode (stock FLX-10 meaning)
            e.say("Browser view: " + VIEW_NAMES[b.next_view()])
        elif kind == "jogmode":                    # SHIFT + PAGE </> = that deck's jog screen display mode
            e.jog_view(int(ev[1]), int(ev[2]))
        elif kind == "zoom":                       # SHIFT + jog turn = zoom that deck's jog waveform
            e.jog_zoom(int(ev[1]), int(ev[2]))
        elif kind.startswith("fx_"):               # BEAT FX section (beatfx.py queues it off the event loop)
            e.beatfx.event(ev)
        elif kind == "load_deck":                  # LOAD while that side is on deck 3 / 4
            asyncio.create_task(self._answer(None, {"op": "browse_load", "deck": int(ev[1])}))
        elif kind == "area":                       # SHIFT + BACK = next browser source (rekordbox: Area)
            cur = b.state().get("source", "all")
            nxt = SOURCES[(list(SOURCES).index(cur) + 1) % len(SOURCES)] if cur in SOURCES else "all"
            b.set(source=nxt)
            e.say(f"Browser: {str(nxt).upper()}")
        elif kind == "tag":                        # VIEW long press = tag the selected track
            cur = b.current()
            if cur:
                e.lib.toggle_tag(cur["id"])
                b.refresh()
                e.say(f"Tag list: {cur.get('title', '')}")
        elif kind == "related":                    # SHIFT + VIEW = related tracks (BPM + key match to the master)
            st = b.state()
            on = not (st.get("f_bpm") and st.get("f_key"))
            b.set(f_bpm=on, f_key=on)
            e.say("Browser: related tracks (BPM + key)" if on else "Browser: all tracks")
        elif kind == "cfx":                        # SOUND COLOR FX 1..6
            e.colorfx.press(int(ev[1]))
        elif kind == "deckbtn":
            self._deck_btn(int(ev[1]), str(ev[2]), ev[3])
        elif kind == "deck_on":                    # FLX-10 DECK SELECT: absolute active deck per side
            n = int(ev[1])
            side = "L" if n in (1, 3) else "R"
            if self.layer[side] != n:
                self.layer[side] = n
                e.say(f"FLX-10 {'left' if side == 'L' else 'right'} side: DECK {n}")
            e.version += 1

    def _deck_btn(self, n: int, cmd: str, arg) -> None:
        """Deck buttons core owns: memory cues and Mix Point Link (plans/MIX-POINT-LINK.md)."""
        e = self.e
        try:
            if cmd in ("cue_call", "memory", "memory_delete", "mp_select"):
                e.deck_cmd(n, cmd, arg)
            elif cmd == "mp_exit":                 # EXIT: cancel an armed/running LINK, forget the picks
                if e.mix and e.mix.get("state") in ("armed", "mixing"):
                    e.mix_cancel()
                e.mp_sel.clear()
                e.say("MIX POINT LINK: exit")
            elif cmd == "mp_deck":                 # DECK: this deck is the next LINK target (incoming deck)
                self.mp_target = n
                e.say(f"MIX POINT LINK: into deck {n}")
            elif cmd in ("mp_link", "mp_silent"):  # LINK = at the picked / auto section; SILENT = next phrase now
                if e.mix and e.mix.get("state") in ("armed", "mixing"):
                    e.mix_cancel()
                    return
                a, b = self._link_pair(n)
                asyncio.create_task(self._answer(None, {"op": "mix", "a": a, "b": b,
                                                        "mode": "now" if cmd == "mp_silent" else "link"}))
            e.version += 1
        except CommandError as x:
            e.say(str(x))

    def _link_pair(self, n: int):
        """(out deck, in deck) for a LINK pressed on deck n: the playing deck mixes into the other side."""
        playing = [d for d in (1, 2, 3, 4) if self.e.v.get((f"[Channel{d}]", "play"), 0) > 0]
        other = self.layer["R" if n in (1, 3) else "L"]
        tgt = getattr(self, "mp_target", None)
        if n in playing:
            return n, (tgt if tgt and tgt != n else other)
        src = next((d for d in playing if d != n), other)
        return src, n

    # ------------------------------------------------------------------ connections
    async def client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.clients.add(writer)
        try:
            await self._send(writer, {"ev": "state", "state": self.state()})
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                asyncio.create_task(self._answer(writer, m))
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()

    async def _answer(self, writer: asyncio.StreamWriter, m: Dict[str, Any]) -> None:
        try:
            res = await self.handle_op(m)
            out = {"id": m.get("id"), "ok": True, "result": res}
        except CommandError as ex:
            self.e.say(str(ex))
            out = {"id": m.get("id"), "ok": False, "error": str(ex)}
        except Exception as ex:                  # a bad request must not take core down
            out = {"id": m.get("id"), "ok": False, "error": f"{type(ex).__name__}: {ex}"}
        if writer is not None:                   # None = internal request (FLX-10 knob press)
            await self._send(writer, out)

    @staticmethod
    async def _send(writer: asyncio.StreamWriter, obj: Dict[str, Any]) -> None:
        try:
            writer.write((json.dumps(obj, separators=(",", ":")) + "\n").encode())
            await writer.drain()
        except (ConnectionError, RuntimeError):
            pass

    async def pusher(self) -> None:
        last_v, last_t = -1, 0.0
        while True:
            await asyncio.sleep(0.1)
            self._reference()
            v = self.e.version + self.b.rev * 1000003 + self.b.cursor * 7919
            now = time.monotonic()
            if self.clients and (v != last_v or now - last_t > 1.0):
                last_v, last_t = v, now
                msg = {"ev": "state", "state": self.state()}
                for w in list(self.clients):
                    await self._send(w, msg)

    async def run(self) -> None:
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        srv = await asyncio.start_unix_server(self.client, path=self.path)
        os.chmod(self.path, 0o660)
        self.loop = asyncio.get_running_loop()
        FlxInput(self.flx_event).start()
        asyncio.create_task(self.pusher())
        async with srv:
            await srv.serve_forever()
