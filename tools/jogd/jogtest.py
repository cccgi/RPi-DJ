#!/usr/bin/env python3
"""Jog-waveform soak test (run ON the Pi, as root or dj, under nohup):  python3 jogtest.py [minutes]

Phase A: LOAD-override check on deck 2 (playing + fader down = not on air -> 1st LOAD refused, 2nd LOAD replaces).
Phase B: decks 1+2 play continuously for N minutes; a deck that reaches the end gets a fresh track (exercises the
jogd re-upload) and plays again. Every 5 s: overloads, positions; every 60 s: RSS/CPU/temp + jogd stats line.
Writes /var/tmp/jogtest.log (line-buffered) and /var/tmp/jogtest.json (summary) so a crash loses nothing.
"""
import json
import random
import socket
import subprocess
import sys
import time

LOG = open("/var/tmp/jogtest.log", "a", buffering=1)
MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
# "automix": the core's Automix 2.0 does all loading/mixing (Smart Match + TrackSense sections + Phrase Sync +
# auto Crossfader FX style); this script only starts it, watches and measures. "reload": old self-driven soak.
MODE = sys.argv[2] if len(sys.argv) > 2 else "automix"


def log(*a):
    LOG.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


class Core:
    def __init__(self):
        self.n, self.s, self.buf = 0, None, b""

    def rpc(self, **m):
        for attempt in range(3):
            try:
                if self.s is None:
                    self.s = socket.socket(socket.AF_UNIX)
                    self.s.settimeout(15)
                    self.s.connect("/run/rpi-dj/ui.sock")
                    self.buf = b""
                self.n += 1
                m["id"] = f"t{self.n}"
                self.s.sendall((json.dumps(m) + "\n").encode())
                while True:
                    while b"\n" not in self.buf:
                        c = self.s.recv(1 << 20)
                        if not c:
                            raise OSError("closed")
                        self.buf += c
                    line, self.buf = self.buf.split(b"\n", 1)
                    r = json.loads(line)
                    if r.get("id") == m["id"]:
                        return r
            except (OSError, ValueError) as e:
                log("rpc error", m.get("op"), e)
                self.s = None
                time.sleep(2)
        return {"ok": False, "error": "rpc failed"}


def snap(c):
    r = c.rpc(op="snapshot")
    return r.get("result") or {}


def proc_stats(name):
    try:
        pid = subprocess.check_output(["pgrep", "-o", "-f", name], text=True).strip()
        with open(f"/proc/{pid}/status") as f:
            rss = next(int(l.split()[1]) for l in f if l.startswith("VmRSS")) // 1024
        with open(f"/proc/{pid}/stat") as f:
            st = f.read().rsplit(")", 1)[1].split()
        return int(pid), rss, int(st[11]) + int(st[12])
    except Exception:
        return None, 0, 0


