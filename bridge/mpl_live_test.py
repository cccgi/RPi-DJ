"""Live Mix Point Link test on the Pi (T-MPL1): plan A -> B from our on-device analysis, then run the director at
20 Hz against the real Mixxx 2.5 engine through the patch-free bridge, and measure what Mixxx actually did.

  cd ~/rpi-dj-analyzer && .venv/bin/python mpl_live_test.py A_ID B_ID [style] [--stems]
Decks: A on [Channel1], B on [Channel2] (Mixxx started with A and B files). Writes out/live_<style>.jsonl + prints
a summary: start timing, tick latency, beat phase between decks (Mixxx grids AND our grids), end state.
"""
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from mixxx_bridge import Bridge  # noqa: E402
from rpidj_analysis import automix, director, mpl, rules  # noqa: E402

PARAMS = json.loads((HERE / "t0_params.json").read_text())
TICK = 0.05
PREROLL_BEATS = 16
A_G, B_G = "[Channel1]", "[Channel2]"


def view(tid):
    f = pickle.load(open(HERE / "out" / f"{tid}.pkl", "rb"))
    r = rules.analyze(f, PARAMS)
    return f, mpl.TrackView(tid, f["bpm"], f["beats"], f["downbeat_sec"], f["music_end"], r["sections"], r["energy"], tid)


def wrap(x):
    return (x + 0.5) % 1.0 - 0.5


