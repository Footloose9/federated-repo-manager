"""Manifest-backed R008 pending-job observation.

This is a read-only successor to the R007 candidate.  It resolves the
published Epoch 024 manifest first, pins the manifest's three custody
references, and refuses stale or mismatched material rather than treating a
historical generation as a live empty queue.  It is not a scheduler, lease
manager, worker manager, or authority plane.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = "ROOT_JOB_PENDING_LIST_R008_V1"
SOURCE_KEY = "PB_RUNTIME_EPOCH_024_MANIFEST"
FRESHNESS_LIMIT_SECONDS = 3600
MANIFEST_PATH = Path(
    r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json"
)
MANIFEST_SHA256 = "0E659597483280C4437F9ECDFC32DD90BD004AF27BDDE7C137B5495D62DD5F79"
MANIFEST_REFS = {
    "brain_store": {
        "path": Path(
            r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\generations\generation-0cc2f643ac4ade7ebae1\project-brain.sqlite"
        ),
        "sha256": "A85375FCB35B0ED6CDD1A3F854065E157902854D288DF99279AB7A8C55DD4BE3",
    },
    "claim_state": {
        "path": Path(
            r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\generations\generation-0cc2f643ac4ade7ebae1\task-claims-v1.json"
        ),
        "sha256": "A4C068FA876E1E098521F28D140677D1A51A88299575039E51194309AAFAAEA5",
    },
    "scheduler_binding": {
        "path": Path(
            r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\generations\generation-0cc2f643ac4ade7ebae1\schedule-results-current-r001.json"
        ),
        "sha256": "E08E4E15E79B51B96F35B5A639F07634ED619EF1F4C33D3F015C8081D706A3F6",
    },
}
SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    SOURCE_KEY: {
        "manifest_path": MANIFEST_PATH,
        "manifest_sha256": MANIFEST_SHA256,
        "manifest_refs": MANIFEST_REFS,
        "freshness_limit_seconds": FRESHNESS_LIMIT_SECONDS,
    }
}
TERMINAL_DISPOSITIONS = {"COMPLETE", "SUPERSEDED", "CANCELLED", "FAILED", "EXPIRED"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _fail(status: str, reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": status,
        "reason": reason,
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
        **extra,
    }


def _caller_valid(caller_identity: Any) -> bool:
    return isinstance(caller_identity, dict) and all(
        isinstance(caller_identity.get(key), str) and caller_identity[key]
        for key in ("owner_id", "device_id", "session_id")
    )


def _scope_valid(scope: Any) -> bool:
    return isinstance(scope, dict) and all(
        isinstance(scope.get(key), str) and scope[key]
        for key in ("subject_id", "domain_id")
    )


def _provenance(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path.resolve()),
        "sha256": sha256_file(path),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "mtime_utc_epoch": stat.st_mtime,
        "age_seconds_at_read": max(0.0, time.time() - stat.st_mtime),
    }


def _resolve_manifest(source: dict[str, Any]) -> tuple[dict[str, Any], Path | None]:
    manifest_path = Path(source["manifest_path"])
    if not manifest_path.is_file():
        return {"status": "UNAVAILABLE", "reason": "SOURCE_MANIFEST_UNAVAILABLE"}, None
    try:
        manifest_provenance = _provenance(manifest_path)
        if manifest_provenance["sha256"] != source["manifest_sha256"]:
            return {
                "status": "UNAVAILABLE",
                "reason": "SOURCE_MANIFEST_HASH_MISMATCH",
                "manifest_provenance": manifest_provenance,
            }, None
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"status": "UNAVAILABLE", "reason": "SOURCE_MANIFEST_INVALID"}, None

    if not isinstance(manifest, dict) or manifest.get("schema") != "PB_RUNTIME_EPOCH_MANIFEST_V1":
        return {
            "status": "UNAVAILABLE",
            "reason": "SOURCE_MANIFEST_SCHEMA_UNAVAILABLE",
            "manifest_provenance": manifest_provenance,
        }, None
    if manifest.get("runtime_epoch_id") != "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024":
        return {
            "status": "UNAVAILABLE",
            "reason": "SOURCE_MANIFEST_EPOCH_UNEXPECTED",
            "manifest_provenance": manifest_provenance,
        }, None

    ref_provenance: dict[str, dict[str, Any]] = {}
    for name, expected in source["manifest_refs"].items():
        actual = manifest.get(name)
        if not isinstance(actual, dict) or actual.get("path") != str(expected["path"]):
            return {
                "status": "UNAVAILABLE",
                "reason": "SOURCE_MANIFEST_REFERENCE_MISMATCH",
                "manifest_provenance": manifest_provenance,
            }, None
        if str(actual.get("sha256", "")).upper() != expected["sha256"]:
            return {
                "status": "UNAVAILABLE",
                "reason": "SOURCE_MANIFEST_REFERENCE_HASH_MISMATCH",
                "manifest_provenance": manifest_provenance,
            }, None
        path = expected["path"]
        if not path.is_file():
            return {
                "status": "UNAVAILABLE",
                "reason": "SOURCE_REFERENCE_UNAVAILABLE",
                "manifest_provenance": manifest_provenance,
                "missing_reference": name,
            }, None
        provenance = _provenance(path)
        if provenance["sha256"] != expected["sha256"]:
            return {
                "status": "UNAVAILABLE",
                "reason": "SOURCE_REFERENCE_HASH_MISMATCH",
                "manifest_provenance": manifest_provenance,
                "reference": name,
                "source_provenance": provenance,
            }, None
        ref_provenance[name] = provenance

    evidence = {
        "runtime_epoch_id": manifest["runtime_epoch_id"],
        "epoch_status": manifest.get("epoch_status"),
        "authority_effect": manifest.get("authority_effect"),
        "control_plane_effect": manifest.get("control_plane_effect"),
        "manifest_provenance": manifest_provenance,
        "references": ref_provenance,
        "claim_binding_class": manifest["claim_state"].get("binding_class"),
        "scheduler_binding_class": manifest["scheduler_binding"].get("binding_class"),
    }
    all_provenance = [manifest_provenance, *ref_provenance.values()]
    if any(item["age_seconds_at_read"] > source["freshness_limit_seconds"] for item in all_provenance):
        return {
            "status": "UNKNOWN",
            "reason": "SOURCE_CURRENTNESS_UNPROVEN",
            "source_evidence": evidence,
            "freshness_limit_seconds": source["freshness_limit_seconds"],
        }, None

    try:
        refs = source["manifest_refs"]
        claim = json.loads(refs["claim_state"]["path"].read_text(encoding="utf-8"))
        scheduler = json.loads(refs["scheduler_binding"]["path"].read_text(encoding="utf-8"))
        if not isinstance(claim, dict) or claim.get("schema") != "HF_TASK_CLAIM_STATE_V1":
            raise ValueError("claim schema")
        if not isinstance(scheduler, list):
            raise ValueError("scheduler schema")
        uri = f"file:{refs['brain_store']['path'].resolve().as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.execute("PRAGMA query_only=ON")
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"objects", "meta"} <= tables:
            connection.close()
            raise ValueError("store schema")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, sqlite3.Error):
        return {
            "status": "UNAVAILABLE",
            "reason": "SOURCE_RUNTIME_READ_FAILED",
            "source_evidence": evidence,
        }, None
    evidence["claim_count"] = len(claim.get("tasks", []))
    evidence["scheduler_record_count"] = len(scheduler)
    return {"status": "PASS", "source_evidence": evidence}, connection


def _job_from_row(row: sqlite3.Row, payload: dict[str, Any], source_evidence: dict[str, Any]) -> dict[str, Any]:
    disposition = payload.get("disposition") or payload.get("status") or "UNKNOWN"
    return {
        "call_id": payload.get("call_id"),
        "job_id": payload.get("job_id") or row["object_id"],
        "owner": payload.get("owner"),
        "device": payload.get("device"),
        "source_generation": payload.get("source_generation"),
        "originating_operation": payload.get("originating_operation"),
        "pending_or_executing_status": disposition,
        "created_at_utc": payload.get("created_at_utc") or row["created_at_utc"],
        "last_observed_at_utc": payload.get("last_observed_at_utc") or row["updated_at_utc"],
        "result_reference": payload.get("result_reference"),
        "terminal_or_expired": disposition in TERMINAL_DISPOSITIONS,
        "currentness": "SOURCE_CURRENT_AT_READ",
        "provenance": source_evidence,
    }


def read_pending_jobs(
    *,
    source_key: str,
    caller_identity: dict[str, str] | None,
    scope: dict[str, str] | None,
    limit: int = 100,
    cursor: int = 0,
) -> dict[str, Any]:
    """Read the bounded pending list from the pinned Epoch 024 source."""
    if not _caller_valid(caller_identity):
        return _fail("NOT_AUTHORIZED", "CALLER_IDENTITY_REQUIRED")
    if not _scope_valid(scope):
        return _fail("NOT_AUTHORIZED", "SCOPE_REQUIRED")
    if source_key not in SOURCE_REGISTRY:
        return _fail("UNAVAILABLE", "SOURCE_NOT_ALLOWLISTED")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        return _fail("FAIL_CLOSED", "LIMIT_INVALID")
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0:
        return _fail("FAIL_CLOSED", "CURSOR_INVALID")

    source_status, connection = _resolve_manifest(SOURCE_REGISTRY[source_key])
    if source_status["status"] != "PASS":
        return _fail(
            source_status["status"],
            source_status["reason"],
            source_evidence=source_status.get("source_evidence"),
            freshness_limit_seconds=source_status.get("freshness_limit_seconds"),
        )
    assert connection is not None
    evidence = source_status["source_evidence"]
    try:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT object_id, subject_id, domain_id, payload_json,
                   created_at_utc, updated_at_utc
            FROM objects
            WHERE object_type = 'LOCAL_EVIDENCE_JOB'
              AND subject_id = ?
              AND domain_id = ?
            ORDER BY object_id
            """,
            (scope["subject_id"], scope["domain_id"]),
        ).fetchall()
        jobs: list[dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
            except (TypeError, json.JSONDecodeError):
                return _fail("UNAVAILABLE", "JOB_PAYLOAD_CORRUPT", source_evidence=evidence)
            if not isinstance(payload, dict):
                return _fail("UNAVAILABLE", "JOB_PAYLOAD_INVALID", source_evidence=evidence)
            job = _job_from_row(row, payload, evidence)
            if not job["terminal_or_expired"]:
                jobs.append(job)
    except (OSError, sqlite3.Error):
        return _fail("UNAVAILABLE", "SOURCE_READ_FAILED", source_evidence=evidence)
    finally:
        connection.close()

    page = jobs[cursor : cursor + limit]
    return {
        "schema": SCHEMA,
        "status": "PENDING" if page else "EMPTY",
        "source_key": source_key,
        "runtime_epoch_id": evidence["runtime_epoch_id"],
        "caller_identity": caller_identity,
        "scope": scope,
        "jobs": page,
        "returned_count": len(page),
        "total_nonterminal_count": len(jobs),
        "next_cursor": cursor + limit if cursor + limit < len(jobs) else None,
        "source_evidence": evidence,
        "currentness": "SOURCE_CURRENT_AT_READ",
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
    }
