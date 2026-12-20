"""Isolated I1 storage-root policy candidate.

This module is a policy fixture, not a replacement control plane. It is not
wired into canonical Project Brain or the R003 release ZIP.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
from typing import Any


REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
DRIVE_RELATIVE = re.compile(r"^[A-Za-z]:[^\\/]")


class SafeRootError(ValueError):
    pass


def _reject_path_syntax(raw: str) -> None:
    if not raw or "\x00" in raw:
        raise SafeRootError("INVALID_PATH_SYNTAX")
    if raw.startswith(("\\\\", "//")):
        raise SafeRootError("UNC_PATH_NOT_ALLOWED")
    if raw.startswith(("\\\\?\\", "\\\\.\\")):
        raise SafeRootError("DEVICE_PATH_NOT_ALLOWED")
    if DRIVE_RELATIVE.match(raw):
        raise SafeRootError("DRIVE_RELATIVE_PATH_NOT_ALLOWED")
    parts = PureWindowsPath(raw).parts
    if "." in parts or ".." in parts:
        raise SafeRootError("TRAVERSAL_OR_AMBIGUOUS_COMPONENT")


def _reparse_component(path: Path) -> str | None:
    """Return the first existing reparse/symlink component, if any."""
    path = Path(path)
    if not path.is_absolute():
        return "NON_ABSOLUTE_PATH"
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            exists = current.exists() or current.is_symlink()
        except OSError:
            return f"UNREADABLE_COMPONENT:{current}"
        if not exists:
            continue
        try:
            info = os.lstat(current)
        except OSError:
            return f"UNREADABLE_COMPONENT:{current}"
        if current.is_symlink() or (getattr(info, "st_file_attributes", 0) & REPARSE_POINT):
            return str(current)
    return None


def _normalized_local_path(raw: str) -> Path:
    _reject_path_syntax(raw)
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise SafeRootError("ABSOLUTE_LOCAL_PATH_REQUIRED")
    if _reparse_component(candidate):
        raise SafeRootError("REPARSE_POINT_IN_PATH")
    normalized = candidate.resolve(strict=False)
    if _reparse_component(normalized):
        raise SafeRootError("REPARSE_POINT_IN_NORMALIZED_PATH")
    return normalized


def qualify_storage_root(
    requested: str | os.PathLike[str] | None,
    *,
    default_root: str | os.PathLike[str],
    owner_portable_ack: bool = False,
) -> dict[str, Any]:
    """Qualify a default or explicitly owner-acknowledged local root."""
    if requested is None:
        raw = os.fspath(default_root)
        root_kind = "DEFAULT_LOCAL_APP_DATA"
        owner_managed_portable = False
    else:
        raw = os.fspath(requested)
        if not owner_portable_ack:
            raise SafeRootError("EXPLICIT_PORTABLE_ROOT_REQUIRES_OWNER_ACK")
        root_kind = "OWNER_MANAGED_PORTABLE_LOCAL"
        owner_managed_portable = True
    normalized = _normalized_local_path(raw)
    if normalized.exists() and not normalized.is_dir():
        raise SafeRootError("ROOT_EXISTS_AS_NON_DIRECTORY")
    text = str(normalized)
    return {
        "status": "PASS",
        "root_kind": root_kind,
        "canonical_root": text,
        "root_digest": hashlib.sha256(text.casefold().encode("utf-8")).hexdigest(),
        "owner_managed_portable": owner_managed_portable,
        "path_policy": "LOCAL_ABSOLUTE_NO_TRAVERSAL_NO_UNC_NO_DEVICE_NO_REPARSE",
    }


def bind_storage_root(
    binding_path: str | os.PathLike[str],
    requested: str | os.PathLike[str] | None,
    *,
    default_root: str | os.PathLike[str],
    owner_portable_ack: bool = False,
    allow_change: bool = False,
) -> dict[str, Any]:
    decision = qualify_storage_root(
        requested,
        default_root=default_root,
        owner_portable_ack=owner_portable_ack,
    )
    binding = Path(binding_path)
    if binding.is_file():
        existing = json.loads(binding.read_text(encoding="utf-8"))
        if existing.get("canonical_root") != decision["canonical_root"]:
            if not (owner_portable_ack and allow_change):
                raise SafeRootError("ROOT_BINDING_CHANGE_REQUIRES_EXPLICIT_OWNER_ACK")
            decision["status"] = "REBOUND_WITH_OWNER_ACK"
        else:
            decision["status"] = "ATTACHED_TO_EXISTING_BINDING"
    binding.parent.mkdir(parents=True, exist_ok=True)
    if decision["status"] != "ATTACHED_TO_EXISTING_BINDING":
        temp = binding.with_name(binding.name + ".tmp")
        temp.write_text(json.dumps({"schema": "PB_STORAGE_ROOT_BINDING_V1", **decision}, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, binding)
    return decision


def authorize_storage_target(bound_root: str | os.PathLike[str], target: str | os.PathLike[str], *, operation: str) -> dict[str, Any]:
    """Authorize read/write/backup/restore target beneath an already bound root."""
    root = _normalized_local_path(os.fspath(bound_root))
    raw = os.fspath(target)
    if PureWindowsPath(raw).is_absolute():
        target_path = _normalized_local_path(raw)
    else:
        if ".." in PureWindowsPath(raw).parts or "." in PureWindowsPath(raw).parts:
            raise SafeRootError("TRAVERSAL_OR_AMBIGUOUS_TARGET")
        target_path = _normalized_local_path(str(root / raw))
    try:
        target_path.relative_to(root)
    except ValueError as exc:
        raise SafeRootError("TARGET_OUTSIDE_BOUND_ROOT") from exc
    return {"status": "PASS", "operation": operation, "canonical_root": str(root), "canonical_target": str(target_path)}
