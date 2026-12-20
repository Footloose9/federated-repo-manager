"""Root-owned consumer for PB evidence-discovery results.

The consumer accepts only the PB discovery *result shape*; it does not import
or invoke Project Brain runtime code.  It records a source-bound derived
projection for Root development/evidence work, never a sovereign Store,
currentness claim, authority grant, or protected effect.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


DISCOVERY_SCHEMA = "PB_LOCAL_EVIDENCE_DISCOVERY_RESULT_V1"
PROJECTION_SCHEMA = "BG_ROOT_SOURCE_EVIDENCE_PROJECTION_R001"


class ProjectionRefused(ValueError):
    """Raised when discovery or source custody cannot be verified."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest().upper()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _source_path(item: dict[str, Any]) -> tuple[Path, Path]:
    configured_root = Path(str(item.get("configured_root", ""))).expanduser().resolve(strict=True)
    relative_path = Path(str(item.get("relative_path", "")))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ProjectionRefused("SOURCE_PATH_ESCAPES_CONFIGURED_ROOT")
    source = (configured_root / relative_path).resolve(strict=True)
    try:
        source.relative_to(configured_root)
    except ValueError as exc:
        raise ProjectionRefused("SOURCE_PATH_ESCAPES_CONFIGURED_ROOT") from exc
    if not source.is_file() or source.is_symlink():
        raise ProjectionRefused("SOURCE_ABSENT_OR_ALIAS")
    return configured_root, source