def main():
    c = Core()
    res = {"start": time.strftime("%F %T"), "minutes": MINUTES, "override": {}, "loads": 0, "load_fail": 0,
           "overloads_start": None, "overloads_end": None, "max_usage": 0.0, "flx_absent_samples": 0,
           "jogd_errors": 0, "mixxx_restarts": 0}
    tracks = [t for t in (c.rpc(op="search", q="").get("result") or []) if 150 <= float(t.get("duration") or 0) <= 420]
    random.seed(7)
    random.shuffle(tracks)
    log(f"=== jogtest start, {len(tracks)} candidate tracks, {MINUTES} min")
    nxt = iter(tracks * 5)

    def load(deck):
        for _ in range(4):
            t = next(nxt)
            r = c.rpc(op="load", deck=deck, track=str(t["id"]))
            res["loads"] += 1
            if r.get("ok"):
                log(f"load deck {deck}: {t.get('title')!r} ({t.get('duration'):.0f}s)")
                return True
            res["load_fail"] += 1
            log(f"load deck {deck} FAILED: {r.get('error')}")
        return False

    if MODE == "automix":
        return automix_soak(c, res)
    s = snap(c)
    vol0 = c.rpc(op="co_get", keys=[["[Channel2]", "volume"]]).get("result", [1.0])[0] or 1.0

    # ---- Phase A: load override on deck 2
    if not s["decks"]["2"]["loaded"]:
        load(2)
    c.rpc(op="co_set", sets=[["[Channel2]", "volume", 0.0]])
    c.rpc(op="deck", n=2, cmd="play", arg=1)
    time.sleep(1.5)
    d2 = snap(c)["decks"]["2"]
    t_new = next(nxt)
    r1 = c.rpc(op="load", deck=2, track=str(t_new["id"]))
    r2 = c.rpc(op="load", deck=2, track=str(t_new["id"]))
    time.sleep(1.0)
    d2b = snap(c)["decks"]["2"]
    res["override"] = {"playing_off_air": d2["play"] and not d2["on_air"], "first": r1.get("error") or "ok",
                       "second": r2.get("error") or "ok", "replaced": d2b["track_id"] == str(t_new["id"]),
                       "stopped_after": not d2b["play"]}
    c.rpc(op="co_set", sets=[["[Channel2]", "volume", vol0]])
    log("override test:", json.dumps(res["override"]))

    # ---- Phase B: soak
    for n in (1, 2):
        if not snap(c)["decks"][str(n)]["loaded"]:
            load(n)
        c.rpc(op="deck", n=n, cmd="seek", arg=0.0)
        c.rpc(op="deck", n=n, cmd="play", arg=1)
    s = snap(c)
    res["overloads_start"] = s.get("audio", {}).get("overloads")
    t_end = time.monotonic() + MINUTES * 60
    last_min, mixxx_pid0 = 0.0, proc_stats("mixxx-rpi-dj")[0]
    jcpu0, mcpu0, tclk0 = proc_stats("rpidj_jogd.py")[2], proc_stats("mixxx-rpi-dj")[2], time.monotonic()
    while time.monotonic() < t_end:
        time.sleep(5)
        s = snap(c)
        if not s:
            continue
        a = s.get("audio", {})
        res["overloads_end"] = a.get("overloads")
        res["max_usage"] = max(res["max_usage"], a.get("usage") or 0.0)
        if not s.get("flx"):
            res["flx_absent_samples"] += 1
        for n in (1, 2):
            d = s["decks"][str(n)]
            if not d["play"] and (not d["loaded"] or d["pos"] >= d["duration"] - 2.0):
                if load(n):
                    time.sleep(1.0)
                    c.rpc(op="deck", n=n, cmd="play", arg=1)
            elif not d["play"]:
                c.rpc(op="deck", n=n, cmd="play", arg=1)   # stopped mid-track (Mixxx restart?) -> resume
        if time.monotonic() - last_min >= 60:
            last_min = time.monotonic()
            mp, mrss, mcpu = proc_stats("mixxx-rpi-dj")
            jp, jrss, jcpu = proc_stats("rpidj_jogd.py")
            if mp and mixxx_pid0 and mp != mixxx_pid0:
                res["mixxx_restarts"] += 1
                mixxx_pid0 = mp
            dt = time.monotonic() - tclk0
            hz = 100.0  # USER_HZ
            with open("/proc/meminfo") as f:
                avail = next(int(l.split()[1]) for l in f if l.startswith("MemAvailable")) // 1024
            with open("/sys/class/thermal/thermal_zone0/temp") as f:
                temp = int(f.read()) / 1000
            jstat = subprocess.run(["journalctl", "-u", "rpi-dj-jogd", "-n", "30", "--no-pager", "-o", "cat"],
                                   capture_output=True, text=True).stdout.strip().splitlines()
            jline = next((l for l in reversed(jstat) if "stats:" in l), "")
            if "errors=" in jline:
                res["jogd_errors"] += int(jline.split("errors=")[1].split()[0])
            log(f"MIN overloads={a.get('overloads')} usage={a.get('usage')} flx={s.get('flx')} "
                f"pos1={s['decks']['1']['pos']:.0f}/{s['decks']['1']['duration']:.0f} play1={s['decks']['1']['play']} "
                f"pos2={s['decks']['2']['pos']:.0f}/{s['decks']['2']['duration']:.0f} play2={s['decks']['2']['play']} "
                f"mixxx_rss={mrss}MB mixxx_cpu={(mcpu - mcpu0) / hz / dt * 100:.0f}% jogd_rss={jrss}MB "
                f"jogd_cpu={(jcpu - jcpu0) / hz / dt * 100:.1f}% avail={avail}MB temp={temp:.0f}C | {jline}")
            mcpu0, jcpu0, tclk0 = mcpu, jcpu, time.monotonic()
        with open("/var/tmp/jogtest.json", "w") as f:
            json.dump(res, f)
    for n in (1, 2):
        c.rpc(op="deck", n=n, cmd="play", arg=0)
    res["end"] = time.strftime("%F %T")
    res["overload_delta"] = (res["overloads_end"] or 0) - (res["overloads_start"] or 0)
    with open("/var/tmp/jogtest.json", "w") as f:
        json.dump(res, f)
    log("=== jogtest done:", json.dumps(res))