def main():
    a_id, b_id = sys.argv[1], sys.argv[2]
    style = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else "auto"
    stems = "--stems" in sys.argv
    fa, A = view(a_id)
    fb, B = view(b_id)
    p = automix.plan_next(A, B, style=style, stems=stems)
    if p is None:
        raise SystemExit("no plan")
    print(f"plan: {p['style_name']} {p['blend_beats']} beats, A out {p['a_section']} @ {p['a_t0']:.2f}s, "
          f"B in {p['b_section']} @ {p['b_t0']:.2f}s, speed {p['b_speed']}, mode {p['tempo_mode']}, notes {p['notes']}")

    br = Bridge.open()
    assert br.ping(), "bridge not answering"
    st = br.get([(A_G, "duration"), (B_G, "duration"), (A_G, "file_bpm"), (B_G, "file_bpm")])
    a_dur, b_dur = st[(A_G, "duration")], st[(B_G, "duration")]
    print(f"Mixxx: A {a_dur:.1f}s {st[(A_G, 'file_bpm')]} bpm, B {b_dur:.1f}s {st[(B_G, 'file_bpm')]} bpm; "
          f"ours A {A.bpm} B {B.bpm}")

    # clean start: both stopped, A cued PREROLL_BEATS before t0, A is the sync leader
    br.set([(A_G, "play", 0), (B_G, "play", 0), (A_G, "sync_enabled", 0), (B_G, "sync_enabled", 0)])
    time.sleep(0.3)
    a_start = p["a_t0"] - PREROLL_BEATS * A.beat
    br.set([(A_G, "quantize", 1), (A_G, "playposition", a_start / a_dur)])
    echo_ix = br.find_effect(4, 2) if p["style"] == "echo" else None
    if p["style"] == "echo":
        print(f"Echo found at visible-effects index {echo_ix}")
    d = director.Director(p, A_G, B_G, b_native_bpm=B.bpm, echo_index=echo_ix)
    br.set(d.prepare(b_dur))
    time.sleep(0.5)
    br.set([(A_G, "sync_enabled", 1), (A_G, "play", 1)])

    log = []
    t_start = time.monotonic()
    b_started_at = None
    n_end = p["blend_beats"] + 12
    keys = [(A_G, "playposition"), (B_G, "playposition"), (A_G, "beat_distance"), (B_G, "beat_distance"),
            (A_G, "play"), (B_G, "play"), (B_G, "bpm"), (A_G, "bpm")]
    while True:
        t0 = time.monotonic()
        if t0 - t_start > 180:
            log.append({"t": t0 - t_start, "err": "gave up after 180 s"})
            break
        r = br.get(keys, timeout=0.2)
        if any(v is None for v in r.values()):
            log.append({"t": t0 - t_start, "err": "read timeout"})
            time.sleep(TICK)
            continue
        ta = r[(A_G, "playposition")] * a_dur
        tb = r[(B_G, "playposition")] * b_dur
        a_beat = (ta - p["a_t0"]) / A.beat
        b_beat = (tb - p["b_t0"]) / B.beat * p["tempo_mult"] if r[(B_G, "play")] else None
        cmds = d.tick(a_beat, b_beat)
        if cmds:
            br.set(cmds)
        t1 = time.monotonic()
        rec = {"t": round(t0 - t_start, 3), "a_beat": round(a_beat, 3), "ta": round(ta, 4), "tb": round(tb, 4),
               "bd_a": r[(A_G, "beat_distance")], "bd_b": r[(B_G, "beat_distance")],
               "play_b": r[(B_G, "play")], "bpm_a": r[(A_G, "bpm")], "bpm_b": r[(B_G, "bpm")],
               "lat_ms": round(1000 * (t1 - t0), 2), "cmds": cmds}
        if r[(B_G, "play")] and b_started_at is None:
            b_started_at = rec
        log.append(rec)
        if d.done() or max(a_beat, b_beat or -1e9) > n_end + 40:
            break
        time.sleep(max(0.0, TICK - (time.monotonic() - t0)))

    # end state of every control the director owns
    owned = sorted({(g, k) for rec in log for g, k, _ in rec.get("cmds", [])})
    extra = [(A_G, "play"), (B_G, "play")]
    if echo_ix:
        extra += [(director.ECHO_SLOT, "loaded_effect"), (director.ECHO_SLOT, "enabled"),
                  (director.ECHO_SLOT, "num_parameters")]
    end = br.get(owned + extra, timeout=1.0)
    br.set([(B_G, "play", 0), (A_G, "sync_enabled", 0), (B_G, "sync_enabled", 0)])     # test cleanup
    out = HERE / "out" / f"live_{p['style']}{'_stems' if stems else ''}.jsonl"
    with open(out, "w") as fh:
        fh.write(json.dumps({"plan": {k: p[k] for k in ("style", "blend_beats", "a_t0", "b_t0", "b_speed",
                                                         "tempo_mode", "notes")}}) + "\n")
        for rec in log:
            fh.write(json.dumps(rec) + "\n")

    # ---- summary
    play_rows = [x for x in log if "err" not in x and x["play_b"] and x["a_beat"] >= 1]
    lat = np.array([x["lat_ms"] for x in log if "lat_ms" in x])
    print(f"ticks {len(log)}, read timeouts {sum(1 for x in log if 'err' in x)}, loop latency median "
          f"{np.median(lat):.1f} ms, max {lat.max():.1f} ms")
    if b_started_at:
        print(f"B play seen at A beat {b_started_at['a_beat']:+.2f}, B pos {b_started_at['tb']:.3f}s (in-point "
              f"{p['b_t0']:.3f}s)")
    if play_rows:
        per = np.array([60.0 / x["bpm_a"] for x in play_rows])
        mx = np.array([wrap(x["bd_a"] - x["bd_b"]) for x in play_rows]) * per * 1000
        # our grids: phase of each deck vs its own downbeat grid (B runs at bpm_b/B.bpm speed)
        oa = np.array([wrap((x["ta"] - A.downbeat) / A.beat) for x in play_rows])
        ob = np.array([wrap((x["tb"] - B.downbeat) / B.beat) for x in play_rows])
        ours = np.array([wrap(a - b) for a, b in zip(oa, ob)]) * per * 1000
        for name, v in (("Mixxx grids", mx), ("our grids  ", ours)):
            print(f"beat phase A vs B ({name}): median {np.median(np.abs(v)):.1f} ms, p95 "
                  f"{np.percentile(np.abs(v), 95):.1f} ms, signed median {np.median(v):+.1f} ms")
        # B's bar position relative to A's (our grids): beats since in-point vs a_beat, mod 4
        bb = np.array([(x["tb"] - p["b_t0"]) / B.beat * p["tempo_mult"] for x in play_rows])
        ab = np.array([x["a_beat"] for x in play_rows])
        print(f"bar alignment (our grids): B beats-from-in-point minus A beats-from-t0: median "
              f"{np.median(bb - ab):+.3f} beats")
    print("end state:", {f"{g},{k}": v for (g, k), v in end.items()})
    print("log:", out)


if __name__ == "__main__":
    main()
