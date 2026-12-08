#!/usr/bin/env python3
"""Generate one bounded, attenuated, single-channel PCM identification tone."""
from __future__ import annotations
import argparse, hashlib, json, math, os, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from typing import Any, Callable, Mapping
import contracts
import resolve_device

RATE_DURATION = 4; FREQUENCY = 440; DBFS = -36; FADE_SECONDS = 0.020
BYTES = {"S16_LE": 2, "S24_3LE": 3, "S32_LE": 4}
class ProbeError(ValueError): pass

def _pack(value: int, fmt: str) -> bytes:
    if fmt == "S16_LE": return value.to_bytes(2, "little", signed=True)
    if fmt == "S24_3LE": return value.to_bytes(4, "little", signed=True)[:3]
    if fmt == "S32_LE": return value.to_bytes(4, "little", signed=True)
    raise ProbeError("unsupported PCM format")

def generate_pcm(caps: Mapping[str, Any], channel: int) -> bytes:
    """Return 4 seconds of interleaved PCM; only ``channel`` is nonzero."""
    rate, channels, fmt = caps.get("rate"), caps.get("channels"), caps.get("format")
    if isinstance(rate, bool) or not isinstance(rate, int) or rate < 1 or isinstance(channels, bool) or not isinstance(channels, int) or not 1 <= channels <= 32 or fmt not in BYTES or isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel < channels:
        raise ProbeError("invalid caps or channel")
    maximum = (1 << ({"S16_LE": 15, "S24_3LE": 23, "S32_LE": 31}[fmt])) - 1
    amplitude = maximum * (10 ** (DBFS / 20.0)); frames = rate * RATE_DURATION; fade = max(1, round(rate * FADE_SECONDS))
    silence = _pack(0, fmt); output = bytearray()
    for frame in range(frames):
        envelope = min(1.0, frame / fade, (frames - 1 - frame) / fade)
        sample = int(round(amplitude * envelope * math.sin(2 * math.pi * FREQUENCY * frame / rate)))
        for index in range(channels): output.extend(_pack(sample if index == channel else 0, fmt) if index == channel else silence)
    return bytes(output)

def _run(runner: Callable[..., Any], argv: list[str]) -> tuple[int, bytes, bytes]:
    try: result = runner(argv, timeout=6, max_output_bytes=1024*1024)
    except TypeError: result = runner(argv)
    if isinstance(result, tuple): code, out, err = result
    else: code, out, err = result.returncode, result.stdout, result.stderr
    return int(code), out.encode() if isinstance(out,str) else bytes(out), err.encode() if isinstance(err,str) else bytes(err)

def _runner(argv: list[str], *, timeout: int, max_output_bytes: int) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False, shell=False, close_fds=True)

def _caps(caps: Mapping[str, Any]) -> dict[str, Any]:
    if caps.get("status") != "pass" or not isinstance(caps.get("data"), dict): raise ProbeError("caps are not passing")
    data=caps["data"]
    required=("pcm","rate","format","channels","period_frames","buffer_frames","verified_open")
    if not data.get("verified_open") or any(key not in data for key in required) or data["format"] not in BYTES: raise ProbeError("malformed caps")
    return data

