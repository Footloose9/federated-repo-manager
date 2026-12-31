# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/universal_worker_presence.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

SCHEMA = "PB_UNIVERSAL_WORKER_PRESENCE_V1"
HOSTED_SCHEMA = "PB_HOSTED_WORKER_PRESENCE_ATTESTATION_V1"


def _parse_utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("UTC_TIMESTAMP_REQUIRED")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("UTC_TIMESTAMP_OFFSET_REQUIRED")
    return parsed.astimezone(timezone.utc)


def _identity(row: Mapping[str, Any]) -> tuple[str, str, str] | None:
    worker_id = row.get("worker_id")
    session_id = row.get("session_id")
    process_id = row.get("process_id")
    if not all(isinstance(x, str) and x for x in (worker_id, session_id, process_id)):
        return None
    return worker_id, session_id, process_id


def _stable_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({item for item in value if isinstance(item, str) and item})


def _normalized_local_worker(row: Mapping[str, Any]) -> dict[str, Any] | None:
    ident = _identity(row)
    if ident is None:
        return None
    expiry = row.get("expires_at_utc")
    heartbeat = row.get("heartbeat_at_utc")
    if not isinstance(expiry, str) or not expiry:
        return None
    if not isinstance(heartbeat, str) or not heartbeat:
        return None
    return {
        "worker_id": ident[0],
        "session_id": ident[1],
        "process_id": ident[2],
        "subject_id": row.get("subject_id"),
        "domain_id": row.get("domain_id"),
        "domain_scope": _stable_list(row.get("domain_scope")),
        "supported_capabilities": _stable_list(row.get("supported_capabilities")),
        "heartbeat_at_utc": heartbeat,
        "expires_at_utc": expiry,
        "source_class": row.get("source_class") or "LOCAL_SIDECAR",
        "presence_class": "LOCAL_SIDECAR",
        "presence_refs": _stable_list(
            [row.get("presence_id"), row.get("presence_ref")]
        ),
        "max_active_batons": row.get("max_active_batons"),
        "max_mutating_batons": row.get("max_mutating_batons"),
        "authority_granted": False,
    }


def _normalized_hosted_attestation(
    row: Mapping[str, Any],
    *,
    now_utc: str,
) -> tuple[str, dict[str, Any] | None]:
    if row.get("schema") != HOSTED_SCHEMA:
        return "INVALID", None
    if row.get("status") != "VERIFIED_BY_ADAPTER":
        return "INVALID", None
    ident = _identity(row)
    if ident is None:
        return "INVALID", None
    expiry = row.get("expires_at_utc")
    verification = row.get("adapter_verification_ref")
    if not isinstance(expiry, str) or not expiry:
        return "INVALID", None
    if not isinstance(verification, str) or not verification:
        return "INVALID", None
    try:
        expired = _parse_utc(expiry) <= _parse_utc(now_utc)
    except ValueError:
        return "INVALID", None
    item = {
        "worker_id": ident[0],
        "session_id": ident[1],
        "process_id": ident[2],
        "subject_id": row.get("subject_id"),
        "domain_id": row.get("domain_id"),
        "domain_scope": _stable_list(row.get("domain_scope")),
        "supported_capabilities": _stable_list(row.get("supported_capabilities")),
        "heartbeat_at_utc": row.get("heartbeat_at_utc"),
        "expires_at_utc": expiry,
        "source_class": row.get("source_class") or "HOSTED_ADAPTER",
        "presence_class": "HOSTED_ATTESTED",
        "presence_refs": [verification],
        "max_active_batons": row.get("max_active_batons"),
        "max_mutating_batons": row.get("max_mutating_batons"),
        "authority_granted": False,
    }
    return ("STALE" if expired else "ACTIVE"), item


