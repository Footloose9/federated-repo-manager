# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/current_source_state_bundle.py
# Only import paths (if any) are changed to the FU coordination package (S6 assimilation).
import hashlib
import json
from copy import deepcopy
from pathlib import Path

from .frontier_authority import evaluate_frontier_capability

SCHEMA = "PB_CURRENT_SOURCE_STATE_BUNDLE_V1"
FAIL_CLOSED = "FAIL_CLOSED"
ACTIVE_CLAIM_STATES = {"CLAIMED", "ACTIVE", "RESULT_READY", "VALIDATING", "INTEGRATING"}
DEFAULT_PRIVACY = ("PROJECT_PRIVATE", "SHARED_EXPLICIT", "PUBLIC")


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_ref(prefix, value):
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"


def _fail(reason, **extra):
    return {"status": FAIL_CLOSED, "schema": SCHEMA, "reason": reason, **extra}


def _read_claim_bytes(path):
    p = Path(path)
    try:
        data = p.read_bytes()
    except (OSError, TypeError, ValueError):
        return _fail("CLAIM_STATE_UNAVAILABLE")
    try:
        state = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _fail("CLAIM_STATE_INVALID_JSON")
    if (
        not isinstance(state, dict)
        or state.get("schema") != "HF_TASK_CLAIM_STATE_V1"
        or not isinstance(state.get("state_version"), int)
        or not isinstance(state.get("tasks"), list)
    ):
        return _fail("CLAIM_STATE_SCHEMA_MISMATCH")
    return {
        "status": "PASS",
        "state": state,
        "bytes_sha256": hashlib.sha256(data).hexdigest(),
        "byte_size": len(data),
    }


def _decode_object(row):
    obj = json.loads(row["payload_json"])
    obj["_state_version"] = row["state_version"]
    return obj


def _rows_for_scope(con, *, subject_id, domains, privacy_classes):
    domain_values = sorted(set(domains or []))
    privacy_values = sorted(set(privacy_classes or DEFAULT_PRIVACY))
    if not subject_id or not domain_values:
        raise ValueError("scope_required")
    types = ["GOAL", "DEPENDENCY", "FRONTIER_ITEM", "TASK", "LEASE"]
    sql = (
        "SELECT object_id,object_type,subject_id,domain_id,privacy_class,epistemic_class,"
        "payload_json,state_version,supersedes,created_at_utc,updated_at_utc FROM objects "
        "WHERE subject_id=? AND domain_id IN (" + ",".join("?" for _ in domain_values) + ") "
        "AND object_type IN (" + ",".join("?" for _ in types) + ") "
        "AND privacy_class IN (" + ",".join("?" for _ in privacy_values) + ") ORDER BY object_id"
    )
    params = [subject_id, *domain_values, *types, *privacy_values]
    return con.execute(sql, tuple(params)).fetchall()


def _authority_rows(con, *, actor_id, subject_id, domains):
    domain_values = sorted(set(domains or []))
    sql = (
        "SELECT grant_id,actor_id,subject_id,domain_id,capability,authorized_by,status,"
        "created_at_utc,revoked_at_utc,revoked_by FROM authority_grants "
        "WHERE actor_id=? AND subject_id=? AND domain_id IN (" + ",".join("?" for _ in domain_values) + ") "
        "ORDER BY grant_id"
    )
    return con.execute(sql, tuple([actor_id, subject_id, *domain_values])).fetchall()


def _project(objects, object_type, schema, fields):
    by_domain = {}
    for obj in objects:
        if obj.get("object_type") != object_type:
            continue
        row = {key: deepcopy(obj.get(key)) for key in fields}
        row["object_id"] = obj["object_id"]
        row["state_version"] = obj["_state_version"]
        by_domain.setdefault(obj["domain_id"], []).append(row)
    return {
        "schema": schema,
        "domains": [
            {"domain_id": domain_id, "object_refs": sorted(rows, key=lambda x: x["object_id"])}
            for domain_id, rows in sorted(by_domain.items())
        ],
    }


