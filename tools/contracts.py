#!/usr/bin/env python3
"""Strict artifact helpers for RPi-DJ evidence and locks.

This module has no hardware side effects.  It deliberately rejects malformed
or ambiguous evidence before a platform tool can act on it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from typing import Any, Iterable


MAX_JSON_BYTES = 4 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REASON_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


class ContractError(ValueError):
    """Raised when an artifact does not meet its immutable contract."""


def _reject_constant(value: str) -> None:
    raise ContractError(f"non-finite JSON constant is forbidden: {value}")


def _duplicate_key(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _require_regular_file(path: Path) -> None:
    try:
        mode = path.lstat().st_mode
    except OSError as exc:
        raise ContractError(f"cannot stat {path}: {exc}") from exc
    if stat.S_ISLNK(mode):
        raise ContractError(f"symlink is forbidden: {path}")
    if not stat.S_ISREG(mode):
        raise ContractError(f"not a regular file: {path}")


def read_json(path: str | os.PathLike[str]) -> Any:
    """Read bounded JSON with duplicate keys and NaN rejected."""
    source = Path(path)
    _require_regular_file(source)
    size = source.stat().st_size
    if size > MAX_JSON_BYTES:
        raise ContractError(f"JSON exceeds {MAX_JSON_BYTES} bytes: {source}")
    try:
        raw = source.read_bytes()
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_duplicate_key,
            parse_constant=_reject_constant,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"invalid JSON {source}: {exc}") from exc


def sha256_file(path: str | os.PathLike[str]) -> str:
    source = Path(path)
    _require_regular_file(source)
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(obj: Any) -> str:
    try:
        encoded = json.dumps(
            obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractError(f"object cannot be canonicalized: {exc}") from exc
    return hashlib.sha256(encoded).hexdigest()


def _schema_for(kind: str, schema_path: str | os.PathLike[str]) -> dict[str, Any]:
    schema = read_json(schema_path)
    if not isinstance(schema, dict):
        raise ContractError("schema root must be an object")
    definitions = schema.get("$defs")
    if not isinstance(definitions, dict) or kind not in definitions:
        raise ContractError(f"unknown contract kind: {kind}")
    return schema


def _jsonschema_validate(schema: dict[str, Any], kind: str, obj: Any) -> list[str]:
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise ContractError("python3-jsonschema is required for contract validation") from exc
    selected = {"$ref": f"#/$defs/{kind}", "$defs": schema["$defs"]}
    validator = Draft202012Validator(selected, format_checker=FormatChecker())
    return sorted(error.message for error in validator.iter_errors(obj))


def _semantic_errors(kind: str, obj: Any) -> list[str]:
    if not isinstance(obj, dict):
        return ["artifact root must be an object"]
    errors: list[str] = []
    status = obj.get("status")
    reasons = obj.get("reason_codes")
    if status == "pass" and reasons != []:
        errors.append("passing artifacts must have no reason codes")
    if status in {"fail", "blocked"} and (not isinstance(reasons, list) or not reasons):
        errors.append("failed/blocked artifacts require at least one reason code")
    if isinstance(reasons, list) and len(reasons) != len(set(reasons)):
        errors.append("reason codes must be unique")
    if kind.endswith("-lock") and status in {"fail", "blocked"} and obj.get("data") is not None:
        errors.append("failed/blocked locks must have null data")
    if kind in {"route-lock", "profile-lock"} and status == "pass":
        data = obj.get("data", {})
        if kind == "route-lock":
            main, cue = data.get("main"), data.get("cue")
            if isinstance(main, list) and isinstance(cue, list) and set(main) & set(cue):
                errors.append("main and cue channel pairs must be disjoint")
    return errors


def validate(kind: str, obj: Any, schema_path: str | os.PathLike[str]) -> None:
    """Validate structure plus cross-field status rules; return ``None`` on success."""
    schema = _schema_for(kind, schema_path)
    errors = _jsonschema_validate(schema, kind, obj)
    errors.extend(_semantic_errors(kind, obj))
    if errors:
        raise ContractError("; ".join(errors))


def _resolve_under(path_text: str, roots: Iterable[Path]) -> Path:
    candidate = Path(path_text)
    if not candidate.is_absolute():
        raise ContractError(f"artifact path is not absolute: {path_text}")
    resolved = candidate.resolve(strict=False)
    allowed = [root.resolve(strict=False) for root in roots]
    if not any(resolved == root or root in resolved.parents for root in allowed):
        raise ContractError(f"artifact escapes allowed roots: {path_text}")
    return resolved


def verify_artifact_files(obj: Any, allowed_root: str | os.PathLike[str]) -> None:
    if not isinstance(obj, dict):
        raise ContractError("artifact root must be object")
    roots = [Path(allowed_root)]
    artifacts = obj.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise ContractError("artifacts must be a list")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ContractError("artifact entry must be object")
        path = _resolve_under(str(artifact.get("path", "")), roots)
        _require_regular_file(path)
        if not SHA256_RE.fullmatch(str(artifact.get("sha256", ""))):
            raise ContractError(f"artifact SHA malformed: {path}")
        if sha256_file(path) != artifact["sha256"]:
            raise ContractError(f"artifact SHA mismatch: {path}")
        if path.stat().st_size != artifact.get("bytes"):
            raise ContractError(f"artifact byte count mismatch: {path}")


def write_json_atomic(path: str | os.PathLike[str], obj: Any) -> None:
    destination = Path(path)
    if destination.exists() and destination.is_symlink():
        raise ContractError(f"destination symlink is forbidden: {destination}")
    parent = destination.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ContractError(f"unsafe destination parent: {parent}")
    encoded = (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False) + "\n").encode("utf-8")
    descriptor = -1
    temporary = None
    try:
        descriptor, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=parent)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb", closefd=True) as handle:
            descriptor = -1
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        temporary = None
        directory_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        raise ContractError(f"atomic write failed: {exc}") from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    command = parser.add_subparsers(dest="command", required=True)
    validate_parser = command.add_parser("validate")
    validate_parser.add_argument("kind")
    validate_parser.add_argument("file")
    validate_parser.add_argument("--schema", required=True)
    validate_parser.add_argument("--verify-files", action="store_true")
    validate_parser.add_argument("--allowed-root")
    args = parser.parse_args(argv)
    try:
        obj = read_json(args.file)
        validate(args.kind, obj, args.schema)
        if args.verify_files:
            if not args.allowed_root:
                raise ContractError("--verify-files requires --allowed-root")
            verify_artifact_files(obj, args.allowed_root)
        status = obj.get("status", "pass") if isinstance(obj, dict) else "pass"
        output = {"valid": True, "status": status, "errors": []}
        print(json.dumps(output, separators=(",", ":")))
        return {"pass": 0, "blocked": 3, "fail": 4}.get(status, 0)
    except ContractError as exc:
        print(json.dumps({"valid": False, "status": "invalid", "errors": [str(exc)]}, separators=(",", ":")))
        return 2
    except Exception as exc:  # pragma: no cover - final process boundary
        print(json.dumps({"valid": False, "status": "internal", "errors": [str(exc)]}, separators=(",", ":")))
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
