#!/usr/bin/env python3
"""Deterministic Project Brain local-evidence chain-of-custody helpers."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "PB_EVIDENCE_CUSTODY_MANIFEST_V1"
ARTIFACT_SCHEMA = "PB_EVIDENCE_CUSTODY_ARTIFACT_V1"


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_segment(value: str) -> str:
    value = value.strip().replace("\\", "__").replace("/", "__")
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value)
    return value or "unnamed"


def default_evidence_dir(
    *,
    repo: Path,
    branch: str,
    expected_commit: str,
) -> Path:
    """Return the deterministic local evidence directory for one exact-head job."""
    return (
        repo.resolve().parent
        / "project-brain-local-evidence"
        / "jobs"
        / _safe_segment(branch)
        / _safe_segment(expected_commit)
    )


def _artifact_schema(path: Path) -> str | None:
    if path.suffix.lower() != ".json":
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, dict):
        return None
    direct = value.get("schema")
    if isinstance(direct, str) and direct:
        return direct
    for key in ("receipt", "evaluation", "bundle"):
        nested = value.get(key)
        if isinstance(nested, dict):
            nested_schema = nested.get("schema")
            if isinstance(nested_schema, str) and nested_schema:
                return nested_schema
    return None


def build_custody_manifest(
    *,
    evidence_dir: Path,
    repository_full_name: str,
    branch: str,
    expected_commit: str,
    profile: str,
    required_level: str,
    producer: str = "tools/pb_local_foreman.py",
) -> dict[str, Any]:
    """Hash every evidence artifact in one exact-head job directory.

    The manifest never treats file presence as validation/currentness. It records
    custody/provenance only. The manifest file itself is intentionally excluded
    from its own artifact set.
    """
    root = evidence_dir.resolve()
    if not root.is_dir():
        raise ValueError("EVIDENCE_DIR_UNAVAILABLE")

    manifest_name = "PB_EVIDENCE_CUSTODY_MANIFEST.json"
    artifacts: list[dict[str, Any]] = []
    for path in sorted(
        (p for p in root.rglob("*") if p.is_file() and p.name != manifest_name),
        key=lambda p: str(p.relative_to(root)).casefold(),
    ):
        rel = str(path.relative_to(root))
        digest = _sha256(path)
        artifacts.append({
            "schema": ARTIFACT_SCHEMA,
            "artifact_id": f"sha256:{digest}",
            "relative_path": rel,
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "artifact_schema": _artifact_schema(path),
            "custody_state": "CAPTURED",
        })

    basis = {
        "repository_full_name": repository_full_name,
        "branch": branch,
        "expected_commit": expected_commit,
        "profile": profile,
        "required_level": required_level,
        "artifact_ids": [row["artifact_id"] for row in artifacts],
    }
    custody_id = "PB_EVIDENCE_CUSTODY:" + hashlib.sha256(_canonical_json(basis)).hexdigest()
    payload = {
        "schema": SCHEMA,
        "custody_id": custody_id,
        "repository_full_name": repository_full_name,
        "branch": branch,
        "expected_commit": expected_commit,
        "profile": profile,
        "required_level": required_level,
        "producer": producer,
        "evidence_dir": str(root),
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "currentness_established": False,
        "promotion_performed": False,
        "runtime_activation_performed": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
        "invariants": [
            "FILE_DISCOVERED != EVIDENCE_ACCEPTED",
            "EVIDENCE_CAPTURED != CURRENTNESS_ESTABLISHED",
            "VALIDATION_PASS != PROMOTION",
            "CUSTODY_RECORD != AUTHORITY",
            "CONTENT_IDENTITY = SHA256",
        ],
    }
    payload["manifest_sha256"] = hashlib.sha256(_canonical_json(payload)).hexdigest()
    return payload


def write_custody_manifest(
    *,
    evidence_dir: Path,
    repository_full_name: str,
    branch: str,
    expected_commit: str,
    profile: str,
    required_level: str,
) -> tuple[Path, dict[str, Any]]:
    manifest = build_custody_manifest(
        evidence_dir=evidence_dir,
        repository_full_name=repository_full_name,
        branch=branch,
        expected_commit=expected_commit,
        profile=profile,
        required_level=required_level,
    )
    path = evidence_dir.resolve() / "PB_EVIDENCE_CUSTODY_MANIFEST.json"
    path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path, manifest