def _schedule_index(schedule_results):
    if not isinstance(schedule_results, list):
        return _fail("SCHEDULE_RESULTS_UNAVAILABLE")
    out = {}
    for row in schedule_results:
        frontier_id = (row.get("frontier_item") or {}).get("object_id") or row.get("frontier_id")
        if not frontier_id:
            return _fail("SCHEDULE_RESULT_FRONTIER_ID_REQUIRED")
        if frontier_id in out:
            return _fail("DUPLICATE_SCHEDULE_RESULT", frontier_id=frontier_id)
        out[frontier_id] = deepcopy(row)
    return {"status": "PASS", "index": out}


def _authority_for_frontier(*, frontier_id, schedule, authority_rows, authority_state_ref):
    item = schedule.get("frontier_item") or {}
    caps = item.get("capability_requirements")
    if caps is None and item.get("required_capability"):
        caps = [item["required_capability"]]
    if not isinstance(caps, list) or not caps or any(not isinstance(c, str) or not c for c in caps):
        return _fail("CURRENT_AUTHORITY_CAPABILITY_SCOPE_UNRESOLVED", frontier_id=frontier_id)

    per_capability = []
    aggregate_refs = []
    aggregate = "ALLOW"
    for capability in sorted(set(caps)):
        decision = evaluate_frontier_capability(
            frontier=item,
            semantic_capability=capability,
            authority_rows=authority_rows,
        )
        if decision.get("status") != "PASS":
            return _fail(
                "CURRENT_FRONTIER_AUTHORITY_EVALUATION_FAILED",
                frontier_id=frontier_id,
                semantic_capability=capability,
                detail=decision,
            )
        if decision["decision"] != "ALLOW":
            aggregate = "DENY"
        aggregate_refs.extend(decision["grant_refs"])
        per_capability.append({
            "capability": capability,
            "decision": decision["decision"],
            "reason_code": decision["reason_code"],
            "authority_scope": decision["authority_scope"],
            "bounded_capability": decision["bounded_capability"],
            "grant_refs": decision["grant_refs"],
        })
    return {
        "status": "PASS",
        "decision": {
            "frontier_id": frontier_id,
            "decision": aggregate,
            "grant_refs": sorted(set(aggregate_refs)),
            "capability_decisions": per_capability,
            "state_ref": authority_state_ref,
            "evaluation": "FRESH_READ_ONLY_CURRENT_AUTHORITY",
            "persisted_authority_snapshot_used": False,
        },
    }


