#!/usr/bin/env python3
"""FLX-10 mapping monitor: logs every raw MIDI message from the FLX-10 next to the Mixxx controls that change.

Run on the Pi as the service user (the core socket is dj-only):
    sudo -u dj python3 flxmon.py 600 /tmp/flxmon.log
Then move every control once. The log pairs "MIDI ..." lines (what the hardware sent) with "CO ..." lines (what
Mixxx did with it). A summary JSON of unique MIDI messages is written next to the log for the coverage check.
"""
import json
import re
import socket
import subprocess
import sys
import threading
import time

SOCK = "/run/rpi-dj/ui.sock"
DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 600
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/flxmon.log"

DECK = ["play", "cue_default", "sync_enabled", "pfl", "volume", "pregain", "rate", "rateRange", "keylock",
        "loop_enabled", "beatloop_size", "beatjump_size", "quantize", "slip_enabled", "reverse", "pitch_adjust",
        "playposition", "track_loaded", "orientation", "vinylcontrol_enabled"] + \
       [f"hotcue_{i}_status" for i in range(1, 9)]
KEYS = []
for n in range(1, 5):
    g = f"[Channel{n}]"
    KEYS += [(g, k) for k in DECK]
    KEYS += [(f"[EqualizerRack1_{g}_Effect1]", f"parameter{i}") for i in (1, 2, 3)]
    KEYS += [(f"[QuickEffectRack1_{g}]", "super1"), (f"[QuickEffectRack1_{g}]", "enabled")]
    KEYS += [(f"[EffectRack1_EffectUnit{u}]", f"group_{g}_enable") for u in (1, 2)]
KEYS += [("[Master]", k) for k in ("crossfader", "gain", "headGain", "headMix", "balance", "headSplit")]
for u in (1, 2):
    e = f"[EffectRack1_EffectUnit{u}]"
    KEYS += [(e, "mix"), (e, "super1"), (e, "enabled")]
    KEYS += [(f"{e[:-1]}_Effect{i}]", "enabled") for i in (1, 2, 3)]
    KEYS += [(f"{e[:-1]}_Effect1]", "meta")]
KEYS += [(f"[Sampler{i}]", "play") for i in range(1, 17)]
KEYS += [("[Library]", "focused_widget"), ("[Skin]", "show_maximized_library")]

lock = threading.Lock()
log = open(OUT, "w", buffering=1)
T0 = time.monotonic()
seen = {}


def emit(s):
    with lock:
        log.write(f"{time.monotonic() - T0:8.2f} {s}\n")


def flx_port():
    out = subprocess.run(["aconnect", "-l"], capture_output=True, text=True).stdout
    m = re.search(r"client (\d+): 'DDJ-FLX10'", out)
    return f"{m.group(1)}:0" if m else None


def midi_thread():
    port = flx_port()
    if not port:
        emit("NO FLX-10 PORT")
        return
    p = subprocess.Popen(["aseqdump", "-p", port], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        line = line.strip()
        m = re.match(r"\s*\S+\s+(Note on|Note off|Control change|Pitch bend|System exclusive)\s*(.*)", line)
        if not m:
            continue
        kind, rest = m.groups()
        f = dict(re.findall(r"(channel|note|controller|value|velocity)\s+(-?\d+)", rest))
        if kind == "Control change":
            k = f"cc:{f.get('channel')}:{f.get('controller')}"
        elif kind.startswith("Note"):
            k = f"note:{f.get('channel')}:{f.get('note')}"
        else:
            k = f"{kind}:{f.get('channel')}"
        first = k not in seen
        seen[k] = seen.get(k, 0) + 1
        # jogs/knobs stream many messages: log the first one and then every 20th
        if first or seen[k] % 20 == 0 or kind.startswith("Note"):
            emit(f"MIDI {k} {rest}")


def rpc(sock, buf, i, msg):
    msg["id"] = i
    sock.sendall((json.dumps(msg) + "\n").encode())
    while True:
        while b"\n" not in buf[0]:
            d = sock.recv(65536)
            if not d:
                raise ConnectionError
            buf[0] += d
        line, buf[0] = buf[0].split(b"\n", 1)
        r = json.loads(line)
        if r.get("id") == i:
            return r


def co_thread():
    s = socket.socket(socket.AF_UNIX)
    s.connect(SOCK)
    buf = [b""]
    last = {}
    i = 0
    while True:
        i += 1
        try:
            r = rpc(s, buf, f"mon{i}", {"op": "co_get", "keys": [list(k) for k in KEYS], "timeout": 0.6})
        except Exception as ex:          # noqa: BLE001
            emit(f"CO error {ex}")
            time.sleep(1)
            continue
        if not r.get("ok"):
            emit(f"CO error {r}")
            time.sleep(1)
            continue
        for k, v in zip(KEYS, r["result"]):
            if v is None:
                continue
            old = last.get(k)
            if old is not None and abs(v - old) > 1e-4 and k[1] != "playposition":
                emit(f"CO {k[0]} {k[1]} {old:.4g} -> {v:.4g}")
            elif k[1] == "playposition" and old is not None and abs(v - old) > 0.002:
                emit(f"CO {k[0]} playposition {old:.4f} -> {v:.4f}")
            last[k] = v
        time.sleep(0.25)


threading.Thread(target=midi_thread, daemon=True).start()
threading.Thread(target=co_thread, daemon=True).start()
emit(f"monitor start, {len(KEYS)} controls watched")
end = time.monotonic() + DUR
while time.monotonic() < end:
    time.sleep(2)
    with open(OUT + ".json", "w") as f:
        json.dump({"midi": seen}, f, indent=0, sort_keys=True)
emit("monitor end")