def minute_line(s, res, mixxx_pid0, prev):
    """One MIN log line; prev = (mixxx_cpu_ticks, jogd_cpu_ticks, monotonic). Returns the new prev + mixxx pid."""
    a = s.get("audio", {})
    mp, mrss, mcpu = proc_stats("mixxx-rpi-dj")
    jp, jrss, jcpu = proc_stats("rpidj_jogd.py")
    if mp and mixxx_pid0 and mp != mixxx_pid0:
        res["mixxx_restarts"] += 1
    dt = max(1e-3, time.monotonic() - prev[2])
    with open("/proc/meminfo") as f:
        avail = next(int(l.split()[1]) for l in f if l.startswith("MemAvailable")) // 1024
    with open("/sys/class/thermal/thermal_zone0/temp") as f:
        temp = int(f.read()) / 1000
    jstat = subprocess.run(["journalctl", "-u", "rpi-dj-jogd", "-n", "30", "--no-pager", "-o", "cat"],
                           capture_output=True, text=True).stdout.strip().splitlines()
    jline = next((l for l in reversed(jstat) if "stats:" in l), "")
    if "errors=" in jline:
        res["jogd_errors"] += int(jline.split("errors=")[1].split()[0])
    d1, d2 = s["decks"]["1"], s["decks"]["2"]
    log(f"MIN overloads={a.get('overloads')} usage={a.get('usage')} flx={s.get('flx')} "
        f"d1={d1['pos']:.0f}/{d1['duration']:.0f}{'>' if d1['play'] else '|'} "
        f"d2={d2['pos']:.0f}/{d2['duration']:.0f}{'>' if d2['play'] else '|'} "
        f"mixxx_rss={mrss}MB mixxx_cpu={(mcpu - prev[0]) / 100.0 / dt * 100:.0f}% jogd_rss={jrss}MB "
        f"jogd_cpu={(jcpu - prev[1]) / 100.0 / dt * 100:.1f}% avail={avail}MB temp={temp:.0f}C | {jline}")
    return (mcpu, jcpu, time.monotonic()), (mp or mixxx_pid0)


def automix_soak(c, res):
    res.update({"mode": "automix", "mixes": 0, "styles": {}, "events": []})
    r = c.rpc(op="automix", action="start")
    log("automix start:", r.get("ok"), r.get("error") or "")
    time.sleep(3)
    s = snap(c)
    res["overloads_start"] = s.get("audio", {}).get("overloads")
    t_end = time.monotonic() + MINUTES * 60
    last_min, last_msg, last_mix = 0.0, "", None
    mixxx_pid0 = proc_stats("mixxx-rpi-dj")[0]
    prev = (proc_stats("mixxx-rpi-dj")[2], proc_stats("rpidj_jogd.py")[2], time.monotonic())
    while time.monotonic() < t_end:
        time.sleep(2)
        s = snap(c)
        if not s:
            continue
        a, am, mx = s.get("audio", {}), s.get("automix") or {}, s.get("mix") or {}
        res["overloads_end"] = a.get("overloads")
        res["max_usage"] = max(res["max_usage"], a.get("usage") or 0.0)
        if not s.get("flx"):
            res["flx_absent_samples"] += 1
        if am.get("msg") != last_msg:
            last_msg = am.get("msg")
            log(f"AUTOMIX [{am.get('mixes')}] {last_msg} | next: {am.get('next')} | overloads={a.get('overloads')}")
            res["events"].append(f"{time.strftime('%H:%M:%S')} {last_msg}")
        key = (mx.get("a"), mx.get("b"), mx.get("a_t0"), mx.get("state"))
        if mx and key != last_mix:
            last_mix = key
            log(f"MIX {mx.get('state')} D{mx.get('a')}->D{mx.get('b')} {mx.get('style_name')} {mx.get('bars')} bars "
                f"{mx.get('a_section')} -> {mx.get('b_section')} notes={mx.get('notes')}")
            if mx.get("state") == "done":
                res["mixes"] += 1
                n = mx.get("style_name") or "?"
                res["styles"][n] = res["styles"].get(n, 0) + 1
        if not am.get("on"):
            log("automix is OFF (stopped or error) · restarting it")
            c.rpc(op="automix", action="start")
            time.sleep(3)
        if time.monotonic() - last_min >= 60:
            last_min = time.monotonic()
            prev, mixxx_pid0 = minute_line(s, res, mixxx_pid0, prev)
        with open("/var/tmp/jogtest.json", "w") as f:
            json.dump(res, f)
    c.rpc(op="automix", action="stop")
    res["end"] = time.strftime("%F %T")
    res["overload_delta"] = (res["overloads_end"] or 0) - (res["overloads_start"] or 0)
    res["automix_log"] = c.rpc(op="automix_log").get("result")
    with open("/var/tmp/jogtest.json", "w") as f:
        json.dump(res, f)
    log("=== jogtest done:", json.dumps({k: v for k, v in res.items() if k not in ("events", "automix_log")}))


if __name__ == "__main__":
    main()
