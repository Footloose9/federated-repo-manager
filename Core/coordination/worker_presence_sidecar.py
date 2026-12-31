# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_presence_sidecar.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping

SCHEMA = "PB_WORKER_PRESENCE_SIDECAR_V1"
REGISTRY_SCHEMA = "PB_WORKER_PRESENCE_REGISTRY_V1"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("UTC_TIMESTAMP_REQUIRED")
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError("UTC_TIMESTAMP_MUST_BE_OFFSET_AWARE")
    return parsed.astimezone(timezone.utc)


def _json_list(value: Any, *, field: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(field + "_MUST_BE_ARRAY")
    if any(not isinstance(item, str) or not item for item in value):
        raise ValueError(field + "_INVALID")
    return sorted(set(value))


def _connect(path: Path) -> sqlite3.Connection:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=FULL")
    con.execute("PRAGMA busy_timeout=10000")
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS worker_presence (
            worker_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            process_id TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            domain_id TEXT NOT NULL,
            domain_scope_json TEXT NOT NULL,
            supported_capabilities_json TEXT NOT NULL,
            heartbeat_at_utc TEXT NOT NULL,
            expires_at_utc TEXT NOT NULL,
            max_active_batons INTEGER NOT NULL,
            max_mutating_batons INTEGER NOT NULL,
            source_class TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_presence_session
            ON worker_presence(session_id);
        CREATE INDEX IF NOT EXISTS idx_presence_expiry
            ON worker_presence(expires_at_utc);
        """
    )
    con.execute(
        "INSERT OR REPLACE INTO meta(key,value) VALUES('schema',?)",
        (SCHEMA,),
    )
    con.execute(
        "INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version','1')"
    )
    con.commit()
    return con


def register_or_refresh_sidecar_presence(
    store_path: Path,
    *,
    worker_check_in: Mapping[str, Any],
    subject_id: str,
    domain_id: str,
    heartbeat_at_utc: str,
    expires_at_utc: str,
    max_active_batons: int = 1,
    max_mutating_batons: int = 1,
    source_class: str = "ATTACHED_WORKER",
) -> dict[str, Any]:
    if not isinstance(worker_check_in, Mapping):
        raise ValueError("WORKER_CHECK_IN_NOT_OBJECT")
    worker_id = worker_check_in.get("worker_id")
    session_id = worker_check_in.get("session_id")
    process_id = worker_check_in.get("process_id")
    if not all(isinstance(x, str) and x for x in (worker_id, session_id, process_id)):
        raise ValueError("WORKER_CHECK_IN_IDENTITY_INVALID")
    if worker_check_in.get("authority_granted") not in (None, False):
        raise ValueError("WORKER_CHECK_IN_AUTHORITY_STATE_INVALID")
    if not isinstance(subject_id, str) or not subject_id:
        raise ValueError("SUBJECT_ID_REQUIRED")
    if not isinstance(domain_id, str) or not domain_id:
        raise ValueError("DOMAIN_ID_REQUIRED")
    if not isinstance(source_class, str) or not source_class:
        raise ValueError("SOURCE_CLASS_REQUIRED")

    domain_scope = _json_list(
        worker_check_in.get("domain_scope")
        or (worker_check_in.get("constraints") or {}).get("allowed_domains")
        or [],
        field="DOMAIN_SCOPE",
    )
    capabilities = _json_list(
        worker_check_in.get("supported_capabilities")
        or worker_check_in.get("capabilities")
        or [],
        field="SUPPORTED_CAPABILITIES",
    )
    if domain_id not in domain_scope and "*" not in domain_scope:
        raise ValueError("DOMAIN_ID_OUTSIDE_WORKER_SCOPE")
    if not capabilities:
        raise ValueError("SUPPORTED_CAPABILITIES_REQUIRED")
    if (
        not isinstance(max_active_batons, int)
        or isinstance(max_active_batons, bool)
        or max_active_batons < 1
    ):
        raise ValueError("MAX_ACTIVE_BATONS_INVALID")
    if (
        not isinstance(max_mutating_batons, int)
        or isinstance(max_mutating_batons, bool)
        or max_mutating_batons < 0
        or max_mutating_batons > max_active_batons
    ):
        raise ValueError("MAX_MUTATING_BATONS_INVALID")

    heartbeat = _parse_utc(heartbeat_at_utc)
    expiry = _parse_utc(expires_at_utc)
    if expiry <= heartbeat:
        raise ValueError("PRESENCE_EXPIRY_MUST_BE_FUTURE")

    updated = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    presence_ref = _stable(
        "PB_WORKER_PRESENCE_SIDECAR",
        {
            "worker_id": worker_id,
            "session_id": session_id,
            "process_id": process_id,
            "subject_id": subject_id,
            "domain_id": domain_id,
        },
    )

    con = _connect(store_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            """
            INSERT INTO worker_presence(
                worker_id,session_id,process_id,subject_id,domain_id,
                domain_scope_json,supported_capabilities_json,
                heartbeat_at_utc,expires_at_utc,
                max_active_batons,max_mutating_batons,
                source_class,status,updated_at_utc
            )
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(worker_id) DO UPDATE SET
                session_id=excluded.session_id,
                process_id=excluded.process_id,
                subject_id=excluded.subject_id,
                domain_id=excluded.domain_id,
                domain_scope_json=excluded.domain_scope_json,
                supported_capabilities_json=excluded.supported_capabilities_json,
                heartbeat_at_utc=excluded.heartbeat_at_utc,
                expires_at_utc=excluded.expires_at_utc,
                max_active_batons=excluded.max_active_batons,
                max_mutating_batons=excluded.max_mutating_batons,
                source_class=excluded.source_class,
                status='ACTIVE',
                updated_at_utc=excluded.updated_at_utc
            """,
            (
                worker_id,
                session_id,
                process_id,
                subject_id,
                domain_id,
                json.dumps(domain_scope, separators=(",", ":")),
                json.dumps(capabilities, separators=(",", ":")),
                heartbeat_at_utc,
                expires_at_utc,
                max_active_batons,
                max_mutating_batons,
                source_class,
                "ACTIVE",
                updated,
            ),
        )
        con.commit()
    finally:
        con.close()

    return {
        "schema": SCHEMA,
        "status": "ACTIVE",
        "presence_ref": presence_ref,
        "worker_id": worker_id,
        "session_id": session_id,
        "process_id": process_id,
        "heartbeat_at_utc": heartbeat_at_utc,
        "expires_at_utc": expires_at_utc,
        "canonical_brain_store_mutated": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def revoke_sidecar_presence(
    store_path: Path,
    *,
    worker_id: str,
    revoked_at_utc: str,
) -> dict[str, Any]:
    if not isinstance(worker_id, str) or not worker_id:
        raise ValueError("WORKER_ID_REQUIRED")
    _parse_utc(revoked_at_utc)
    con = _connect(store_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT worker_id FROM worker_presence WHERE worker_id=?",
            (worker_id,),
        ).fetchone()
        if row is None:
            con.rollback()
            return {
                "schema": SCHEMA,
                "status": "ABSENT",
                "worker_id": worker_id,
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        con.execute(
            """
            UPDATE worker_presence
            SET status='REVOKED', updated_at_utc=?
            WHERE worker_id=?
            """,
            (revoked_at_utc, worker_id),
        )
        con.commit()
    finally:
        con.close()
    return {
        "schema": SCHEMA,
        "status": "REVOKED",
        "worker_id": worker_id,
        "canonical_brain_store_mutated": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def current_sidecar_worker_registry(
    store_path: Path,
    *,
    now_utc: str,
) -> dict[str, Any]:
    now = _parse_utc(now_utc)
    con = _connect(store_path)
    try:
        rows = con.execute(
            """
            SELECT * FROM worker_presence
            WHERE status='ACTIVE'
            ORDER BY worker_id
            """
        ).fetchall()
    finally:
        con.close()

    workers: list[dict[str, Any]] = []
    stale_workers: list[dict[str, Any]] = []
    for row in rows:
        expiry = _parse_utc(row["expires_at_utc"])
        item = {
            "worker_id": row["worker_id"],
            "session_id": row["session_id"],
            "process_id": row["process_id"],
            "subject_id": row["subject_id"],
            "domain_id": row["domain_id"],
            "domain_scope": json.loads(row["domain_scope_json"]),
            "supported_capabilities": json.loads(
                row["supported_capabilities_json"]
            ),
            "max_active_batons": int(row["max_active_batons"]),
            "max_mutating_batons": int(row["max_mutating_batons"]),
            "presence_id": _stable(
                "PB_WORKER_PRESENCE_SIDECAR",
                {
                    "worker_id": row["worker_id"],
                    "session_id": row["session_id"],
                    "process_id": row["process_id"],
                    "subject_id": row["subject_id"],
                    "domain_id": row["domain_id"],
                },
            ),
            "heartbeat_at_utc": row["heartbeat_at_utc"],
            "expires_at_utc": row["expires_at_utc"],
            "source_class": row["source_class"],
        }
        if expiry > now:
            workers.append(item)
        else:
            stale_workers.append(item)

    return {
        "schema": REGISTRY_SCHEMA,
        "status": "PASS",
        "registry_source": "LOCAL_SIDECAR_SQLITE",
        "workers": workers,
        "stale_workers": stale_workers,
        "stale_recovery_candidates": [
            item["worker_id"] for item in stale_workers
        ],
        "worker_count": len(workers),
        "stale_worker_count": len(stale_workers),
        "canonical_brain_store_mutated": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
