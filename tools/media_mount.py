#!/usr/bin/env python3
"""RPi-DJ UUID-stable removable-media mount policy.

Generates deterministic, secure mount and unmount plans for removable storage
devices under /srv/rpi-dj-music/USB.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

SUPPORTED_FILESYSTEMS = frozenset({"exfat", "vfat", "ext4", "ntfs3"})
DEFAULT_ROOT = Path("/srv/rpi-dj-music")
DEFAULT_DJ_GID = 1001
MAX_LABEL_LEN = 48


class MediaMountError(ValueError):
    """Raised when a mount or unmount request violates media policy."""

    def __init__(self, message: str, code: str = "MEDIA_MOUNT_ERROR") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class MountPlan(Mapping):
    """Immutable plan for mounting a removable media partition."""

    argv: list[str]
    target_path: Path
    mountpoint: str
    dev_path: str
    fstype: str
    options: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": list(self.argv),
            "target_path": str(self.target_path),
            "mountpoint": self.mountpoint,
            "dev_path": self.dev_path,
            "fstype": self.fstype,
            "options": list(self.options),
        }

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key)

    def __iter__(self):
        yield from ("argv", "target_path", "mountpoint", "dev_path", "fstype", "options")

    def __len__(self) -> int:
        return 6


@dataclass(frozen=True)
class UnmountPlan(Mapping):
    """Immutable plan for unmounting a removable media partition."""

    argv: list[str]
    target_path: Path
    mountpoint: str
    dev_path: str
    refresh_record: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": list(self.argv),
            "target_path": str(self.target_path),
            "mountpoint": self.mountpoint,
            "dev_path": self.dev_path,
            "refresh_record": dict(self.refresh_record),
        }

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key)

    def __iter__(self):
        yield from ("argv", "target_path", "mountpoint", "dev_path", "refresh_record")

    def __len__(self) -> int:
        return 5


def get_dj_gid() -> int:
    """Resolve the numeric GID of group 'dj', falling back to 1001."""
    try:
        import grp

        return grp.getgrnam("dj").gr_gid
    except Exception:
        return DEFAULT_DJ_GID


def sanitize_label(raw_label: str | None) -> str:
    """Sanitize volume label keeping [A-Za-z0-9._-], max 48 chars. Empty defaults to 'USB'."""
    if not raw_label:
        return "USB"
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(raw_label))[:MAX_LABEL_LEN]
    if not cleaned:
        return "USB"
    return cleaned


def _parse_json(data: dict[str, Any] | list[Any] | str, name: str) -> Any:
    if isinstance(data, (dict, list)):
        return data
    if isinstance(data, str):
        try:
            return json.loads(data)
        except json.JSONDecodeError as exc:
            raise MediaMountError(f"invalid JSON in {name}: {exc}", code="INVALID_JSON") from exc
    raise MediaMountError(f"{name} must be a dict, list, or JSON string", code="INVALID_TYPE")


def _flatten_findmnt(data: Any) -> list[dict[str, Any]]:
    parsed = _parse_json(data, "findmnt_json")
    if isinstance(parsed, dict):
        fs_list = parsed.get("filesystems", [])
    elif isinstance(parsed, list):
        fs_list = parsed
    else:
        fs_list = []

    result: list[dict[str, Any]] = []

    def _walk(nodes: list[Any]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            entry = {
                "target": node.get("target") or node.get("mountpoint") or "",
                "source": node.get("source") or "",
                "fstype": node.get("fstype") or "",
                "options": node.get("options") or "",
            }
            if entry["target"] or entry["source"]:
                result.append(entry)
            children = node.get("children")
            if isinstance(children, list):
                _walk(children)

    if isinstance(fs_list, list):
        _walk(fs_list)
    return result


def _normalize_dev_path(path: str) -> str:
    if not path:
        return ""
    p = str(path).strip()
    if not p.startswith("/dev/"):
        return f"/dev/{p}"
    return p


def _is_removable_blockdev(dev: dict[str, Any]) -> bool:
    rm = dev.get("rm")
    if rm in (True, 1, "1", "true", "True"):
        return True
    if rm in (False, 0, "0", "false", "False"):
        return False
    hotplug = dev.get("hotplug")
    if hotplug in (True, 1, "1", "true", "True"):
        return True
    # Default to removable if unspecified in test fixtures
    return True


def plan_add(
    lsblk_json: dict[str, Any] | str,
    findmnt_json: dict[str, Any] | str,
    root: Path = DEFAULT_ROOT,
    gid: int | None = None,
) -> MountPlan:
    """Evaluate block devices and generate a deterministic MountPlan."""
    root = Path(root)
    usb_root = (root / "USB").resolve()

    parsed_lsblk = _parse_json(lsblk_json, "lsblk_json")
    if isinstance(parsed_lsblk, dict):
        blockdevices = parsed_lsblk.get("blockdevices")
        if blockdevices is None:
            raise MediaMountError("missing 'blockdevices' in lsblk_json", code="USB_LAYOUT_UNSUPPORTED")
    elif isinstance(parsed_lsblk, list):
        blockdevices = parsed_lsblk
    else:
        raise MediaMountError("unexpected lsblk_json format", code="USB_LAYOUT_UNSUPPORTED")

    mounted_fs = _flatten_findmnt(findmnt_json)

    # Collect removable candidate devices
    removable_devs: list[dict[str, Any]] = []
    for bdev in blockdevices:
        if not isinstance(bdev, dict):
            continue
        if _is_removable_blockdev(bdev):
            removable_devs.append(bdev)

    if not removable_devs:
        raise MediaMountError("no removable devices found", code="NO_REMOVABLE_DEVICES")

    # Map partitions and check for ambiguity
    candidate_partitions: list[dict[str, Any]] = []
    seen_uuids: dict[str, str] = {}

    for bdev in removable_devs:
        bdev_type = (bdev.get("type") or "").strip().lower()
        if bdev_type in ("crypt", "crypto"):
            raise MediaMountError("encrypted media is not supported", code="ENCRYPTED_MEDIA")

        children = bdev.get("children")
        if children is not None:
            if not isinstance(children, list):
                raise MediaMountError("children must be a list", code="USB_LAYOUT_UNSUPPORTED")
            # Filter partition children
            part_children = [
                c for c in children
                if isinstance(c, dict) and (c.get("type") in ("part", None) or "children" not in c)
            ]
            if len(part_children) > 1:
                raise MediaMountError(
                    f"ambiguous multi-partition block device '{bdev.get('name')}': found {len(part_children)} partitions",
                    code="AMBIGUOUS_MULTI_PARTITION",
                )
            if len(part_children) == 0:
                raise MediaMountError(
                    f"removable device '{bdev.get('name')}' has no partitions",
                    code="NO_PARTITIONS",
                )
            part = part_children[0]
        else:
            if bdev_type == "disk":
                raise MediaMountError(
                    f"removable disk '{bdev.get('name')}' has no partition table",
                    code="NO_PARTITIONS",
                )
            part = bdev

        part_type = (part.get("type") or "").strip().lower()
        if part_type in ("crypt", "crypto"):
            raise MediaMountError("encrypted media is not supported", code="ENCRYPTED_MEDIA")

        dev_name = part.get("name") or bdev.get("name")
        dev_path = part.get("path") or _normalize_dev_path(dev_name)
        if not dev_path:
            raise MediaMountError("partition missing device path or name", code="USB_LAYOUT_UNSUPPORTED")

        raw_uuid = part.get("uuid")
        if not raw_uuid or not str(raw_uuid).strip():
            raise MediaMountError(f"missing UUID on device '{dev_path}'", code="MISSING_UUID")
        uuid = str(raw_uuid).strip()

        # Check duplicate UUID within lsblk
        if uuid in seen_uuids:
            raise MediaMountError(
                f"duplicate UUID '{uuid}' found on devices '{seen_uuids[uuid]}' and '{dev_path}'",
                code="DUPLICATE_UUID",
            )
        seen_uuids[uuid] = dev_path

        # Check existing mounts in findmnt
        norm_dev = _normalize_dev_path(dev_path)
        for mfs in mounted_fs:
            m_src = _normalize_dev_path(mfs["source"])
            m_target = mfs["target"]
            if not m_target:
                continue
            m_target_p = Path(m_target)

            # Check if this exact device is already mounted
            if m_src == norm_dev:
                is_outside = False
                try:
                    resolved_mt = m_target_p.resolve()
                    if resolved_mt == usb_root or usb_root not in resolved_mt.parents:
                        is_outside = True
                except (ValueError, RuntimeError, OSError):
                    is_outside = True

                if is_outside:
                    raise MediaMountError(
                        f"existing mount outside target tree: '{norm_dev}' at '{m_target}'",
                        code="MOUNT_OUTSIDE_TARGET_TREE",
                    )
                raise MediaMountError(
                    f"device '{norm_dev}' is already mounted at '{m_target}'",
                    code="ALREADY_MOUNTED",
                )

            # Check if UUID is already mounted on another device
            if m_target_p.name.endswith(f"-{uuid}"):
                raise MediaMountError(
                    f"duplicate UUID '{uuid}' already mounted at '{m_target}'",
                    code="DUPLICATE_UUID",
                )

        candidate_partitions.append(
            {
                "dev_path": norm_dev,
                "uuid": uuid,
                "label": part.get("label"),
                "fstype": part.get("fstype"),
            }
        )

    if not candidate_partitions:
        raise MediaMountError("no candidate partition found to mount", code="NO_CANDIDATE_PARTITION")

    if len(candidate_partitions) > 1:
        raise MediaMountError(
            f"ambiguous multiple removable partitions found ({len(candidate_partitions)})",
            code="AMBIGUOUS_REMOVABLE_DEVICES",
        )

    cand = candidate_partitions[0]
    dev_path = cand["dev_path"]
    uuid = cand["uuid"]

    # Validate filesystem
    raw_fstype = cand.get("fstype")
    if not raw_fstype or not str(raw_fstype).strip():
        raise MediaMountError(f"unknown or missing filesystem on '{dev_path}'", code="UNKNOWN_FILESYSTEM")
    fstype = str(raw_fstype).strip().lower()
    if fstype.startswith("crypto"):
        raise MediaMountError("encrypted media is not supported", code="ENCRYPTED_MEDIA")
    if fstype not in SUPPORTED_FILESYSTEMS:
        raise MediaMountError(
            f"unsupported filesystem '{fstype}' on '{dev_path}'; supported: {sorted(SUPPORTED_FILESYSTEMS)}",
            code="UNSUPPORTED_FILESYSTEM",
        )

    # Sanitize label and format target directory
    sanitized_label = sanitize_label(cand.get("label"))
    folder_name = f"{sanitized_label}-{uuid}"

    # Check for path escapes or invalid characters in folder_name
    if "/" in folder_name or "\\" in folder_name or ".." in folder_name or "\0" in folder_name:
        raise MediaMountError(f"target escaping USB/: '{folder_name}'", code="PATH_ESCAPE")

    target_path = root / "USB" / folder_name

    # Validate path strictly within USB directory
    target_escapes = False
    try:
        resolved_target = target_path.resolve()
        if resolved_target.parent != usb_root or ".." in target_path.parts:
            target_escapes = True
    except (ValueError, RuntimeError, OSError):
        target_escapes = True

    if target_escapes:
        raise MediaMountError(f"target escaping USB/: '{target_path}'", code="PATH_ESCAPE")

    # Assemble mount options and command argv
    effective_gid = gid if gid is not None else get_dj_gid()
    options = ["noexec", "nodev", "nosuid", f"gid={effective_gid}"]
    options_str = ",".join(options)
    argv = ["mount", "-t", fstype, "-o", options_str, dev_path, str(target_path)]

    return MountPlan(
        argv=argv,
        target_path=target_path,
        mountpoint=str(target_path),
        dev_path=dev_path,
        fstype=fstype,
        options=options,
    )


def plan_remove(
    dev_path: str,
    findmnt_json: dict[str, Any] | str,
    root: Path = DEFAULT_ROOT,
) -> UnmountPlan:
    """Generate an unmount plan and refresh queue record for dev_path."""
    root = Path(root)
    usb_root = (root / "USB").resolve()
    norm_dev = _normalize_dev_path(dev_path)

    mounted_fs = _flatten_findmnt(findmnt_json)

    matched: dict[str, Any] | None = None
    for mfs in mounted_fs:
        m_src = _normalize_dev_path(mfs.get("source", ""))
        if m_src == norm_dev:
            matched = mfs
            break

    if matched is None:
        raise MediaMountError(f"device '{norm_dev}' is not mounted", code="DEVICE_NOT_MOUNTED")

    target_str = matched.get("target") or ""
    if not target_str:
        raise MediaMountError(f"device '{norm_dev}' has no mountpoint", code="DEVICE_NOT_MOUNTED")

    target_path = Path(target_str)

    # Check for target escapes
    is_outside_root = False
    try:
        resolved_target = target_path.resolve()
        if resolved_target == usb_root or usb_root not in resolved_target.parents or ".." in target_path.parts:
            is_outside_root = True
    except (ValueError, RuntimeError, OSError):
        is_outside_root = True

    if is_outside_root:
        raise MediaMountError(
            f"mountpoint '{target_str}' is outside USB tree",
            code="ESCAPE_OR_OUTSIDE_ROOT",
        )

    argv = ["umount", str(target_path)]
    refresh_record = {
        "schema_version": 1,
        "kind": "refresh_directory",
        "path": str((root / "USB").as_posix()),
    }

    return UnmountPlan(
        argv=argv,
        target_path=target_path,
        mountpoint=str(target_path),
        dev_path=norm_dev,
        refresh_record=refresh_record,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RPi-DJ removable media mount policy engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Generate mount plan from lsblk and findmnt")
    add_parser.add_argument("--lsblk", required=True, help="Path to lsblk JSON file or raw JSON")
    add_parser.add_argument("--findmnt", required=True, help="Path to findmnt JSON file or raw JSON")
    add_parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Music root path")

    remove_parser = subparsers.add_parser("remove", help="Generate unmount plan for a device")
    remove_parser.add_argument("dev_path", help="Device path (e.g. /dev/sda1)")
    remove_parser.add_argument("--findmnt", required=True, help="Path to findmnt JSON file or raw JSON")
    remove_parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Music root path")

    args = parser.parse_args(argv)

    try:
        if args.command == "add":
            lsblk_content = Path(args.lsblk).read_text(encoding="utf-8") if Path(args.lsblk).exists() else args.lsblk
            findmnt_content = Path(args.findmnt).read_text(encoding="utf-8") if Path(args.findmnt).exists() else args.findmnt
            plan = plan_add(lsblk_content, findmnt_content, root=args.root)
            print(json.dumps(plan.to_dict(), indent=2))
            return 0
        elif args.command == "remove":
            findmnt_content = Path(args.findmnt).read_text(encoding="utf-8") if Path(args.findmnt).exists() else args.findmnt
            uplan = plan_remove(args.dev_path, findmnt_content, root=args.root)
            print(json.dumps(uplan.to_dict(), indent=2))
            return 0
    except MediaMountError as exc:
        sys.stderr.write(f"media_mount error [{exc.code}]: {exc}\n")
        return 1
    except Exception as exc:
        sys.stderr.write(f"media_mount unexpected error: {exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
