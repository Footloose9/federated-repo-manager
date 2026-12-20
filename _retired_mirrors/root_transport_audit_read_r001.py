"""Bounded read-only row-29 projection over an existing R041 receipt chain.

This is a thin owner-local projection, not a broker, scheduler, usage counter,
or Root authority surface.  It exposes recent operation metadata and digests
only; arguments, payloads, credentials, and process controls are excluded.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "ROOT_TRANSPORT_AUDIT_READ_R001_V1"
R041_SOURCE_PATH = Path(
    r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\candidate\tools\root_dev_native.py"
)
R041_SOURCE_SHA256 = "36FF3565957F6294A85175F14D2628A0A1D55B2A0BEA41C04EF75CEC455C6463"
R041_DB_PATH = Path(
    r"C:\Users\iamhu\Documents\Codex\2026-10-23\R041_ROOT_PORTAL_NATIVE_IMPLEMENTATION_R002_ISOLATED\fixtures-run8\test_cross_process_cas_exactly0\control\developer-grants.sqlite"
)
R041_HEAD_PATH = R041_DB_PATH.parent / "state-head.json"
R041_DB_SHA256 = "2DF26D3F2E75E33932CAF9B08211F5F35FC3DD731371480184B6ECE6FF86D163"
R041_HEAD_SHA256 = "17D88CD3955F63C8F79277E1D4E458EC8CB8A94A3CFA7032F437A06AAEEFB5E9"
MAX_LIMIT = 128
SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    "R041_FIXTURE_RUN8": {
        "db_path": R041_DB_PATH,
        "head_path": R041_HEAD_PATH,
        "expected_db_sha256": R041_DB_SHA256,
        "expected_head_sha256": R041_HEAD_SHA256,
    }
}


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest().upper()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "FAIL_CLOSED",
        "reason": reason,
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
        **extra,
    }


def source_identity() -> dict[str, Any]:
    return {
        "r041_source_path": str(R041_SOURCE_PATH),
        "r041_source_sha256": sha256_file(R041_SOURCE_PATH),
        "expected_r041_source_sha256": R041_SOURCE_SHA256,
    }


def _load_rows(source_id: str, max_source_age_seconds: int) -> tuple[list[tuple[int, str, str]], dict[str, Any]]:
    if not isinstance(source_id, str) or source_id not in SOURCE_REGISTRY:
        raise ValueError("SOURCE_ID_UNAVAILABLE")
    spec = SOURCE_REGISTRY[source_id]
    db_path = Path(spec["db_path"])
    if db_path.is_symlink():
        raise ValueError("AUDIT_SOURCE_REPARSE_REFUSED")
    db_path = db_path.resolve()
    if not db_path.is_file():
        raise FileNotFoundError("AUDIT_SOURCE_UNAVAILABLE")
    observed_at = datetime.now(timezone.utc)
    source_mtime = datetime.fromtimestamp(db_path.stat().st_mtime, timezone.utc)
    age_seconds = observed_at.timestamp() - source_mtime.timestamp()
    if age_seconds < 0 or age_seconds > max_source_age_seconds:
        raise ValueError("AUDIT_SOURCE_STALE")
    db_sha = sha256_file(db_path)
    expected_db_sha = str(spec.get("expected_db_sha256") or "").upper()
    if expected_db_sha and db_sha != expected_db_sha:
        raise ValueError("AUDIT_SOURCE_IDENTITY_MISMATCH")
    head_path = Path(spec["head_path"])
    if head_path.is_symlink():
        raise ValueError("AUDIT_HEAD_REPARSE_REFUSED")
    head_path = head_path.resolve()
    head_sha = sha256_file(head_path) if head_path.is_file() else None
    expected_head_sha = str(spec.get("expected_head_sha256") or "").upper()
    if expected_head_sha and head_sha != expected_head_sha:
        raise ValueError("AUDIT_HEAD_IDENTITY_MISMATCH")
    uri = f"file:{db_path.as_posix()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute("SELECT seq, body, digest FROM receipts ORDER BY seq ASC").fetchall()
    finally:
        connection.close()
    return rows, {
        "source_id": source_id,
        "db_path": str(db_path),
        "db_sha256": db_sha,
        "head_path": str(head_path),
        "head_sha256": head_sha,
        "source_mtime_utc": source_mtime.isoformat().replace("+00:00", "Z"),
        "observed_at_utc": observed_at.isoformat().replace("+00:00", "Z"),
        "age_seconds": int(age_seconds),
    }


def _verify_chain(rows: list[tuple[int, str, str]]) -> tuple[list[dict[str, Any]], list[str]]:
    previous = "0" * 64
    events: list[dict[str, Any]] = []
    digests: list[str] = []
    for expected_seq, row in enumerate(rows, 1):
        if len(row) != 3:
            raise ValueError("AUDIT_ROW_MALFORMED")
        seq, raw, digest = row
        if seq != expected_seq:
            raise ValueError("AUDIT_SEQUENCE_INVALID")
        try:
            event = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("AUDIT_EVENT_JSON_INVALID") from exc
        if not isinstance(event, dict) or event.get("previous") != previous:
            raise ValueError("AUDIT_CHAIN_CORRUPT")
        calculated = sha256_bytes(canonical(event))
        if str(digest).upper() != calculated:
            raise ValueError("AUDIT_CHAIN_CORRUPT")
        events.append(event)
        digests.append(calculated)
        previous = calculated.lower()
    return events, digests


def _scope_digest(caller: dict[str, Any]) -> str:
    return sha256_bytes(canonical(caller))


def read_recent_tool_calls(
    *,
    source_id: str,
    caller_identity: dict[str, str] | None,
    expected_source_generation: int | None,
    limit: int = 32,
    max_source_age_seconds: int = 7 * 24 * 60 * 60,
) -> dict[str, Any]:
    """Read the most recent bounded operation metadata from a known source.

    A caller scope and generation are mandatory.  Audit sequence numbers are
    provenance ordering only; this function never presents them as vendor
    cumulative usage counters or as authenticated Root currentness.
    """
    if not isinstance(caller_identity, dict) or not caller_identity:
        return _fail("CALLER_SCOPE_REQUIRED")
    if not isinstance(expected_source_generation, int) or expected_source_generation < 0:
        return _fail("SOURCE_GENERATION_REQUIRED")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1 or limit > MAX_LIMIT:
        return _fail("LIMIT_OUT_OF_RANGE", max_limit=MAX_LIMIT)
    if not isinstance(max_source_age_seconds, int) or max_source_age_seconds < 0:
        return _fail("MAX_SOURCE_AGE_INVALID")
    try:
        rows, custody = _load_rows(source_id, max_source_age_seconds)
        events, digests = _verify_chain(rows)
    except FileNotFoundError:
        return _fail("AUDIT_SOURCE_UNAVAILABLE", source_id=source_id)
    except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
        return _fail(str(exc) or type(exc).__name__, source_id=source_id)

    grants: dict[str, dict[str, Any]] = {}
    intents: list[tuple[int, dict[str, Any]]] = []
    resolutions: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, event in enumerate(events):
        kind = event.get("event")
        if kind == "GRANT_ISSUED":
            grant = event.get("grant")
            if not isinstance(grant, dict) or not isinstance(grant.get("id"), str):
                return _fail("GRANT_MALFORMED", source_id=source_id, source=custody)
            grants[grant["id"]] = grant
        elif kind == "INTENT":
            if not isinstance(event.get("operation"), str) or not event.get("operation"):
                return _fail("INTENT_MALFORMED", source_id=source_id, source=custody)
            if not isinstance(event.get("caller"), dict) or not isinstance(event.get("grant_id"), str):
                return _fail("INTENT_MALFORMED", source_id=source_id, source=custody)
            intents.append((index, event))
        elif kind in {"COMPLETED", "DENIED", "EFFECT_UNCERTAIN", "RECOVERED"}:
            operation = event.get("operation")
            if not isinstance(operation, str) or not operation:
                return _fail("RESOLUTION_MALFORMED", source_id=source_id, source=custody)
            resolutions.setdefault(operation, []).append((index, event))

    seen: set[str] = set()
    records: list[dict[str, Any]] = []
    for index, intent in intents:
        operation = intent["operation"]
        if operation in seen:
            return _fail("DUPLICATE_OPERATION_ID", operation=operation, source=custody)
        seen.add(operation)
        caller = intent["caller"]
        if caller != caller_identity:
            return _fail("CALLER_SCOPE_MISMATCH", operation=operation, source=custody)
        grant = grants.get(intent["grant_id"])
        if not grant:
            return _fail("GRANT_NOT_FOUND", operation=operation, source=custody)
        if grant.get("generation") != expected_source_generation:
            return _fail("SOURCE_GENERATION_MISMATCH", operation=operation, source=custody)
        matches = resolutions.get(operation, [])
        if len(matches) > 1:
            return _fail("DUPLICATE_RESOLUTION", operation=operation, source=custody)
        resolution_index, resolution = matches[0] if matches else (None, None)
        if resolution is None:
            status = "PENDING"
            completion_digest = None
            error_classification = None
            result_digest = None
        elif resolution["event"] == "COMPLETED":
            status = "COMPLETED"
            completion_digest = digests[resolution_index]
            error_classification = None
            result_digest = resolution.get("result_sha256")
        else:
            status = "FAILED"
            completion_digest = digests[resolution_index]
            error_classification = str(resolution["event"])
            result_digest = None
        records.append({
            "source_event_seq": index + 1,
            "operation": operation,
            "action": intent.get("action"),
            "status": status,
            "intent_digest": digests[index],
            "resolution_digest": completion_digest,
            "result_digest": result_digest,
            "error_classification": error_classification,
            "caller_scope_sha256": _scope_digest(caller),
            "source_generation": expected_source_generation,
        })

    records.sort(key=lambda item: (item["source_event_seq"], item["operation"]))
    selected = records[-limit:]
    return {
        "schema": SCHEMA,
        "status": "OK",
        "records": selected,
        "source": custody,
        "scope": {
            "caller_scope_sha256": _scope_digest(caller_identity),
            "source_generation": expected_source_generation,
        },
        "coverage": {
            "source_records": len(records),
            "returned_records": len(selected),
            "truncated": len(selected) < len(records),
            "accounting_window": {
                "kind": "AUDIT_SEQUENCE_RANGE",
                "first_record_seq": records[0]["source_event_seq"] if records else None,
                "last_record_seq": records[-1]["source_event_seq"] if records else None,
            },
            "counter_semantics": "AUDIT_SEQ_ONLY_NOT_VENDOR_CUMULATIVE_COUNTER",
            "audit_head_mac_verified": False,
            "raw_arguments_or_payloads": "NOT_EXPOSED",
            "partial_coverage": "ONLY_KNOWN_R041_SOURCE_AND_CALLS_WITHIN_AGE_LIMIT",
        },
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
    }