def _merge_compatible(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
) -> dict[str, Any] | None:
    strict_fields = (
        "worker_id",
        "session_id",
        "process_id",
        "subject_id",
        "domain_id",
    )
    for field in strict_fields:
        lv = left.get(field)
        rv = right.get(field)
        if lv is not None and rv is not None and lv != rv:
            return None

    merged = deepcopy(dict(left))
    merged["domain_scope"] = sorted(
        set(_stable_list(left.get("domain_scope")))
        | set(_stable_list(right.get("domain_scope")))
    )
    merged["supported_capabilities"] = sorted(
        set(_stable_list(left.get("supported_capabilities")))
        | set(_stable_list(right.get("supported_capabilities")))
    )
    merged["presence_refs"] = sorted(
        set(_stable_list(left.get("presence_refs")))
        | set(_stable_list(right.get("presence_refs")))
    )
    merged["source_classes"] = sorted(
        {
            str(x)
            for x in (
                left.get("source_class"),
                right.get("source_class"),
                *(_stable_list(left.get("source_classes"))),
                *(_stable_list(right.get("source_classes"))),
            )
            if x
        }
    )
    for field in strict_fields:
        if merged.get(field) is None and right.get(field) is not None:
            merged[field] = right.get(field)

    for field in ("max_active_batons", "max_mutating_batons"):
        values = [
            value
            for value in (left.get(field), right.get(field))
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        ]
        if values:
            merged[field] = min(values)

    expiries = [
        x for x in (left.get("expires_at_utc"), right.get("expires_at_utc"))
        if isinstance(x, str) and x
    ]
    if expiries:
        merged["expires_at_utc"] = min(expiries, key=_parse_utc)

    heartbeats = [
        x for x in (left.get("heartbeat_at_utc"), right.get("heartbeat_at_utc"))
        if isinstance(x, str) and x
    ]
    if heartbeats:
        merged["heartbeat_at_utc"] = max(heartbeats, key=_parse_utc)

    merged["authority_granted"] = False
    return merged