def build_current_source_state_bundle(
    store,
    *,
    canonical_main_ref,
    actor_id,
    subject_id,
    domains,
    claim_state_path,
    schedule_results,
    privacy_classes=None,
    generated_at_utc=None,
):
    """Build a bounded, read-only current source-state bundle.

    SQLite state is read under one transaction. The external claim-state file is
    read immediately before and again while that transaction is open. A changed,
    unavailable, or malformed claim state fails closed. No TASK/CLAIM/LEASE or
    authority state is created or mutated.
    """
    if not canonical_main_ref:
        return _fail("CANONICAL_MAIN_REF_REQUIRED")
    if not all((actor_id, subject_id)) or not domains:
        return _fail("CURRENT_SCOPE_REQUIRED")

    schedules = _schedule_index(schedule_results)
    if schedules["status"] != "PASS":
        return schedules

    claim_before = _read_claim_bytes(claim_state_path)
    if claim_before["status"] != "PASS":
        return claim_before

    con = store.connection_factory(store.path)
    try:
        con.row_factory = __import__("sqlite3").Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")

        schema_row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if not schema_row:
            return _fail("DURABLE_STORE_NOT_INITIALIZED")
        schema_version = int(schema_row["value"])

        object_rows = _rows_for_scope(
            con, subject_id=subject_id, domains=domains, privacy_classes=privacy_classes
        )
        objects = [_decode_object(row) for row in object_rows]
        authority_rows_raw = _authority_rows(
            con, actor_id=actor_id, subject_id=subject_id, domains=domains
        )
        authority_rows = [dict(row) for row in authority_rows_raw]

        retrieve_authority = []
        for domain_id in sorted(set(domains)):
            refs = sorted(
                row["grant_id"] for row in authority_rows
                if row["domain_id"] == domain_id
                and row["capability"] == "RETRIEVE"
                and row["status"] == "ACTIVE"
            )
            retrieve_authority.append({
                "domain_id": domain_id,
                "decision": "ALLOW" if refs else "DENY",
                "reason_code": "ACTIVE_EXPLICIT_GRANT" if refs else "MISSING_ACTIVE_EXPLICIT_GRANT",
                "grant_refs": refs,
            })
        denied_domains = [row["domain_id"] for row in retrieve_authority if row["decision"] != "ALLOW"]
        if denied_domains:
            return _fail("CURRENT_RETRIEVE_AUTHORITY_REQUIRED", domains=denied_domains)

        claim_during = _read_claim_bytes(claim_state_path)
        if claim_during["status"] != "PASS":
            return claim_during
        if (
            claim_before["bytes_sha256"] != claim_during["bytes_sha256"]
            or claim_before["byte_size"] != claim_during["byte_size"]
        ):
            return _fail("CLAIM_STATE_CHANGED_DURING_SNAPSHOT")

        durable_scope = {
            "schema_version": schema_version,
            "subject_id": subject_id,
            "domains": sorted(set(domains)),
            "privacy_classes": sorted(set(privacy_classes or DEFAULT_PRIVACY)),
            "objects": [dict(row) for row in object_rows],
            "authority_grants": authority_rows,
        }
        sqlite_snapshot_ref = stable_ref("PB_SQLITE_SCOPED_SNAPSHOT_V1", durable_scope)

        frontier_projection = _project(
            objects,
            "FRONTIER_ITEM",
            "PB_FRONTIER_PROJECTION_V1",
            ("frontier_kind", "frontier_status", "goal_refs", "dependency_refs", "value_vector"),
        )
        dependency_projection = _project(
            objects,
            "DEPENDENCY",
            "PB_DEPENDENCY_PROJECTION_V1",
            ("dependency_kind", "dependency_status", "target_object_ids", "requires", "satisfaction_mode"),
        )
        task_records = sorted(
            [deepcopy(obj) for obj in objects if obj.get("object_type") == "TASK"],
            key=lambda x: x["object_id"],
        )
        lease_records = sorted(
            [deepcopy(obj) for obj in objects if obj.get("object_type") == "LEASE" and obj.get("lease_class") == "WORK_ITEM"],
            key=lambda x: x["object_id"],
        )

        frontier_versions = {
            item["object_id"]: item["state_version"]
            for domain in frontier_projection["domains"] for item in domain["object_refs"]
        }
        for frontier_id, schedule in schedules["index"].items():
            scheduled_item = schedule.get("frontier_item") or {}
            if frontier_id not in frontier_versions:
                return _fail("SCHEDULE_FRONTIER_NOT_IN_CURRENT_SNAPSHOT", frontier_id=frontier_id)
            if scheduled_item.get("state_version") != frontier_versions[frontier_id]:
                return _fail("SCHEDULE_FRONTIER_VERSION_MISMATCH", frontier_id=frontier_id)

        frontier_projection_ref = stable_ref(
            "PB_FRONTIER_PROJECTION_V1", {"snapshot": sqlite_snapshot_ref, "value": frontier_projection}
        )
        dependency_projection_ref = stable_ref(
            "PB_DEPENDENCY_PROJECTION_V1", {"snapshot": sqlite_snapshot_ref, "value": dependency_projection}
        )
        scheduler_projection_ref = stable_ref(
            "PB_SCHEDULE_RESULTS_V1", {"snapshot": sqlite_snapshot_ref, "value": schedule_results}
        )
        task_state_ref = stable_ref(
            "PB_TASK_STATE_V1", {"snapshot": sqlite_snapshot_ref, "value": task_records}
        )
        claim_state = deepcopy(claim_before["state"])
        claim_state_ref = stable_ref(
            "HF_TASK_CLAIM_STATE_V1",
            {"state_version": claim_state["state_version"], "bytes_sha256": claim_before["bytes_sha256"]},
        )
        lease_state_ref = stable_ref(
            "PB_WORK_ITEM_LEASE_STATE_V1", {"snapshot": sqlite_snapshot_ref, "value": lease_records}
        )
        authority_state_ref = stable_ref(
            "PB_CURRENT_AUTHORITY_STATE_V1",
            {"snapshot": sqlite_snapshot_ref, "actor_id": actor_id, "rows": authority_rows},
        )

        authority_decisions = []
        for frontier_id, schedule in sorted(schedules["index"].items()):
            result = _authority_for_frontier(
                frontier_id=frontier_id,
                schedule=schedule,
                authority_rows=authority_rows,
                authority_state_ref=authority_state_ref,
            )
            if result["status"] != "PASS":
                return result
            authority_decisions.append(result["decision"])

        source_refs = {
            "canonical_main": canonical_main_ref,
            "frontier_projection": frontier_projection_ref,
            "scheduler_projection": scheduler_projection_ref,
            "task_state": task_state_ref,
            "claim_state": claim_state_ref,
            "lease_state": lease_state_ref,
            "authority_state": authority_state_ref,
        }
        source_state_ref = stable_ref("PB_CURRENT_SOURCE_STATE_V1", source_refs)

        bundle = {
            "status": "PASS",
            "schema": SCHEMA,
            "authoritative": False,
            "read_only": True,
            "rebuildable": True,
            "canonical_main_ref": canonical_main_ref,
            "source_state_ref": source_state_ref,
            "source_refs": source_refs,
            "snapshot": {
                "sqlite_snapshot_ref": sqlite_snapshot_ref,
                "sqlite_atomic": True,
                "cross_source_atomic": False,
                "consistency_model": "BOUNDED_STABLE_READ_WINDOW",
                "claim_state_stable_across_sqlite_snapshot": True,
                "schema_version": schema_version,
                "scope": {
                    "subject_id": subject_id,
                    "domains": sorted(set(domains)),
                    "privacy_classes": sorted(set(privacy_classes or DEFAULT_PRIVACY)),
                },
                "limitation": "HF_TASK_CLAIM_STATE_V1 is external to SQLite; no canonical cross-store atomic transaction exists.",
            },
            "frontier_projection": frontier_projection,
            "dependency_projection": dependency_projection,
            "schedule_results": [deepcopy(schedules["index"][key]) for key in sorted(schedules["index"])],
            "task_records": task_records,
            "claim_state": claim_state,
            "lease_records": lease_records,
            "authority_projection": {
                "source": "CURRENT_DURABLE_AUTHORITY_READ_ONLY",
                "domains": retrieve_authority,
            },
            "authority_decisions": authority_decisions,
            "generated_at_utc": generated_at_utc,
            "version_metadata": {
                "sqlite_schema_version": schema_version,
                "claim_state_version": claim_state["state_version"],
            },
            "provenance": {
                "durable_store": "src.store.sqlite_store.ProjectBrainStore",
                "claim_store": "HF_TASK_CLAIM_STATE_V1 JSON",
                "frontier_projection_semantics": "src/core/frontier_projection.py",
                "dependency_semantics": "src/core/dependencies.py",
                "scheduler_semantics": "src/core/frontier_scheduler.py",
                "task_lease_semantics": "src/core/task_lease_frontier.py",
                "claim_semantics": "src/core/task_claim_controller.py",
                "current_authority_source": "authority_grants ACTIVE rows in same SQLite snapshot",
                "persisted_authority_snapshot_used": False,
            },
            "empty_state_semantics": {
                "task_records": "EXPLICIT_EMPTY_IF_ARRAY_EMPTY",
                "claim_state": "EXPLICIT_EMPTY_IF_SCHEMA_VALID_AND_TASKS_EMPTY",
                "lease_records": "EXPLICIT_EMPTY_IF_ARRAY_EMPTY",
                "unavailable": "FAIL_CLOSED",
            },
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
        return bundle
    except Exception as exc:
        return _fail("CURRENT_SOURCE_STATE_READ_FAILED", error_type=type(exc).__name__)
    finally:
        try:
            con.rollback()
        finally:
            con.close()