def _validate_item(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ProjectionRefused("DISCOVERY_ITEM_INVALID")
    required = {
        "configured_root",
        "relative_path",
        "file_name",
        "size_bytes",
        "mtime_ns",
        "sha256",
        "artifact_schema",
        "artifact_kind",
        "classification",
        "currentness_state",
        "ingested",
        "accepted_current",
        "authority_effect",
    }
    if not required.issubset(item):
        raise ProjectionRefused("DISCOVERY_ITEM_FIELDS_MISSING")
    if item["ingested"] is not False or item["accepted_current"] is not False or item["authority_effect"] != "NONE":
        raise ProjectionRefused("DISCOVERY_AUTHORITY_OR_INGESTION_OVERCLAIM")
    configured_root, source = _source_path(item)
    stat = source.stat()
    actual_sha = _sha256_file(source)
    expected_sha = str(item["sha256"]).upper()
    if actual_sha != expected_sha:
        raise ProjectionRefused("DISCOVERY_SOURCE_HASH_MISMATCH")
    if int(item["size_bytes"]) != stat.st_size or int(item["mtime_ns"]) != stat.st_mtime_ns:
        raise ProjectionRefused("DISCOVERY_SOURCE_METADATA_CHANGED")
    return {
        "configured_root": str(configured_root),
        "relative_path": str(source.relative_to(configured_root)),
        "file_name": str(item["file_name"]),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": actual_sha,
        "artifact_schema": item["artifact_schema"],
        "artifact_kind": item["artifact_kind"],
        "discovery_classification": item["classification"],
        "discovery_currentness": item["currentness_state"],
    }


def _record(identity: dict[str, Any], transition: str, prior_evidence_id: str | None = None) -> dict[str, Any]:
    evidence_id = "ROOT-EVIDENCE-" + identity["sha256"][:32]
    source_key = identity["configured_root"].casefold() + "::" + identity["relative_path"].casefold()
    unverified_claims = [
        "The artifact is not independently accepted as current Root truth.",
        "The artifact does not establish authority, delegation, admission, or protected effect permission.",
    ]
    return {
        "evidence_id": evidence_id,
        "transition": transition,
        "prior_evidence_id": prior_evidence_id,
        "source_identity": {
            **identity,
            "source_key": source_key,
        },
        "evidence_class": identity["artifact_kind"] or "UNCLASSIFIED_ARTIFACT",
        "privacy_class": "UNCLASSIFIED_REQUIRES_REVIEW",
        "epistemic_class": "UNVERIFIED_SOURCE_OBSERVATION",
        "accepted_facts": [
            "The configured source path existed during this bounded observation.",
            "The exact observed bytes matched the recorded SHA-256.",
            "The recorded size and modification time matched the observed file.",
        ],
        "hypotheses": [],
        "unverified_claims": unverified_claims,
        "typed_relationships": {
            "capability": [],
            "work": [],
            "problem": [],
            "dependency": [],
            "status": "UNVERIFIED_NO_RELATIONSHIP_INFERRED",
        },
        "currentness": {
            "state": "CURRENTNESS_UNKNOWN",
            "refresh_triggers": ["source_sha256_changed", "size_changed", "mtime_ns_changed", "source_unavailable"],
            "invalidation_required_on_mismatch": True,
        },
        "ingestion": {
            "discovery_ingested_flag": False,
            "root_projection_status": "RECORDED_NONCANONICAL",
            "pb_store_ingested": False,
            "machine_consumable": True,
            "authority_effect": "NONE",
        },
        "result_status": "FINAL_FOR_THIS_SOURCE_SNAPSHOT",
    }


def _prior_by_source(prior: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if prior is None:
        return {}
    if prior.get("schema") != PROJECTION_SCHEMA or not isinstance(prior.get("records"), list):
        raise ProjectionRefused("PRIOR_PROJECTION_INVALID")
    result: dict[str, dict[str, Any]] = {}
    for row in prior["records"]:
        if not isinstance(row, dict) or not isinstance(row.get("source_identity"), dict):
            raise ProjectionRefused("PRIOR_RECORD_INVALID")
        identity = row["source_identity"]
        key = str(identity.get("configured_root", "")).casefold() + "::" + str(identity.get("relative_path", "")).casefold()
        result[key] = row
    return result


def reconcile_discovery(discovery: dict[str, Any], *, prior: dict[str, Any] | None = None) -> dict[str, Any]:
    """Verify discovery custody and produce a derived Root evidence projection."""
    if not isinstance(discovery, dict) or discovery.get("schema") != DISCOVERY_SCHEMA:
        raise ProjectionRefused("DISCOVERY_SCHEMA_MISMATCH")
    if discovery.get("status") != "PASS":
        raise ProjectionRefused("DISCOVERY_NOT_PASS")
    if discovery.get("currentness_established") is not False or discovery.get("ingestion_performed") is not False:
        raise ProjectionRefused("DISCOVERY_CURRENTNESS_OR_INGESTION_OVERCLAIM")
    artifacts = discovery.get("artifacts")
    if not isinstance(artifacts, list):
        raise ProjectionRefused("DISCOVERY_ARTIFACTS_INVALID")

    previous = _prior_by_source(prior)
    records: list[dict[str, Any]] = []
    hash_groups: dict[str, list[str]] = {}
    counts = {"new": 0, "unchanged": 0, "supersedes": 0}
    for item in artifacts:
        identity = _validate_item(item)
        source_key = identity["configured_root"].casefold() + "::" + identity["relative_path"].casefold()
        old = previous.get(source_key)
        if old is None:
            transition = "NEW_SOURCE_OBSERVATION"
            counts["new"] += 1
            prior_id = None
        elif old.get("source_identity", {}).get("sha256") == identity["sha256"]:
            transition = "UNCHANGED_REOBSERVATION"
            counts["unchanged"] += 1
            prior_id = old.get("evidence_id")
        else:
            transition = "SUPERSEDES_PRIOR_OBSERVATION"
            counts["supersedes"] += 1
            prior_id = old.get("evidence_id")
        row = _record(identity, transition, prior_id)
        records.append(row)
        hash_groups.setdefault(identity["sha256"], []).append(row["evidence_id"])

    duplicate_groups = {key: sorted(set(value)) for key, value in hash_groups.items() if len(set(value)) > 1}
    source_index = {
        row["evidence_id"]: row["source_identity"]["source_key"]
        for row in records
    }
    projection = {
        "schema": PROJECTION_SCHEMA,
        "status": "PASS",
        "projection_scope": "ROOT_NONCANONICAL_EVIDENCE_AND_MEMORY_PROJECTION",
        "source_discovery": {
            "schema": discovery["schema"],
            "artifact_count": len(artifacts),
            "duplicate_hashes_preserved": True,
            "currentness_established": False,
            "ingestion_performed": False,
        },
        "records": records,
        "summary": {
            "new": counts["new"],
            "unchanged": counts["unchanged"],
            "supersedes": counts["supersedes"],
            "duplicate_hash_groups": duplicate_groups,
        },
        "lookup": {
            "by_evidence_id": source_index,
            "by_sha256": {
                key: sorted(set(value)) for key, value in sorted(hash_groups.items())
            },
        },
        "cold_worker": {
            "lookup_supported": True,
            "source_rehydration": "EXACT_PATH_AND_SHA256_READ_ONLY",
            "independent_review_required_for_material_claims": True,
            "provider_or_chat_dependency": False,
        },
        "authority_boundary": {
            "root_native_accepted": False,
            "canonical_store_mutated": False,
            "pb_store_mutated": False,
            "delegation_granted": False,
            "protected_effect": False,
        },
        "rollback": "Delete only this derived projection/receipt; preserve every source artifact and prior projection.",
    }
    projection["projection_sha256"] = _sha256(_canonical(projection))
    return projection


def write_projection(path: str | Path, projection: dict[str, Any]) -> None:
    """Write only a derived receipt using an atomic replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    temporary.write_bytes(json.dumps(projection, indent=2, sort_keys=True).encode("utf-8") + b"\n")
    os.replace(temporary, path)


def cold_rehydrate(path: str | Path) -> dict[str, Any]:
    """Reopen a projection in a fresh process and verify every source again."""
    projection = json.loads(Path(path).read_text(encoding="utf-8"))
    if projection.get("schema") != PROJECTION_SCHEMA or projection.get("status") != "PASS":
        raise ProjectionRefused("PROJECTION_NOT_REHYDRATABLE")
    expected_projection_sha = projection.get("projection_sha256")
    unsigned = dict(projection)
    unsigned.pop("projection_sha256", None)
    if _sha256(_canonical(unsigned)) != expected_projection_sha:
        raise ProjectionRefused("PROJECTION_HASH_MISMATCH")
    rehydrated: list[str] = []
    for record in projection.get("records", []):
        identity = record["source_identity"]
        root = Path(identity["configured_root"]).resolve(strict=True)
        source = (root / identity["relative_path"]).resolve(strict=True)
        try:
            source.relative_to(root)
        except ValueError as exc:
            raise ProjectionRefused("REHYDRATION_PATH_ESCAPES_ROOT") from exc
        if not source.is_file() or source.is_symlink() or _sha256_file(source) != identity["sha256"]:
            raise ProjectionRefused("REHYDRATION_SOURCE_MISMATCH")
        rehydrated.append(record["evidence_id"])
    return {
        "schema": "BG_ROOT_SOURCE_EVIDENCE_COLD_REHYDRATION_R001",
        "status": "PASS",
        "records_rehydrated": sorted(rehydrated),
        "source_bytes_verified": True,
        "authority_effect": "NONE",
        "currentness_established": False,
        "pb_store_mutated": False,
    }
