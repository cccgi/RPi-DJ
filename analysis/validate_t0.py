"""T0 validation: stem-free RPi-DJ analyzer vs PulseCrate-AI's stem-based results on the same 296 tracks.

  python validate_t0.py extract [--workers 6]   # heavy, resumable: caches t0_out/<pulsecrate_id>.pkl
  python validate_t0.py report                  # fit params on half A, score on half B, write the report

PulseCrate's output is a reference made by a stronger (GPU, 4-stem) pipeline, not human ground truth.
Reads G:/PulseCrate-AI/data/pulsecrate.db read-only. See plans/TRACKSENSE-PORT.md section 6.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import pickle
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "t0_out"
PC_DB = "file:G:/PulseCrate-AI/data/pulsecrate.db?mode=ro"
REPORT = HERE.parent / "docs" / "research" / "t0-validation.md"
PARAMS_OUT = HERE / "t0_params.json"

COARSE = {"intro": "intro", "buildup": "build", "drop": "drop", "chorus": "drop", "verse": "vocal", "pre_chorus": "vocal",
          "bridge": "vocal", "post_chorus": "vocal", "break": "break", "breakdown": "break", "groove": "break",
          "instrumental": "break", "outro": "outro", "trim": "trim"}


def load_pulsecrate() -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]]]:
    c = sqlite3.connect(PC_DB, uri=True)
    c.row_factory = sqlite3.Row
    tracks = {r["id"]: dict(r) for r in c.execute("SELECT * FROM tracks")}
    segs: Dict[str, List[Dict[str, Any]]] = {}
    for r in c.execute("SELECT * FROM segments ORDER BY track_id, seq"):
        segs.setdefault(r["track_id"], []).append(dict(r))
    cues: Dict[str, List[Dict[str, Any]]] = {}
    for r in c.execute("SELECT * FROM cues ORDER BY track_id, slot"):
        cues.setdefault(r["track_id"], []).append(dict(r))
    c.close()
    return tracks, segs, cues


# ----------------------------------------------------------------------------- extract

def _peak_mb() -> float:
    import psutil
    mi = psutil.Process().memory_info()
    return round(getattr(mi, "peak_wset", getattr(mi, "rss", 0)) / 2 ** 20, 1)


def _work(item: Tuple[str, str]) -> Dict[str, Any]:
    pid, path = item
    sys.path.insert(0, str(HERE))
    from rpidj_analysis import features
    t0 = time.perf_counter()
    try:
        feat = features.extract(path)
        tmp = OUT / f"{pid}.pkl.tmp"
        with open(tmp, "wb") as f:
            pickle.dump(feat, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, OUT / f"{pid}.pkl")
        return {"id": pid, "ok": True, "sec": round(time.perf_counter() - t0, 2), "timings": feat["timings"],
                "dur": feat["duration_sec"], "peak_mb": _peak_mb(), "worker": os.getpid()}
    except Exception as exc:  # recorded in the run log, the run continues
        return {"id": pid, "ok": False, "err": f"{type(exc).__name__}: {exc}", "peak_mb": _peak_mb(), "worker": os.getpid()}


def cmd_extract(workers: int) -> None:
    OUT.mkdir(exist_ok=True)
    tracks, _, _ = load_pulsecrate()
    todo = [(pid, t["file_path"]) for pid, t in tracks.items() if not (OUT / f"{pid}.pkl").exists()]
    print(f"{len(tracks)} tracks, {len(tracks) - len(todo)} cached, {len(todo)} to do, {workers} workers", flush=True)
    log = open(OUT / "_runlog.jsonl", "a", encoding="utf-8")
    t0 = time.perf_counter()
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for i, res in enumerate(ex.map(_work, todo, chunksize=1), 1):
            log.write(json.dumps(res) + "\n")
            log.flush()
            if not res["ok"] or i % 10 == 0 or i == len(todo):
                print(f"[{i}/{len(todo)}] {time.perf_counter() - t0:6.0f}s  {'ok' if res['ok'] else res['err']}", flush=True)
    print("extract done", flush=True)


# ----------------------------------------------------------------------------- metrics helpers

def kind_at(sections: List[Dict[str, Any]], t: float) -> Optional[Dict[str, Any]]:
    for s in sections:
        if s["start_sec"] <= t < s["end_sec"]:
            return s
    return None


def boundary_f1(ref: List[float], est: List[float], tol: float) -> Tuple[int, int, int]:
    """returns (hits, n_ref, n_est) with one-to-one greedy matching within tol."""
    used = set()
    hits = 0
    for r in ref:
        best, bd = None, tol
        for j, e in enumerate(est):
            if j not in used and abs(e - r) <= bd:
                best, bd = j, abs(e - r)
        if best is not None:
            used.add(best)
            hits += 1
    return hits, len(ref), len(est)


def cue_roles(cues: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    mi = [c["time_sec"] for c in cues if c["kind"] == "intro"]
    d1 = [c["time_sec"] for c in cues if c["kind"] in ("drop", "chorus")]
    mo = [c["time_sec"] for c in cues if c["kind"] == "outro"]
    return {"mix_in": min(mi) if mi else None, "drop1": min(d1) if d1 else None, "mix_out": max(mo) if mo else None}


def bars_sample(duration: float, step: float = 2.0) -> np.ndarray:
    return np.arange(1.0, max(duration - 1.0, 1.5), step)


def balanced_acc(y: np.ndarray, p: np.ndarray) -> float:
    pos, neg = y == 1, y == 0
    tpr = float(np.mean(p[pos] == 1)) if pos.any() else 1.0
    tnr = float(np.mean(p[neg] == 0)) if neg.any() else 1.0
    return 0.5 * (tpr + tnr)


# ----------------------------------------------------------------------------- report

def cmd_report() -> None:
    sys.path.insert(0, str(HERE))
    from rpidj_analysis import rules
    from rpidj_analysis.constants import camelot_compatible
    from scipy.stats import spearmanr

    tracks, segs, cues = load_pulsecrate()
    feats: Dict[str, Dict[str, Any]] = {}
    for pid in tracks:
        p = OUT / f"{pid}.pkl"
        if p.exists():
            with open(p, "rb") as f:
                feats[pid] = pickle.load(f)
    ids = sorted(feats)
    A = [i for i in ids if int(i[:8], 16) % 2 == 0]
    B = [i for i in ids if int(i[:8], 16) % 2 == 1]
    runlog = [json.loads(l) for l in open(OUT / "_runlog.jsonl", encoding="utf-8")] if (OUT / "_runlog.jsonl").exists() else []
    fails = [r for r in runlog if not r["ok"] and r["id"] not in feats]

    # per-track vocal truth samples (PulseCrate has_vocals over time)
    truth_v: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for pid in ids:
        ts = bars_sample(tracks[pid]["duration_sec"])
        y = np.array([1 if (s := kind_at(segs.get(pid, []), t)) and s["has_vocals"] else 0 for t in ts])
        truth_v[pid] = (ts, y)

    def vocal_score(params: Dict[str, Any], subset: List[str]) -> float:
        ys, ps = [], []
        for pid in subset:
            res = rules.analyze(feats[pid], params)
            ts, y = truth_v[pid]
            ys.append(y)
            ps.append(np.array([1 if (s := kind_at(res["sections"], t)) and s["has_vocals"] else 0 for t in ts]))
        return balanced_acc(np.concatenate(ys), np.concatenate(ps))

    # ---- fit vocal params on A
    p95s = np.array([feats[i]["vocal_p95"] for i in A])
    refs = [None] + [float(np.percentile(p95s, q)) for q in (25, 50, 75)]
    best = (-1.0, {})
    for vs in (0.15, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4):
        for vr in refs:
            prm = {"voc_scale": vs, "voc_ref": vr}
            sc = vocal_score(prm, A)
            if sc > best[0]:
                best = (sc, prm)
    params = dict(best[1])

    # ---- fit energy calibration on A (linear on raw club power)
    def raws(subset: List[str], prm: Dict[str, Any]) -> np.ndarray:
        return np.array([rules.analyze(feats[i], prm)["raw_club_power"] for i in subset])
    xa = raws(A, params)
    ya = np.array([tracks[i]["raw_club_power"] for i in A])
    a, b = np.polyfit(xa, ya, 1)
    params.update({"energy_a": float(a), "energy_b": float(b)})

    # ---- alternative: ridge blend of the 10 sub-scores -> PulseCrate ai_energy (fit on A); keep it only if it wins on A
    keys = ["kick_punch", "bass_bounce", "sidechain_pump", "perc_drive", "synth_drive", "drop_impact", "riser_tension",
            "vocal_drag_pct", "drop_duty_pct", "tempo_drive"]
    XA = np.array([[rules.analyze(feats[i], params)["scores"][k] for k in keys] for i in A])
    EA = np.array([tracks[i]["ai_energy"] for i in A])
    mu, sd = XA.mean(0), XA.std(0) + 1e-6
    Z = (XA - mu) / sd
    lam = 5.0
    w = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (EA - EA.mean()))
    ridge = {"mean": mu.tolist(), "std": sd.tolist(), "w": w.tolist(), "b": float(EA.mean())}
    rho_formula_A = float(spearmanr([rules.analyze(feats[i], params)["energy"] for i in A], EA).statistic)
    rho_ridge_A = float(spearmanr(Z @ w + EA.mean(), EA).statistic)
    energy_method = "ridge" if rho_ridge_A > rho_formula_A else "formula"
    if energy_method == "ridge":
        params["energy_ridge"] = ridge
    PARAMS_OUT.write_text(json.dumps(params, indent=2), encoding="utf-8")

    # ---- evaluate
    def bpm_ok(o: float, r: float) -> str:
        if abs(o - r) <= 0.5 or abs(o - r) / r <= 0.005:
            return "exact"
        for m in (2.0, 0.5, 1.5, 2 / 3):
            if abs(o * m - r) / r <= 0.01:
                return "octave"
        return "wrong"

    rows = []
    for pid in ids:
        f, t = feats[pid], tracks[pid]
        res = rules.analyze(f, params)
        fl = f["fluid"]
        tol = 4.0 * 60.0 / max(t["bpm"] or 120.0, 60.0)
        ref_b = [s["start_sec"] for s in segs.get(pid, []) if s["start_sec"] > 0.5]
        est_b = [s["start_sec"] for s in res["sections"] if s["start_sec"] > 0.5]
        hits, nr, ne = boundary_f1(ref_b, est_b, tol)
        ts = bars_sample(t["duration_sec"])
        rk = [COARSE.get((s := kind_at(segs.get(pid, []), x)) and s["kind"], None) for x in ts]
        ek = [COARSE.get((s := kind_at(res["sections"], x)) and s["kind"], None) for x in ts]
        cr, ce = cue_roles(cues.get(pid, [])), cue_roles(res["cues"])
        _, yv = truth_v[pid]
        pv = np.array([1 if (s := kind_at(res["sections"], x)) and s["has_vocals"] else 0 for x in ts])
        rows.append({
            "id": pid, "half": "A" if pid in A else "B",
            "bpm": bpm_ok(f["bpm"], t["bpm"]),
            "key_exact": fl["camelot_key"] == t["camelot_key"], "key_compat": camelot_compatible(fl["camelot_key"], t["camelot_key"]),
            "first_exact": fl["key_first_camelot"] == t["key_first_camelot"], "last_exact": fl["key_last_camelot"] == t["key_last_camelot"],
            "first_compat": camelot_compatible(fl["key_first_camelot"], t["key_first_camelot"]),
            "last_compat": camelot_compatible(fl["key_last_camelot"], t["key_last_camelot"]),
            "kc_ours": bool(fl["has_key_change"]), "kc_ref": bool(t["has_key_change"]),
            "b_hits": hits, "b_ref": nr, "b_est": ne,
            "kind_agree": float(np.mean([x == y for x, y in zip(rk, ek)])) if ts.size else 0.0,
            "cue": {k: (None if cr[k] is None or ce[k] is None else abs(cr[k] - ce[k]) <= tol) for k in cr},
            "voc_y": yv, "voc_p": pv,
            "pick_ours": sum(1 for s in res["sections"] if s.get("has_vocal_pickup")),
            "pick_ref": sum(1 for s in segs.get(pid, []) if s.get("has_vocal_pickup")),
            "e_ours": res["energy"], "e_ref": t["ai_energy"], "raw_ours": res["raw_club_power"],
            "timings": f["timings"], "dur": f["duration_sec"],
        })

    def pct(xs: List[bool]) -> str:
        xs = [x for x in xs if x is not None]
        return f"{100.0 * np.mean(xs):.1f} % (n={len(xs)})" if xs else "n/a"

    R = rows
    RB = [r for r in R if r["half"] == "B"]
    bpm_c = {k: sum(1 for r in R if r["bpm"] == k) for k in ("exact", "octave", "wrong")}
    hits = sum(r["b_hits"] for r in RB)
    nref = sum(r["b_ref"] for r in RB)
    nest = sum(r["b_est"] for r in RB)
    prec, rec = hits / max(nest, 1), hits / max(nref, 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    vy = np.concatenate([r["voc_y"] for r in RB])
    vp = np.concatenate([r["voc_p"] for r in RB])
    eo = np.array([r["e_ours"] for r in RB])
    er = np.array([r["e_ref"] for r in RB])
    rho = float(spearmanr(eo, er).statistic)
    rho_raw_all = float(spearmanr([r["raw_ours"] for r in R], [tracks[r["id"]]["raw_club_power"] for r in R]).statistic)
    tt = np.array([r["timings"]["total"] for r in R])
    per_min = tt / (np.array([r["dur"] for r in R]) / 60.0)
    stage = {k: float(np.median([r["timings"][k] for r in R])) for k in ("decode", "beats", "key", "vocals", "phrases")}
    ok_logs = [r for r in runlog if r.get("ok")]
    peak = max((r["peak_mb"] for r in ok_logs), default=0.0)
    kc_tp = sum(1 for r in R if r["kc_ours"] and r["kc_ref"])
    kc_o, kc_r = sum(r["kc_ours"] for r in R), sum(r["kc_ref"] for r in R)

    def gate(ok: bool) -> str:
        return "PASS" if ok else "FAIL"

    key_c = np.mean([r["key_compat"] for r in R]) * 100
    fl_ex = np.mean([r["first_exact"] and r["last_exact"] for r in R]) * 100
    cue_d1 = [r["cue"]["drop1"] for r in RB if r["cue"]["drop1"] is not None]
    cue_all = [r["cue"][k] for r in RB for k in ("mix_in", "drop1", "mix_out") if r["cue"][k] is not None]
    lines = [
        "# T0 validation: stem-free analyzer vs PulseCrate-AI (stem-based)",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `analysis/validate_t0.py report`. Tracks analysed: **{len(ids)} / {len(tracks)}**"
        + (f" ({len(fails)} failed)" if fails else "") + ".",
        "",
        "Reference = PulseCrate-AI results in `G:\\PulseCrate-AI\\data\\pulsecrate.db` (Demucs 4-stem on RTX 3090, plus its",
        "own rules). It is a *stronger pipeline*, not human-checked truth, so these numbers measure how close we get",
        "to it without stems. Settings with a fitted value (vocal scale/gate, energy calibration) were fitted on half A",
        f"({len(A)} tracks) and are scored on half B ({len(B)} tracks) only. BPM and key use no fitted values, so all tracks count.",
        "",
        "## Gates (plans/TRACKSENSE-PORT.md section 6)",
        "",
        "| Check | Result | Gate | |",
        "|---|---|---|---|",
        f"| Longest key same or compatible (relative / ±1) | {key_c:.1f} % | ≥ 85 % | {gate(key_c >= 85)} |",
        f"| First AND last key exact | {fl_ex:.1f} % | ≥ 80 % | {gate(fl_ex >= 80)} |",
        f"| Section boundaries within 1 bar (F1, half B) | {100 * f1:.1f} % (P {100 * prec:.0f} / R {100 * rec:.0f}) | ≥ 70 % | {gate(f1 >= 0.70)} |",
        f"| Cues Mix In / 1st Drop / Mix Out within 1 bar (half B) | {100 * np.mean(cue_all):.1f} % | ≥ 75 % | {gate(np.mean(cue_all) >= 0.75)} |",
        f"| Energy rank correlation after calibration (half B, Spearman) | {rho:.2f} | ≥ 0.80 | {gate(rho >= 0.80)} |",
        f"| Vocal-or-not per 2 s (half B, balanced accuracy) | {100 * balanced_acc(vy, vp):.1f} % | ≥ 80 % | {gate(balanced_acc(vy, vp) >= 0.80)} |",
        "",
        "## Details",
        "",
        f"- **BPM** (all): exact {bpm_c['exact']}, half/double/3:2 {bpm_c['octave']}, wrong {bpm_c['wrong']}.",
        f"- **Longest key** exact {pct([r['key_exact'] for r in R])}; compatible {pct([r['key_compat'] for r in R])}.",
        f"- **First key** exact {pct([r['first_exact'] for r in R])}, compatible {pct([r['first_compat'] for r in R])}. "
        f"**Last key** exact {pct([r['last_exact'] for r in R])}, compatible {pct([r['last_compat'] for r in R])}.",
        f"- **Key change flag**: PulseCrate {kc_r} tracks, ours {kc_o}, both {kc_tp}.",
        f"- **Section type per 2 s** (coarse classes intro/build/drop/vocal/break/outro/trim, half B): {100 * np.mean([r['kind_agree'] for r in RB]):.1f} %.",
        f"- **Cues within 1 bar** (half B): Mix In {pct([r['cue']['mix_in'] for r in RB])}, 1st Drop {pct(cue_d1)}, Mix Out {pct([r['cue']['mix_out'] for r in RB])}.",
        f"- **Vocals** (half B): PulseCrate vocal share {100 * vy.mean():.1f} %, ours {100 * vp.mean():.1f} %, plain agreement {100 * np.mean(vy == vp):.1f} %.",
        f"- **Vocal lead-in pickups** (all): PulseCrate {sum(r['pick_ref'] for r in R)}, ours {sum(r['pick_ours'] for r in R)}.",
        f"- **Energy** (half B): mean abs difference {np.mean(np.abs(eo - er)):.2f}, within ±1.0: {100 * np.mean(np.abs(eo - er) <= 1.0):.1f} %. "
        f"Raw score rank correlation before calibration (all): {rho_raw_all:.2f}. "
        f"Method chosen on half A: **{energy_method}** (Spearman on A: formula {rho_formula_A:.2f}, ridge blend {rho_ridge_A:.2f}).",
        f"- **Sub-score rank correlation with PulseCrate** (all): "
        + ", ".join(f"{k} {spearmanr([rules.analyze(feats[r['id']], params)['scores'][k] for r in R], [tracks[r['id']][pk] for r in R]).statistic:.2f}"
                    for k, pk in [("kick_punch", "kick_punch_score"), ("bass_bounce", "bass_bounce_score"), ("drop_impact", "drop_impact_score"),
                                  ("vocal_drag_pct", "vocal_drag_pct")]) + ".",
        f"- **Fitted params** (`analysis/t0_params.json`): `{json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in params.items() if k != 'energy_ridge'})}`; "
        f"vocal fit score on A {100 * best[0]:.1f} %.",
        "",
        "## Speed and memory (this PC, not the Pi)",
        "",
        f"- Per track: median {np.median(tt):.1f} s, p90 {np.percentile(tt, 90):.1f} s, max {tt.max():.1f} s "
        f"(median {np.median(per_min):.2f} s per minute of audio), with several workers in parallel.",
        f"- Median per stage (s): " + ", ".join(f"{k} {v:.2f}" for k, v in stage.items()) + ".",
        f"- Peak working set of one worker process: {peak:.0f} MB (includes Python + librosa/numba JIT).",
        "- Pi 5 cores are roughly 3-5x slower than this PC's per core; T1 must measure on the Pi with Mixxx playing.",
        "",
    ]
    if fails:
        lines += ["## Failures", ""] + [f"- `{r['id']}`: {r['err']}" for r in fails] + [""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "report"])
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    cmd_extract(a.workers) if a.cmd == "extract" else cmd_report()
