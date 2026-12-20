#!/usr/bin/env python3
"""Use the existing root-scoped PB source path without widening shared defaults.

The adapter is a read-only consumer integration. It requires exact pins for the
existing producers that explicitly request PRIVATE_ROOT, verifies the current
actor's durable RETRIEVE grant, then delegates attachment inspection and source
bundle construction to the accepted PB modules.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


SCHEMA = "BG_R038_PRIVACY_SCOPED_SOURCE_INTEGRATION_R001"
FAIL_CLOSED = "FAIL_CLOSED"
CANONICAL_ROOT = Path(r"C:\Users\iamhu\OpenClaw\project-brain-control-plane")
MANIFEST_SHA256 = "0E659597483280C4437F9ECDFC32DD90BD004AF27BDDE7C137B5495D62DD5F79"
ROOT_PRIVACY = ("PROJECT_PRIVATE", "PRIVATE_ROOT", "SHARED_EXPLICIT", "PUBLIC")
SHARED_PRIVACY = ("PROJECT_PRIVATE", "SHARED_EXPLICIT", "PUBLIC")
SOURCE_PINS = (
    {
        "path": r"C:\Users\iamhu\OpenClaw\PB_GLOBAL_CAPABILITY_R006_ISOLATED\src\bootstrap\self_hosted_ready_work_projection.py",
        "sha256": "5AD60483B4334A84CC535FA6B286D6BB5D930AB18BD465DD382CA0288B3E5A98",
        "marker": 'privacy_classes=["PROJECT_PRIVATE", "PRIVATE_ROOT", "SHARED_EXPLICIT", "PUBLIC"]',
        "role": "existing_self_hosted_root_scoped_producer",
    },
    {
        "path": r"C:\Users\iamhu\OpenClaw\PB_GLOBAL_CAPABILITY_R006_ISOLATED\src\core\root_maintenance_frontier_service.py",
        "sha256": "2BF1196B68D6405A8B58D2DA217060103EE0DDEA3675651716FC79CC922D3C3C",
        "marker": 'privacy_classes=("PRIVATE_ROOT", *DEFAULT_PRIVACY)',
        "role": "existing_root_maintenance_scoped_producer",
    },
)


def _fail(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "FAIL_CLOSED", "schema": SCHEMA, "reason": reason, **extra, "authority_effect": "NONE", "control_plane_effect": "COORDINATION_ONLY"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_source_pins() -> dict[str, Any]:
    observed = []
    for pin in SOURCE_PINS:
        path = Path(pin["path"])
        if not path.is_file():
            return _fail("ROOT_SCOPED_PRODUCER_UNAVAILABLE", path=str(path))
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest.lower() != pin["sha256"].lower():
            return _fail("ROOT_SCOPED_PRODUCER_HASH_MISMATCH", path=str(path), expected_sha256=pin["sha256"], observed_sha256=digest)
        if pin["marker"].encode("utf-8") not in data:
            return _fail("ROOT_SCOPED_PRODUCER_SCOPE_MARKER_MISSING", path=str(path))
        observed.append({"path": str(path), "sha256": digest, "role": pin["role"]})
    return {"status": "PASS", "source_pins": observed}


def validate_private_scope(*, privacy_classes: list[str] | tuple[str, ...], authority_rows: list[dict[str, Any]], actor_id: str, subject_id: str, domains: list[str]) -> dict[str, Any]:
    if "PRIVATE_ROOT" not in set(privacy_classes):
        return _fail("PRIVATE_SCOPE_NOT_DECLARED", requested_privacy_classes=list(privacy_classes))
    if not actor_id or not subject_id or not domains:
        return _fail("PRIVATE_SCOPE_IDENTITY_INCOMPLETE")
    matched = [
        row for row in authority_rows
        if row.get("actor_id") == actor_id
        and row.get("subject_id") == subject_id
        and row.get("domain_id") in set(domains)
        and row.get("capability") == "RETRIEVE"
        and row.get("status") == "ACTIVE"
    ]
    matched_domains = {row["domain_id"] for row in matched}
    missing_domains = sorted(set(domains) - matched_domains)
    if missing_domains:
        return _fail("PRIVATE_RETRIEVE_SCOPE_NOT_AUTHORIZED", missing_domains=missing_domains)
    return {"status": "PASS", "scope_basis": "CURRENT_DURABLE_RETRIEVE_GRANT", "grant_refs": sorted({row["grant_id"] for row in matched}), "domains": sorted(matched_domains)}


def _authority_rows(store_path: Path, actor_id: str, subject_id: str, domains: list[str]) -> list[dict[str, Any]]:
    con = sqlite3.connect(str(store_path))
    con.row_factory = sqlite3.Row
    try:
        placeholders = ",".join("?" for _ in domains)
        rows = con.execute(
            "SELECT grant_id,actor_id,subject_id,domain_id,capability,status FROM authority_grants WHERE actor_id=? AND subject_id=? AND domain_id IN (" + placeholders + ")",
            (actor_id, subject_id, *domains),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def _load_manifest(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest.lower() != MANIFEST_SHA256.lower():
        raise ValueError("SELECTED_MANIFEST_HASH_MISMATCH")
    value = json.loads(data.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("SELECTED_MANIFEST_NOT_OBJECT")
    return value


def _load_components():
    if str(CANONICAL_ROOT) not in sys.path:
        sys.path.insert(0, str(CANONICAL_ROOT))
    from src.bootstrap.current_state_runtime_attachment import build_attached_current_source_state_bundle, inspect_runtime_attachment
    from src.bootstrap.runtime_epoch_attachment_projection import project_runtime_epoch_to_attachment
    return project_runtime_epoch_to_attachment, inspect_runtime_attachment, build_attached_current_source_state_bundle


def _run_scope(manifest: dict[str, Any], privacy_classes: list[str]) -> dict[str, Any]:
    project, inspect, build = _load_components()
    projection = project(manifest, privacy_classes=privacy_classes)
    out: dict[str, Any] = {"privacy_classes": privacy_classes, "projection_status": projection.get("status")}
    attachment = projection.get("attachment_manifest")
    if not attachment:
        return out
    inspected = inspect(attachment)
    out["inspection_status"] = inspected.get("status")
    bundle = build(attachment)
    out["source_bundle_status"] = bundle.get("status")
    out["source_bundle_reason"] = bundle.get("reason")
    if bundle.get("status") != "PASS":
        return out
    frontier_count = sum(len(domain.get("object_refs", [])) for domain in bundle.get("frontier_projection", {}).get("domains", []))
    out.update({
        "source_state_ref": bundle.get("source_state_ref"),
        "snapshot_scope": bundle.get("snapshot", {}).get("scope"),
        "sqlite_atomic": bundle.get("snapshot", {}).get("sqlite_atomic"),
        "cross_source_atomic": bundle.get("snapshot", {}).get("cross_source_atomic"),
        "authoritative": bundle.get("authoritative"),
        "read_only": bundle.get("read_only"),
        "frontier_count": frontier_count,
        "task_count": len(bundle.get("task_records", [])),
        "lease_count": len(bundle.get("lease_records", [])),
        "schedule_count": len(bundle.get("schedule_results", [])),
        "authority_decisions": [
            {"frontier_id": row.get("frontier_id"), "decision": row.get("decision"), "grant_refs": row.get("grant_refs", [])}
            for row in bundle.get("authority_decisions", [])
        ],
    })
    return out


def run_live(manifest_path: str | Path) -> dict[str, Any]:
    manifest_path = Path(manifest_path)
    try:
        manifest = _load_manifest(manifest_path)
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _fail("SELECTED_MANIFEST_UNAVAILABLE_OR_INVALID", detail=str(exc))
    pins = verify_source_pins()
    if pins.get("status") != "PASS":
        return pins
    scope = manifest.get("scope") or {}
    store_path = Path((manifest.get("brain_store") or {}).get("path", ""))
    try:
        rows = _authority_rows(store_path, scope["actor_id"], scope["subject_id"], scope["domains"])
    except (OSError, sqlite3.Error, KeyError) as exc:
        return _fail("AUTHORITY_SOURCE_UNAVAILABLE", detail=type(exc).__name__)
    auth = validate_private_scope(
        privacy_classes=list(ROOT_PRIVACY),
        authority_rows=rows,
        actor_id=scope.get("actor_id", ""),
        subject_id=scope.get("subject_id", ""),
        domains=scope.get("domains", []),
    )
    if auth.get("status") != "PASS":
        return auth
    shared = _run_scope(manifest, list(SHARED_PRIVACY))
    root_scoped = _run_scope(manifest, list(ROOT_PRIVACY))
    if root_scoped.get("source_bundle_status") != "PASS":
        return _fail("ROOT_SCOPED_SOURCE_BUNDLE_FAILED", detail=root_scoped)
    return {
        "status": "PASS_WITH_PB_PROTECTED_CURRENTNESS_GATE",
        "schema": SCHEMA,
        "manifest_path": str(manifest_path),
        "manifest_sha256": MANIFEST_SHA256,
        "privacy_contract": {
            "shared_default": shared,
            "root_scoped": root_scoped,
            "private_root_not_added_to_shared_default": True,
            "scope_basis": auth,
        },
        "currentness": {
            "structural_attachment": "PASS",
            "bounded_source_bundle": "PASS",
            "authoritative": False,
            "cross_source_atomic": False,
            "generation": manifest.get("generation_ref"),
            "namespace": manifest.get("namespace"),
            "root_currentness": "NOT_ESTABLISHED",
            "r008": "UNKNOWN_NOT_EMPTY_NOT_RERUN",
        },
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
        "protected_payloads_in_receipt": False,
        "rollback": "Remove this additive scoped projection and receipt only; preserve PB runtime, Store, claims, scheduler and selector.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    result = run_live(args.manifest)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result.get("status", "").startswith("PASS") else 2


if __name__ == "__main__":
    raise SystemExit(main())
