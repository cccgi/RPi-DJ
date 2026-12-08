"""Deploy PulseCrate-analysed tracks + one library index to the Pi (PC side).

  analysis\\.venv\\Scripts\\python.exe tools\\deploy_library.py [--host rpi@192.168.0.159] [--index-only]

Audio  -> /srv/rpi-dj-music/pulsecrate/<file name>   (owner dj; Mixxx library folder)
Index  -> /var/lib/rpi-dj/library/library.json        (read by rpi-dj-core)

library.json = {"version": 1, "built": iso, "tracks": [ {
   id, path (on the Pi), file_name, artist, title, duration_sec, format, bitrate_kbps,
   bpm, downbeat_sec, phrase_offset_beats          <- OUR grid (analysis/t0_out; PulseCrate's downbeats are
                                                      bar-exact only 26 % vs beat_this, ours 76 %)
   key (camelot), key_first, key_last, energy (1-10), lufs, quality_flag,
   sections: [{kind,label,start_sec,end_sec,bars,energy,has_vocals,key}],
   cues: [{slot,name,kind,time_sec,color}],
   waveform: {bins, bands: {drums,bass,other,vocals: [0..255 ints]}}  (PulseCrate 720-bin stem waveform)
 } ] }
"""
import argparse
import json
import os
import pickle
import sqlite3
import subprocess
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PC_DB = "file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro"
WAVES = Path("G:/PulseCrate-AI/data/waveforms")
GRID = ROOT / "analysis" / "t0_out"
PI_MUSIC = "/srv/rpi-dj-music/pulsecrate"
PI_INDEX_DIR = "/var/lib/rpi-dj/library"


def build_index(rows, segs, cues, names):
    tracks = []
    for t in rows:
        tid = t["id"]
        g = GRID / f"{tid}.pkl"
        grid = pickle.load(open(g, "rb")) if g.exists() else {}
        wf = None
        if t["waveform_file"] and (WAVES / t["waveform_file"]).exists():
            w = json.loads((WAVES / t["waveform_file"]).read_text(encoding="utf-8"))
            bands = {}
            for b in ("drums", "bass", "other", "vocals"):
                if b in w:
                    bands[b] = [min(255, int(round(255 * float(x)))) for x in w[b]]
            wf = {"bins": w.get("bins", 720), "bands": bands}
        tracks.append({
            "id": tid, "path": f"{PI_MUSIC}/{names[tid]}", "file_name": names[tid],
            "artist": t["artist"] or "", "title": t["title"] or Path(t["file_name"]).stem,
            "duration_sec": t["duration_sec"], "format": t["format"], "bitrate_kbps": t["bitrate_kbps"],
            "bpm": float(grid.get("bpm", t["bpm"] or 0)), "downbeat_sec": float(grid.get("downbeat_sec", t["downbeat_sec"] or 0)),
            "phrase_offset_beats": int(grid.get("phrase_offset_beats", 0)), "grid_source": "rpi-dj" if grid else "pulsecrate",
            "key": t["camelot_key"], "key_first": t["key_first_camelot"], "key_last": t["key_last_camelot"],
            "energy": t["ai_energy_int"] or t["ai_energy"], "lufs": t["lufs"], "quality_flag": t["quality_flag"],
            "sections": [{"kind": s["kind"], "label": s["label"], "start_sec": s["start_sec"], "end_sec": s["end_sec"],
                          "bars": s["bars"], "energy": s["energy_score"], "has_vocals": bool(s["has_vocals"]),
                          "key": s["camelot_key"]} for s in segs.get(tid, [])],
            "cues": [{"slot": c["slot"], "name": c["name"], "kind": c["kind"], "time_sec": c["time_sec"],
                      "color": c["color_hex"]} for c in cues.get(tid, [])],
            "waveform": wf,
        })
    return {"version": 1, "built": time.strftime("%Y-%m-%dT%H:%M:%S"), "tracks": tracks}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="rpi@192.168.0.159")
    ap.add_argument("--index-only", action="store_true")
    a = ap.parse_args()
    c = sqlite3.connect(PC_DB, uri=True)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT * FROM tracks ORDER BY artist, title")]
    segs, cues = {}, {}
    for r in c.execute("SELECT * FROM segments ORDER BY track_id, seq"):
        segs.setdefault(r["track_id"], []).append(dict(r))
    for r in c.execute("SELECT * FROM cues ORDER BY track_id, slot"):
        cues.setdefault(r["track_id"], []).append(dict(r))
    # unique file names on the Pi (same name in two folders -> prefix the id)
    names, seen = {}, set()
    for t in rows:
        n = Path(t["file_path"]).name
        if n.lower() in seen:
            n = f"{t['id']}_{n}"
        seen.add(n.lower())
        names[t["id"]] = n

    index = build_index(rows, segs, cues, names)
    data = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    print(f"index: {len(index['tracks'])} tracks, {len(data) / 1e6:.1f} MB")

    ssh = ["ssh", "-o", "BatchMode=yes", a.host]
    subprocess.run(ssh + [f"sudo install -d -o dj -g dj -m 755 {PI_MUSIC} {PI_INDEX_DIR}"], check=True)
    # index (atomic replace)
    subprocess.run(ssh + [f"sudo -u dj tee {PI_INDEX_DIR}/library.json.tmp >/dev/null && "
                          f"sudo -u dj mv {PI_INDEX_DIR}/library.json.tmp {PI_INDEX_DIR}/library.json"],
                   input=data, check=True)
    print("index deployed")
    if a.index_only:
        return
    # audio: skip files already there with the same size
    have = subprocess.run(ssh + [f"cd {PI_MUSIC} && find . -maxdepth 1 -type f -printf '%f\\t%s\\n'"],
                          capture_output=True, check=True).stdout.decode("utf-8", "replace")
    present = {ln.split("\t")[0]: int(ln.split("\t")[1]) for ln in have.splitlines() if "\t" in ln}
    todo = [t for t in rows if present.get(names[t["id"]]) != os.path.getsize(t["file_path"])]
    print(f"audio: {len(rows) - len(todo)} already on the Pi, {len(todo)} to copy")
    if not todo:
        return
    p = subprocess.Popen(ssh + [f"sudo -u dj tar -x -C {PI_MUSIC} -f -"], stdin=subprocess.PIPE)
    t0 = time.time()
    with tarfile.open(fileobj=p.stdin, mode="w|", format=tarfile.PAX_FORMAT, encoding="utf-8") as tf:
        for i, t in enumerate(todo, 1):
            tf.add(t["file_path"], arcname=names[t["id"]])
            if i % 25 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)
    p.stdin.close()
    if p.wait() != 0:
        raise SystemExit("tar on the Pi failed")
    print("audio deployed")


if __name__ == "__main__":
    main()