def probe(lock: Mapping[str, Any], caps: Mapping[str, Any], channel: int, root: str|os.PathLike[str], runner: Callable[..., Any], work_dir: Path) -> dict[str, Any]:
    try: cap = _caps(caps)
    except ProbeError as exc: return _blocked(None, "CAPS_INVALID", {"error":str(exc)})
    if isinstance(channel,bool) or not isinstance(channel,int) or not 0 <= channel < cap["channels"]: return _blocked(caps.get("identity_sha256"), "CHANNEL_INVALID", {})
    caps_identity = caps.get("identity_sha256")
    if not isinstance(caps_identity, str) or len(caps_identity) != 64:
        return _blocked(None, "CAPS_IDENTITY_INVALID", {})
    before = resolve_device.resolve(lock, root, runner)
    identity=before["identity_sha256"]
    if before["status"] != "pass": return _blocked(identity,"DEVICE_UNAVAILABLE",{})
    if identity != caps_identity: return _blocked(identity,"CAPS_DEVICE_MISMATCH",{})
    info=before["data"]; assert isinstance(info,dict)
    pcm=f"hw:{info['card_index']},{info['pcm_device']}"
    if pcm != cap["pcm"]: return _blocked(identity,"CAPS_DEVICE_MISMATCH",{})
    audio=generate_pcm(cap,channel); work_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd, name=tempfile.mkstemp(prefix="probe-",suffix=".raw",dir=work_dir); raw=Path(name)
    started=time.monotonic_ns(); code=-1; stderr=b""
    try:
        with os.fdopen(fd,"wb") as h: h.write(audio); h.flush(); os.fsync(h.fileno())
        argv=["aplay","-D",pcm,"-t","raw","-f",cap["format"],"-c",str(cap["channels"]),"-r",str(cap["rate"]),f"--period-size={cap['period_frames']}",f"--buffer-size={cap['buffer_frames']}",str(raw)]
        code,_,stderr=_run(runner,argv)
    except subprocess.TimeoutExpired: return _blocked(identity,"PROBE_TIMEOUT",{})
    except (OSError, ProbeError): return _blocked(identity,"PROBE_OPEN_FAILED",{})
    finally:
        ended=time.monotonic_ns()
        try: raw.unlink()
        except FileNotFoundError: pass
    after=resolve_device.resolve(lock,root,runner)
    if code != 0: return _blocked(identity,"PCM_BUSY" if b"busy" in stderr.lower() else "PROBE_OPEN_FAILED",{})
    if after["status"] != "pass" or contracts.canonical_sha256(after)!=contracts.canonical_sha256(before): return _blocked(identity,"DEVICE_CHANGED",{})
    data={"channel":channel,"rate":cap["rate"],"format":cap["format"],"channels":cap["channels"],"frequency_hz":440,"dbfs":-36,"duration_s":4,"started_monotonic_ns":started,"ended_monotonic_ns":ended,"child_exit":code,"device_before_sha256":contracts.canonical_sha256(before),"device_after_sha256":contracts.canonical_sha256(after)}
    return {"schema_version":1,"kind":"probe","run_id":str(uuid.uuid4()),"status":"pass","reason_codes":[],"identity_sha256":identity,"artifacts":[],"data":data}

def _blocked(identity: Any, code: str, _raw: Mapping[str,Any]) -> dict[str,Any]:
    return {"schema_version":1,"kind":"probe","run_id":str(uuid.uuid4()),"status":"blocked","reason_codes":[code],"identity_sha256":identity if isinstance(identity,str) else None,"artifacts":[],"data":None}

def main(argv: list[str]|None=None)->int:
    p=argparse.ArgumentParser(); p.add_argument("--lock",required=True); p.add_argument("--caps",required=True); p.add_argument("--channel",required=True,type=int); p.add_argument("--out-dir",required=True); p.add_argument("--schema",required=True); p.add_argument("--run-id",required=True); p.add_argument("--bench-ready",action="store_true"); p.add_argument("--root",default="/",help=argparse.SUPPRESS); a=p.parse_args(argv)
    try:
        if not a.bench_ready: raise ProbeError("--bench-ready is required")
        if str(uuid.UUID(a.run_id)) != a.run_id: raise ProbeError("run id must be canonical lowercase UUID")
        lock=contracts.read_json(a.lock); caps=contracts.read_json(a.caps)
        contracts.validate("device-lock",lock,a.schema); contracts.validate("caps",caps,a.schema)
        out=Path(a.out_dir); report=probe(lock,caps,a.channel,a.root,_runner,out); report["run_id"]=a.run_id
        contracts.validate("probe",report,a.schema); contracts.write_json_atomic(out/"probe.json",report); print(json.dumps({"status":report["status"],"reason_codes":report["reason_codes"]},separators=(",",":"))); return {"pass":0,"blocked":3,"fail":4}[report["status"]]
    except (ProbeError,contracts.ContractError,OSError,ValueError) as exc: print(json.dumps({"status":"invalid","error":str(exc)},separators=(",",":")),file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
