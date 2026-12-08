"""Cheap rules on top of features.extract(): sections (Song Map), Energy 1-10 + sub-scores, Auto Cues.

Ported from PulseCrate-AI music_intelligence.analyze_stems_and_structure (second half) and
tracksense_engine.enrich_tracksense_sections_and_magic_cues / generate_magic_cue_points / detect_vocal_lead_in.
The formulas are unchanged; only inputs differ (band-split mix instead of stems), so a few PARAMS
(vocal scale/gate, energy calibration) are fitted against PulseCrate's stem-based results in T0.
Runs in milliseconds, so presets and params can change without re-decoding audio.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from .constants import SECTION_COLORS

DEFAULT_PARAMS: Dict[str, Any] = {
    "voc_scale": 0.5,      # our vocal envelope (0..1 ~ p95) -> PulseCrate's vocal-stem/mix RMS ratio
    "voc_ref": None,       # optional absolute gate: tracks whose raw vocal p95 is below this are scaled down
    "energy_a": 1.0,       # raw_club_power calibration: raw' = a * raw + b
    "energy_b": 0.0,
    "has_vocals_pct": 24.0,
}
PRESETS = ("club", "mix_points", "vocals")


def _soft_cap(val: float, midpoint: float, steepness: float = 1.0) -> float:
    if val <= 0.0:
        return 0.0
    z = (val / max(midpoint, 1e-6)) ** steepness
    return float(np.clip(98.0 * (z / (1.0 + z)), 0.0, 98.0))


def energy_from_raw(raw: float) -> float:
    x = (raw - 53.0) / 13.5
    sig = 1.0 / (1.0 + np.exp(-x))
    return round(float(np.clip(1.1 + 8.8 * (0.68 * sig + 0.32 * (raw / 96.0)), 1.0, 9.9)), 1)


# ----------------------------------------------------------------------------- base sections + energy

def _base_sections(feat: Dict[str, Any], P: Dict[str, Any]) -> Dict[str, Any]:
    bpm = float(feat["bpm"])
    duration = float(feat["duration_sec"])
    gate = min(1.0, feat["vocal_p95"] / P["voc_ref"]) if P.get("voc_ref") else 1.0
    phrases = []
    for p in feat["phrases"]:
        ps = dict(p)
        ps["voc_rel"] = ps["voc_raw"] * P["voc_scale"] * gate
        ps["propulsion"] = 1.35 * ps["kick_rel"] + 1.30 * ps["bass_rel"] + 0.65 * ps["synth_rel"] + 0.55 * ps["hat_rel"]
        phrases.append(ps)
    if not phrases:
        phrases = [{"idx": 0, "start_sec": 0.0, "end_sec": round(duration, 3), "bars": 16, "kick_rel": 0.2, "bass_rel": 0.2,
                    "hat_rel": 0.1, "synth_rel": 0.2, "voc_rel": 0.2, "kick_crest": 1.2, "offbeat_ratio": 0.6,
                    "riser_slope": 0.0, "bass_cut_tension": 0.0, "propulsion": 0.7}]

    props = np.array([ps["propulsion"] for ps in phrases])
    peak = float(np.percentile(props, 90)) + 1e-6
    n_p = len(phrases)
    kinds: List[str] = []
    for i, ps in enumerate(phrases):
        rel_pos = i / max(n_p - 1, 1)
        rel = ps["propulsion"] / peak
        nxt = (phrases[i + 1]["propulsion"] / peak) if i + 1 < n_p else rel
        low = ps["kick_rel"] + ps["bass_rel"]
        if i == 0 and rel < 0.80:
            kinds.append("intro")
        elif rel_pos >= 0.86 and rel < 0.78 and ps["voc_rel"] < 0.28:
            kinds.append("outro")
        elif rel >= 0.78 and low >= 0.52 and ps["voc_rel"] < 0.48:
            kinds.append("drop")
        elif (nxt - rel >= 0.22) or (ps["riser_slope"] > 0.055 and nxt >= 0.76) or (ps["bass_cut_tension"] > 0 and nxt >= 0.74):
            kinds.append("build")
        elif ps["voc_rel"] >= 0.25 and rel < 0.82:
            kinds.append("vocal")
        elif rel_pos < 0.13 and rel < 0.78:
            kinds.append("intro")
        elif rel_pos > 0.85 and rel < 0.80:
            kinds.append("outro")
        elif rel >= 0.82 and low >= 0.46:
            kinds.append("drop")
        else:
            kinds.append("breakdown")
    if "drop" not in kinds and peak > 0.95:
        bi = int(np.argmax(props))
        if phrases[bi]["kick_rel"] + phrases[bi]["bass_rel"] >= 0.45:
            kinds[bi] = "drop"

    merged: List[Dict[str, Any]] = []
    for ps, k in zip(phrases, kinds):
        if merged and merged[-1]["kind"] == k:
            merged[-1]["end_sec"] = ps["end_sec"]
            merged[-1]["bars"] += ps["bars"]
            merged[-1]["_items"].append(ps)
        else:
            merged.append({"kind": k, "start_sec": ps["start_sec"], "end_sec": ps["end_sec"], "bars": ps["bars"], "_items": [ps]})

    # ---- sub-scores (0..98) and Energy, same formulas as PulseCrate
    ls = float(feat["loudness_scale"])
    pump = feat.get("pump_ratio")
    sidechain = _soft_cap(pump, 0.22, 1.35) if pump is not None else 20.0
    stereo_width = 1.0  # mono analysis on the Pi; PulseCrate used the 'other' stem's side/mid ratio
    stability = float(feat["beat_stability"])
    drops = [ps for ps, k in zip(phrases, kinds) if k == "drop"] or phrases
    crests = feat["kick_crests"]
    offs = feat["offbeat_ratios"]
    kick_raw = float(np.percentile([p["kick_rel"] for p in drops], 80)) * ls * \
        (0.55 + 0.22 * min(float(np.percentile(crests, 75)) if crests else 1.3, 4.5))
    kick_punch = _soft_cap(kick_raw, 0.62, 1.55)
    med_off = float(np.percentile(offs, 80)) if offs else 0.65
    bass_raw = float(np.percentile([p["bass_rel"] for p in drops], 80)) * ls * (0.45 + 0.65 * max(0.0, med_off - 0.55)) + 0.0020 * sidechain
    bass_bounce = _soft_cap(bass_raw, 0.68, 1.50)
    perc_drive = _soft_cap(float(np.percentile([p["hat_rel"] for p in drops], 80)) * ls + 0.0008 * stability, 0.24, 1.35)
    synth_drive = _soft_cap(float(np.percentile([p["synth_rel"] for p in drops], 80)) * ls * (0.78 + 0.35 * min(stereo_width, 1.2)), 0.46, 1.35)

    core = [ps for ps, k in zip(phrases, kinds) if k not in ("intro", "outro")] or phrases
    core_bars = sum(p["bars"] for p in core) or 1
    drag_bars = sum(p["bars"] for p in core if (p["voc_rel"] >= 0.23 and p["kick_rel"] + p["bass_rel"] < 0.56) or p["propulsion"] < 0.64 * peak)
    drop_bars = sum(p["bars"] for p, k in zip(phrases, kinds) if k == "drop")
    total_bars = sum(p["bars"] for p in phrases) or 1
    vocal_drag = float(np.clip(drag_bars / core_bars * 100.0, 0, 100))
    drop_duty = float(np.clip(drop_bars / total_bars * 100.0, 0, 100))

    jumps, risers = [], []
    for i, (ps, k) in enumerate(zip(phrases, kinds)):
        if ps["riser_slope"] > 0 or ps["bass_cut_tension"] > 0:
            risers.append(ps["riser_slope"] * 180.0 + ps["bass_cut_tension"] * 22.0)
        if k == "drop" and i > 0 and kinds[i - 1] != "drop":
            pv = phrases[i - 1]
            jumps.append(max(0.0, ps["kick_rel"] + ps["bass_rel"] - pv["kick_rel"] - pv["bass_rel"])
                         + 0.45 * max(0.0, ps["propulsion"] - pv["propulsion"]))
    riser_tension = float(np.clip(max(risers) if risers else 16.0, 0, 98))
    drop_raw = (0.34 * kick_punch + 0.32 * bass_bounce + min(20.0, (max(jumps) if jumps else 0.12) * 26.0)
                + 0.10 * synth_drive + 0.08 * riser_tension + min(10.0, drop_duty * 0.16))
    if "drop" not in kinds:
        drop_raw *= 0.52
    drop_impact = float(np.clip(drop_raw * 0.94, 0, 99))

    if bpm < 96:
        tempo_drive = 18.0 + max(0.0, bpm - 65.0) * 0.75
    elif bpm < 122:
        tempo_drive = 41.0 + (bpm - 96.0) * 1.05
    elif bpm <= 134:
        tempo_drive = 68.0 + (bpm - 122.0) * 1.35
    elif bpm <= 160:
        tempo_drive = 84.5 + min(13.5, (bpm - 134.0) * 0.65)
    else:
        tempo_drive = 92.0
    drag_pen = max(0.0, (vocal_drag - 26.0) * 0.24) + ((30.0 - drop_duty) * 0.22 if drop_duty < 30.0 else 0.0)
    duty_bonus = max(0.0, (drop_duty - 38.0) * 0.16)
    raw_power = float(np.clip(0.24 * drop_impact + 0.24 * bass_bounce + 0.17 * kick_punch + 0.10 * sidechain
                              + 0.09 * synth_drive + 0.06 * perc_drive + 0.10 * tempo_drive + duty_bonus - drag_pen, 5.0, 99.0))
    energy = energy_from_raw(float(np.clip(P["energy_a"] * raw_power + P["energy_b"], 5.0, 99.0)))
    ridge = P.get("energy_ridge")
    if ridge:  # learned blend of the sub-scores (fitted in T0 on half A); replaces the formula when present
        vec = np.array([kick_punch, bass_bounce, sidechain, perc_drive, synth_drive, drop_impact, riser_tension,
                        vocal_drag, drop_duty, tempo_drive])
        z = (vec - np.array(ridge["mean"])) / np.array(ridge["std"])
        energy = round(float(np.clip(float(np.dot(z, ridge["w"])) + ridge["b"], 1.0, 9.9)), 1)

    segs: List[Dict[str, Any]] = []
    dn = bn = 0
    label_map = {"intro": "Intro", "vocal": "Vocal / Verse", "breakdown": "Breakdown", "outro": "Outro"}
    for i, m in enumerate(merged):
        k = m["kind"]
        if k == "drop":
            dn += 1
            lbl = f"DROP {dn}"
        elif k == "build":
            bn += 1
            lbl = f"Build-Up {bn}"
        else:
            lbl = label_map.get(k, k.title())
        it = m["_items"]
        seg_prop = float(np.mean([x["propulsion"] for x in it])) / peak
        segs.append({
            "seq": i, "label": lbl, "kind": k, "start_sec": m["start_sec"], "end_sec": m["end_sec"], "bars": m["bars"],
            "energy_score": round(float(np.clip(energy * (0.45 + 0.62 * seg_prop) - (0.9 if k in ("intro", "outro", "breakdown") else 0.0), 1.0, 9.9)), 1),
            "bass_bounce": round(_soft_cap(float(np.mean([x["bass_rel"] * (0.5 + 0.55 * max(0.0, x["offbeat_ratio"] - 0.5)) for x in it])), 0.42, 1.5), 1),
            "vocal_pct": round(float(np.clip(np.mean([x["voc_rel"] / (x["propulsion"] + x["voc_rel"] + 1e-5) for x in it]) * 100.0, 0, 100)), 1),
        })
    return {
        "segments": segs, "raw_club_power": round(raw_power, 2), "energy": energy,
        "scores": {"kick_punch": round(kick_punch, 1), "bass_bounce": round(bass_bounce, 1), "sidechain_pump": round(sidechain, 1),
                   "perc_drive": round(perc_drive, 1), "synth_drive": round(synth_drive, 1), "drop_impact": round(drop_impact, 1),
                   "riser_tension": round(riser_tension, 1), "vocal_drag_pct": round(vocal_drag, 1), "drop_duty_pct": round(drop_duty, 1),
                   "tempo_drive": round(tempo_drive, 1)},
    }


# ----------------------------------------------------------------------------- vocal lead-in (envelope version)

def vocal_lead_in(env: np.ndarray, fps: float, p92: float, start: float, bpm: float) -> Dict[str, Any]:
    """detect_vocal_lead_in on the vocal-activity envelope instead of a vocal stem."""
    none = {"has_pickup": False, "beat_snapped_sec": round(start, 3), "bar_snapped_sec": round(start, 3), "pickup_beats_early": 0}
    beat = 60.0 / max(bpm, 60.0)
    bar = 4.0 * beat
    if start < 0.5 * beat or p92 <= 1e-6:
        return none

    def win(t0: float, t1: float) -> float:
        f0 = max(0, int(round(t0 * fps)))
        f1 = max(f0 + 1, min(env.size, int(round(t1 * fps))))
        return float(np.sqrt(np.mean(env[f0:f1] ** 2))) if f0 < env.size else 0.0

    thresh = p92 * 0.24
    if win(start, start + 1.5 * beat) < thresh * 0.85:
        return none
    beat_lv = [win(start - (4 - k) * beat, start - (3 - k) * beat) for k in range(4)]
    if beat_lv[0] >= thresh * 1.15:
        return none
    for k in (1, 2, 3):
        if beat_lv[k] >= thresh:
            early = 4 - k
            return {"has_pickup": True, "beat_snapped_sec": round(max(0.0, start - early * beat), 3),
                    "bar_snapped_sec": round(max(0.0, start - bar), 3), "pickup_beats_early": early}
    return none


# ----------------------------------------------------------------------------- 14-class sections

def enrich(base: List[Dict[str, Any]], fluid: Dict[str, Any], feat: Dict[str, Any], P: Dict[str, Any]) -> List[Dict[str, Any]]:
    bpm = float(feat["bpm"])
    bar_dur = 4.0 * 60.0 / max(bpm, 60.0)
    duration = float(feat["duration_sec"])
    ks_list = fluid.get("key_segments") or []
    env = np.asarray(feat["vocal_env"], dtype=np.float32)
    fps = float(feat["vocal_fps"])
    gate = min(1.0, feat["vocal_p95"] / P["voc_ref"]) if P.get("voc_ref") else 1.0
    env = env * gate
    p92 = float(np.percentile(env, 92)) if env.size else 0.0
    ms, me = float(feat["music_start"]), float(feat["music_end"])

    def key_at(t: float) -> str:
        for ks in ks_list:
            if ks["start_sec"] <= t <= ks["end_sec"] + 0.05:
                return ks["camelot_key"]
        return fluid.get("camelot_key", "8A")

    out: List[Dict[str, Any]] = []
    if ms >= 1.2:
        out.append({"seq": 0, "label": "Trim", "base_label": "Trim", "kind": "trim", "start_sec": 0.0, "end_sec": ms,
                    "bars": max(1, int(round(ms / max(bar_dur, 0.5)))), "energy_score": 1.0, "vocal_pct": 0.0,
                    "has_vocals": False, "camelot_key": key_at(0.5 * ms), "has_vocal_pickup": False, "vocal_lead_in_beat_sec": 0.0})
    dc = vc = bc = cc = 0
    n = len(base)
    for idx, seg in enumerate(base):
        s0 = max(ms if idx == 0 else 0.0, float(seg["start_sec"]))
        s1 = min(me if idx == n - 1 else duration, float(seg["end_sec"]))
        if s1 <= s0 + 0.4:
            continue
        raw_k = seg["kind"]
        voc = float(seg["vocal_pct"])
        e = float(seg["energy_score"])
        bounce = float(seg["bass_bounce"])
        bars = int(seg["bars"])
        has_v = voc >= P["has_vocals_pct"]
        nk = base[idx + 1]["kind"] if idx + 1 < n else ""
        pk = base[idx - 1]["kind"] if idx > 0 else ""
        if idx == 0 and s0 < max(25.0, 12.0 * bar_dur) and raw_k in ("intro", "groove", "breakdown") and not has_v:
            kind, lbl = "intro", "Intro"
        elif idx == n - 1 and (raw_k == "outro" or (not has_v and e <= 6.8)):
            kind, lbl = "outro", "Outro"
        elif raw_k == "build":
            bc += 1
            kind, lbl = "buildup", f"Buildup {bc}"
        elif raw_k == "drop":
            if has_v and voc >= 46.0 and bounce < 52.0:
                cc += 1
                kind, lbl = "chorus", f"Chorus {cc}"
            else:
                dc += 1
                kind, lbl = "drop", f"Drop {dc}" + (" (Vocal)" if has_v else "")
        elif raw_k == "vocal" or has_v:
            if nk in ("build", "drop") and bars <= 8 and e >= 5.5:
                kind, lbl = "pre_chorus", "Pre-Chorus"
            elif pk == "drop" and idx > n * 0.62 and bars <= 8:
                kind, lbl = "bridge", "Bridge"
            else:
                vc += 1
                kind, lbl = "verse", f"Verse {vc}"
        elif raw_k == "breakdown":
            kind, lbl = ("break", "Break") if bars <= 4 else ("breakdown", "Breakdown")
        else:
            kind, lbl = ("groove", "Groove") if bounce >= 45.0 else ("instrumental", "Instrumental")
        ck = key_at(0.5 * (s0 + s1))
        pu = vocal_lead_in(env, fps, p92, s0, bpm) if has_v else \
            {"has_pickup": False, "beat_snapped_sec": round(s0, 3), "bar_snapped_sec": round(s0, 3), "pickup_beats_early": 0}
        out.append({
            "seq": len(out), "label": f"{lbl} [{ck}]" if fluid.get("has_key_change") else lbl, "base_label": lbl, "kind": kind,
            "start_sec": round(s0, 3), "end_sec": round(s1, 3), "bars": bars, "energy_score": e, "bass_bounce": bounce,
            "vocal_pct": round(voc, 1), "has_vocals": has_v, "camelot_key": ck,
            "vocal_lead_in_beat_sec": pu["beat_snapped_sec"], "vocal_lead_in_bar_sec": pu["bar_snapped_sec"],
            "has_vocal_pickup": pu["has_pickup"], "pickup_beats_early": pu["pickup_beats_early"],
        })
    if duration - me >= 1.5:
        out.append({"seq": len(out), "label": "Trim", "base_label": "Trim", "kind": "trim", "start_sec": me, "end_sec": round(duration, 3),
                    "bars": max(1, int(round((duration - me) / max(bar_dur, 0.5)))), "energy_score": 1.0, "vocal_pct": 0.0,
                    "has_vocals": False, "camelot_key": key_at(me), "has_vocal_pickup": False, "vocal_lead_in_beat_sec": me})
    return out


# ----------------------------------------------------------------------------- auto cues A-H

def auto_cues(sections: List[Dict[str, Any]], fluid: Dict[str, Any], bpm: float, downbeat: float, duration: float,
              preset: str = "club", custom_rules: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """generate_magic_cue_points port. Presets: club (A..H club layout), mix_points, vocals, or custom rules."""
    bar_dur = 4.0 * 60.0 / max(bpm, 60.0)
    musical = [s for s in sections if s["kind"] != "trim"]
    if not musical:
        return []
    has_mod = bool(fluid.get("has_key_change"))
    cues: List[Dict[str, Any]] = []
    used: List[float] = []

    def emit(name: str, kind: str, t: float, min_gap: float = 2.2) -> bool:
        tc = round(max(0.0, min(duration - 0.4, float(t))), 3)
        if len(cues) >= 8 or any(abs(tc - u) < min_gap for u in used):
            return False
        col = SECTION_COLORS.get(kind, SECTION_COLORS["intro"])
        cues.append({"slot": len(cues), "name": name, "kind": kind, "time_sec": tc, "color_hex": col["hex"],
                     "r": col["r"], "g": col["g"], "b": col["b"]})
        used.append(tc)
        return True

    if custom_rules:
        for rule in custom_rules:
            matches = [s for s in musical if s["kind"] == rule.get("section_kind", "drop")]
            if matches:
                occ = int(rule.get("occurrence", 0))
                pick = matches[occ] if -len(matches) <= occ < len(matches) else matches[-1]
                t = pick.get("vocal_lead_in_beat_sec", pick["start_sec"]) if rule.get("vocal_lead_in") else pick["start_sec"]
                emit(rule.get("label") or pick["base_label"], pick["kind"], t + int(rule.get("bar_offset", 0)) * bar_dur)
        if cues:
            return cues

    first = musical[0]
    mix_in = max(downbeat, first["start_sec"])
    if preset == "vocals":
        emit(f"Mix In [{first['camelot_key']}]" if has_mod else "Mix In", "intro", mix_in)
        for vs in [s for s in musical if s.get("has_vocals")][:6]:
            emit(f"{vs['base_label']} (Pickup)" if vs.get("has_vocal_pickup") else vs["base_label"], vs["kind"],
                 vs.get("vocal_lead_in_beat_sec", vs["start_sec"]))
        emit("Mix Out", "outro", musical[-1]["start_sec"])
        return cues

    dcs = [s for s in musical if s["kind"] in ("drop", "chorus")]
    tail = [s for s in musical if s["start_sec"] >= duration * 0.66 and (s["kind"] in ("outro", "groove", "instrumental") or not s.get("has_vocals"))]
    if tail:
        mo_t, mo_k = tail[0]["start_sec"], tail[0]["camelot_key"]
    elif dcs:
        mo_t, mo_k = min(dcs[-1]["end_sec"], dcs[-1]["start_sec"] + 16.0 * bar_dur), dcs[-1]["camelot_key"]
    else:
        mo_t, mo_k = musical[-1]["start_sec"], musical[-1]["camelot_key"]

    if preset == "mix_points":
        emit(f"Mix In [{first['camelot_key']}]", "intro", mix_in)
        if dcs:
            d1 = dcs[0]
            emit("Drop 1 -16b", "buildup", max(mix_in + 4.0, d1["start_sec"] - 16.0 * bar_dur))
            emit("Drop 1 -8b", "buildup", max(mix_in + 4.0, d1["start_sec"] - 8.0 * bar_dur))
            emit(f"1st Drop [{d1['camelot_key']}]", "drop", d1["start_sec"])
        if len(dcs) >= 2:
            d2 = dcs[1]
            emit("Drop 2 -8b", "buildup", d2["start_sec"] - 8.0 * bar_dur)
            emit(f"2nd Drop [{d2['camelot_key']}]", "drop", d2["start_sec"])
        emit("Mix Out -8b", "groove", max(0.0, mo_t - 8.0 * bar_dur))
        emit(f"Mix Out [{mo_k}]", "outro", mo_t)
        return cues

    # club: A Mix In, B 1st vocal (pickup-protected), C/D buildup + drop 1, E breakdown/2nd vocal, F/G buildup + drop 2, H Mix Out
    emit(f"Mix In [{first['camelot_key']}]" if has_mod else "Mix In", "intro", mix_in)
    vocs = [s for s in musical if s.get("has_vocals") and s["start_sec"] > mix_in + 2.5]
    if vocs:
        v1 = vocs[0]
        emit("1st Vocal (Pickup)" if v1.get("has_vocal_pickup") else f"1st Vocal ({v1['base_label']})", "verse",
             v1.get("vocal_lead_in_beat_sec", v1["start_sec"]))
    elif first["bars"] >= 16:
        emit("Intro +8b", "groove", mix_in + 8.0 * bar_dur)
    builds = [s for s in musical if s["kind"] == "buildup"]
    if dcs:
        d1 = dcs[0]
        c1 = [b for b in builds if d1["start_sec"] - 20.0 * bar_dur <= b["start_sec"] < d1["start_sec"] - 1.5]
        emit("Buildup 1", "buildup", c1[-1]["start_sec"] if c1 else max(mix_in + 4.0 * bar_dur, d1["start_sec"] - 8.0 * bar_dur))
        emit(f"1st Drop [{d1['camelot_key']}]" if has_mod else d1["base_label"], d1["kind"], d1["start_sec"])
    after = dcs[0]["end_sec"] - 0.5 if dcs else duration * 0.35
    mids = [s for s in musical if s["start_sec"] >= after and s["kind"] in ("breakdown", "break", "verse", "bridge")]
    if mids:
        mb = mids[0]
        emit(f"{mb['base_label']} (Pickup)" if mb.get("has_vocal_pickup") else mb["base_label"], mb["kind"],
             mb.get("vocal_lead_in_beat_sec", mb["start_sec"]) if mb.get("has_vocals") else mb["start_sec"])
    if len(dcs) >= 2:
        d2 = dcs[1] if len(dcs) == 2 else dcs[-1]
        c2 = [b for b in builds if after <= b["start_sec"] < d2["start_sec"] - 1.5]
        emit("Buildup 2", "buildup", c2[-1]["start_sec"] if c2 else max(after + 2.0, d2["start_sec"] - 8.0 * bar_dur))
        emit(f"2nd Drop [{d2['camelot_key']}]" if has_mod else d2["base_label"], d2["kind"], d2["start_sec"])
    emit(f"Mix Out [{mo_k}]" if has_mod else "Mix Out", "outro", mo_t)
    cues.sort(key=lambda c: c["time_sec"])
    for i, c in enumerate(cues):
        c["slot"] = i
    return cues


# ----------------------------------------------------------------------------- entry point

def analyze(feat: Dict[str, Any], params: Optional[Dict[str, Any]] = None, preset: str = "club") -> Dict[str, Any]:
    P = {**DEFAULT_PARAMS, **(params or {})}
    base = _base_sections(feat, P)
    fluid = feat["fluid"]
    sections = enrich(base["segments"], fluid, feat, P)
    cues = auto_cues(sections, fluid, float(feat["bpm"]), float(feat["downbeat_sec"]), float(feat["duration_sec"]), preset)
    return {"energy": base["energy"], "raw_club_power": base["raw_club_power"], "scores": base["scores"],
            "sections": sections, "cues": cues}