def project_universal_worker_presence(
    *,
    local_registry: Mapping[str, Any] | None,
    hosted_attestations: Sequence[Mapping[str, Any]] | None,
    now_utc: str,
    coordination_projection: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    now = _parse_utc(now_utc)

    active_by_identity: dict[tuple[str, str, str], dict[str, Any]] = {}
    stale: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    invalid_sources: list[dict[str, Any]] = []

    if local_registry is not None:
        if (
            not isinstance(local_registry, Mapping)
            or local_registry.get("schema") != "PB_WORKER_PRESENCE_REGISTRY_V1"
            or local_registry.get("status") != "PASS"
        ):
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "LOCAL_REGISTRY_INVALID",
                "workers": [],
                "stale_workers": [],
                "conflicts": [],
                "invalid_sources": [],
                "authority_granted": False,
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }

        for row in local_registry.get("workers") or []:
            if not isinstance(row, Mapping):
                invalid_sources.append({"source": "LOCAL", "reason": "ROW_NOT_OBJECT"})
                continue
            item = _normalized_local_worker(row)
            if item is None:
                invalid_sources.append(
                    {"source": "LOCAL", "reason": "ROW_INVALID", "worker_id": row.get("worker_id")}
                )
                continue
            try:
                if _parse_utc(item["expires_at_utc"]) <= now:
                    stale.append(item)
                    continue
            except ValueError:
                invalid_sources.append(
                    {"source": "LOCAL", "reason": "EXPIRY_INVALID", "worker_id": item["worker_id"]}
                )
                continue
            active_by_identity[_identity(item)] = item

        for row in local_registry.get("stale_workers") or []:
            if not isinstance(row, Mapping):
                continue
            item = _normalized_local_worker(row)
            if item is not None:
                stale.append(item)

    for row in hosted_attestations or []:
        if not isinstance(row, Mapping):
            invalid_sources.append({"source": "HOSTED", "reason": "ROW_NOT_OBJECT"})
            continue
        state, item = _normalized_hosted_attestation(row, now_utc=now_utc)
        if state == "INVALID" or item is None:
            invalid_sources.append(
                {
                    "source": "HOSTED",
                    "reason": "ATTESTATION_INVALID",
                    "worker_id": row.get("worker_id"),
                }
            )
            continue
        if state == "STALE":
            stale.append(item)
            continue
        ident = _identity(item)
        current = active_by_identity.get(ident)
        if current is None:
            active_by_identity[ident] = item
            continue
        merged = _merge_compatible(current, item)
        if merged is None:
            conflicts.append(
                {
                    "worker_id": ident[0],
                    "session_id": ident[1],
                    "process_id": ident[2],
                    "reason": "PRESENCE_SOURCE_CONFLICT",
                    "sources": sorted(
                        {
                            str(current.get("source_class") or ""),
                            str(item.get("source_class") or ""),
                        }
                    ),
                }
            )
            active_by_identity.pop(ident, None)
        else:
            active_by_identity[ident] = merged

    completed_workers: list[dict[str, Any]] = []
    if coordination_projection is not None:
        if (
            not isinstance(coordination_projection, Mapping)
            or coordination_projection.get("schema") != "PB_SESSION_CLERICAL_PROJECTION_V1"
            or coordination_projection.get("status") != "PASS"
        ):
            return _fail(SCHEMA, "COORDINATION_PROJECTION_INVALID")
        completed_sessions = {
            row.get("session_id")
            for row in coordination_projection.get("terminal_work") or []
            if isinstance(row, Mapping)
            and row.get("state") == "COMPLETE"
            and isinstance(row.get("session_id"), str)
            and row.get("session_id")
        }
        for ident, item in list(active_by_identity.items()):
            if item.get("session_id") in completed_sessions:
                completed = deepcopy(item)
                completed["lifecycle_state"] = "COMPLETED"
                completed_workers.append(completed)
                active_by_identity.pop(ident, None)

    workers = sorted(
        active_by_identity.values(),
        key=lambda row: (
            str(row.get("worker_id")),
            str(row.get("session_id")),
            str(row.get("process_id")),
        ),
    )
    stale_workers = sorted(
        stale,
        key=lambda row: (
            str(row.get("worker_id")),
            str(row.get("session_id")),
            str(row.get("process_id")),
        ),
    )

    return {
        "schema": SCHEMA,
        "status": "PASS" if not conflicts else "ATTENTION",
        "observed_at_utc": now_utc,
        "registry_source": "UNIVERSAL_PROJECTION",
        "workers": workers,
        "worker_count": len(workers),
        "stale_workers": stale_workers,
        "stale_worker_count": len(stale_workers),
        "completed_workers": sorted(
            completed_workers,
            key=lambda row: (
                str(row.get("worker_id")),
                str(row.get("session_id")),
                str(row.get("process_id")),
            ),
        ),
        "completed_worker_count": len(completed_workers),
        "conflicts": conflicts,
        "conflict_count": len(conflicts),
        "invalid_sources": invalid_sources,
        "invalid_source_count": len(invalid_sources),
        "automatic_release_performed": False,
        "reassignment_performed": False,
        "canonical_brain_store_mutated": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def universal_presence_as_worker_registry(
    projection: Mapping[str, Any],
) -> dict[str, Any]:
    if (
        not isinstance(projection, Mapping)
        or projection.get("schema") != SCHEMA
        or projection.get("status") != "PASS"
    ):
        return {
            "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
            "status": "FAIL_CLOSED",
            "reason": "UNIVERSAL_PRESENCE_NOT_PASS",
            "workers": [],
            "stale_workers": [],
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    workers = deepcopy(list(projection.get("workers") or []))
    stale = deepcopy(list(projection.get("stale_workers") or []))
    return {
        "schema": "PB_WORKER_PRESENCE_REGISTRY_V1",
        "status": "PASS",
        "registry_source": "UNIVERSAL_PROJECTION",
        "workers": workers,
        "worker_count": len(workers),
        "stale_workers": stale,
        "stale_worker_count": len(stale),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
