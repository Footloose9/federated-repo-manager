# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/persistent_hive_execution.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from .configured_hive_provider import (
    ProviderExecutionPolicy,
    execute_configured_hive_capsule,
)
from .frontier_evaluation_result import parse_frontier_evaluation_answer
from .local_coordination_bridge import LocalCoordinationBridge
from .worker_presence_enforcement import (
    emit_enforced_work_intent,
    prepare_enforced_work_intent,
)
from .worker_presence_sidecar import register_or_refresh_sidecar_presence
from .sqlite_store import ProjectBrainStore

SCHEMA = "PB_PERSISTENT_HIVE_EXECUTION_CYCLE_V1"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _event_id(kind: str, basis: Mapping[str, Any]) -> str:
    return "PB_COORD_EVENT:" + hashlib.sha256(
        _canonical({"kind": kind, **dict(basis)}).encode("utf-8")
    ).hexdigest()
def materialize_exact_capsule_context(
    *,
    capsule: Mapping[str, Any],
    brain_store_path: Path,
) -> list[dict[str, Any]]:
    envelope = capsule.get("context_envelope") or {}
    domain_id = envelope.get("domain_id")
    refs = envelope.get("context_refs") or []
    if not isinstance(domain_id, str) or not domain_id:
        raise ValueError("CONTEXT_DOMAIN_REQUIRED")
    if not isinstance(refs, list) or not refs:
        raise ValueError("CONTEXT_REFS_REQUIRED")
    store = ProjectBrainStore(str(brain_store_path))
    items: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, str) or not ref:
            raise ValueError("CONTEXT_REF_INVALID")
        event = store.get_event(ref)
        if isinstance(event, Mapping):
            content = _canonical(event)
            resolution = "EXACT_EVENT"
        else:
            content = _canonical(
                {
                    "reference": ref,
                    "resolution": "SYMBOLIC_EXACT_REF",
                    "note": "No broader search performed.",
                }
            )
            resolution = "SYMBOLIC_EXACT_REF"
        items.append(
            {
                "domain_id": domain_id,
                "privacy_class": "PROJECT_PRIVATE",
                "source_ids": [ref],
                "content": content,
                "resolution": resolution,
            }
        )
    return items


def _command_resolver(repo_root: Path):
    root = repo_root.resolve()

    def resolve(endpoint_ref: str) -> Sequence[str]:
        prefix = "JSON_STDIO:"
        if not isinstance(endpoint_ref, str) or not endpoint_ref.startswith(prefix):
            raise ValueError("UNSUPPORTED_PROVIDER_ENDPOINT_REF")
        relative = endpoint_ref[len(prefix) :]
        if not relative:
            raise ValueError("PROVIDER_ENDPOINT_PATH_REQUIRED")
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise ValueError("PROVIDER_ENDPOINT_OUTSIDE_REPO") from exc
        if not target.is_file():
            raise ValueError("PROVIDER_ENDPOINT_NOT_FOUND")
        return [sys.executable, str(target)]

    return resolve
def _is_frontier(capsule: Mapping[str, Any]) -> bool:
    return (
        capsule.get("service_function") == "FRONTIER_EVALUATION"
        or capsule.get("temporary_role") == "FRONTIER_EVALUATOR"
    )


def _already_terminal(
    projection: Mapping[str, Any],
    *,
    work_id: str,
    session_id: str,
) -> bool:
    return any(
        isinstance(row, Mapping)
        and row.get("state") == "COMPLETE"
        and row.get("work_id") == work_id
        and row.get("session_id") == session_id
        for row in projection.get("terminal_work") or []
    )


def _already_active(
    projection: Mapping[str, Any],
    *,
    work_id: str,
    session_id: str,
) -> bool:
    return any(
        isinstance(row, Mapping)
        and row.get("work_id") == work_id
        and row.get("session_id") == session_id
        for row in projection.get("active_work_intents") or []
    )


def _emit_coordination_event(
    *,
    bridge: LocalCoordinationBridge,
    capsule: Mapping[str, Any],
    event_type: str,
    summary: str,
    source_refs: list[str],
) -> dict[str, Any]:
    now = _utc_now()
    basis = {
        "event_type": event_type,
        "session_id": capsule["session_id"],
        "work_id": capsule["work_id"],
        "source_refs": source_refs,
        "summary": summary,
    }
    event = {
        "schema": "PB_SESSION_COORDINATION_EVENT_V1",
        "event_id": _event_id(event_type, basis),
        "event_type": event_type,
        "session_id": capsule["session_id"],
        "process_id": capsule["process_id"],
        "work_id": capsule["work_id"],
        "observed_main_ref": capsule.get("current_main_ref"),
        "emitted_at_utc": now,
        "source_refs": source_refs,
        "collision_scopes": list(capsule.get("collision_scopes") or []),
        "summary": summary,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    if event_type == "WORK_COMPLETE":
        event["reselection_required"] = True
    return bridge.emit(event)
def execute_persistent_hive_capsules(
    *,
    capsules: Sequence[Mapping[str, Any]],
    brain_store_path: Path,
    worker_presence_store_path: Path,
    provider_registry_path: Path,
    provider_id: str | None,
    repo_root: Path,
    result_dir: Path,
    frontier_result_dir: Path,
    subject_id: str,
    max_executions: int = 1,
    policy: ProviderExecutionPolicy = ProviderExecutionPolicy(),
) -> dict[str, Any]:
    if not isinstance(max_executions, int) or isinstance(max_executions, bool) or max_executions < 0:
        raise ValueError("MAX_EXECUTIONS_INVALID")
    result_dir.mkdir(parents=True, exist_ok=True)
    frontier_result_dir.mkdir(parents=True, exist_ok=True)
    bridge = LocalCoordinationBridge(str(brain_store_path))
    command_resolver = _command_resolver(repo_root)

    attempted = 0
    completed = 0
    ready_for_validation = 0
    skipped = 0
    work_intent_count = 0
    provider_call_count = 0
    budget_exhausted = False
    rows: list[dict[str, Any]] = []

    for capsule in capsules:
        if attempted >= max_executions:
            budget_exhausted = True
            break
        if not isinstance(capsule, Mapping) or capsule.get("status") != "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR":
            continue
        work_id = capsule.get("work_id")
        session_id = capsule.get("session_id")
        process_id = capsule.get("process_id")
        worker_id = capsule.get("worker_id")
        if not all(isinstance(x, str) and x for x in (work_id, session_id, process_id, worker_id)):
            rows.append({"status": "FAIL_CLOSED", "reason": "CAPSULE_IDENTITY_INVALID"})
            continue

        snapshot = bridge.snapshot()
        projection = snapshot.get("projection") or {}
        if _already_terminal(projection, work_id=work_id, session_id=session_id):
            skipped += 1
            rows.append({"work_id": work_id, "status": "ALREADY_COMPLETE"})
            continue

        attempted += 1
        now = datetime.now(timezone.utc)
        frontier = _is_frontier(capsule)
        capabilities = list(capsule.get("supported_capabilities") or [])
        presence = register_or_refresh_sidecar_presence(
            worker_presence_store_path,
            worker_check_in={
                "worker_id": worker_id,
                "session_id": session_id,
                "process_id": process_id,
                "domain_scope": [capsule["context_envelope"]["domain_id"]],
                "supported_capabilities": capabilities,
                "authority_granted": False,
            },
            subject_id=subject_id,
            domain_id=str(capsule["context_envelope"]["domain_id"]),
            heartbeat_at_utc=now.isoformat().replace("+00:00", "Z"),
            expires_at_utc=(now + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
            max_active_batons=1,
            max_mutating_batons=0 if frontier else 1,
            source_class="LOCAL_HIVE_PERSISTENT_EXECUTOR",
        )

        if not _already_active(projection, work_id=work_id, session_id=session_id):
            nowz = _utc_now()
            intent_basis = {
                "session_id": session_id,
                "work_id": work_id,
                "capsule_id": capsule.get("capsule_id"),
                "emitted_at_utc": nowz,
            }
            intent = {
                "schema": "PB_SESSION_COORDINATION_EVENT_V1",
                "event_id": _event_id("WORK_INTENT", intent_basis),
                "event_type": "WORK_INTENT",
                "session_id": session_id,
                "process_id": process_id,
                "work_id": work_id,
                "observed_main_ref": capsule.get("current_main_ref"),
                "emitted_at_utc": nowz,
                "source_refs": [
                    str(capsule.get("capsule_id")),
                    str(capsule.get("catalog_id")),
                ],
                "collision_scopes": list(capsule.get("collision_scopes") or []),
                "summary": "Persistent Local Hive executor claimed the current bounded capsule for local execution.",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
            prepared = prepare_enforced_work_intent(
                work_intent_event=intent,
                now_utc=nowz,
                local_presence_store=worker_presence_store_path,
            )
            emitted = emit_enforced_work_intent(bridge=bridge, prepared=prepared)
            if emitted.get("status") != "PASS":
                rows.append(
                    {
                        "work_id": work_id,
                        "status": "FAIL_CLOSED",
                        "reason": "WORK_INTENT_EMIT_FAILED",
                        "presence_ref": presence.get("presence_ref"),
                        "intent_result": emitted,
                    }
                )
                continue
            work_intent_count += 1

        try:
            context_items = materialize_exact_capsule_context(
                capsule=capsule,
                brain_store_path=brain_store_path,
            )
        except Exception as exc:
            rows.append(
                {
                    "work_id": work_id,
                    "status": "FAIL_CLOSED",
                    "reason": "CONTEXT_MATERIALIZATION_FAILED",
                    "error_class": type(exc).__name__,
                }
            )
            continue

        provider_call_count += 1
        result = execute_configured_hive_capsule(
            registry_path=provider_registry_path,
            provider_id=provider_id,
            capsule=capsule,
            subject_id=subject_id,
            context_items=context_items,
            command_resolver=command_resolver,
            usage={"requests_last_hour": 0, "cost_usd_today": 0.0},
            policy=policy,
        )
        result_path = result_dir / (str(capsule["capsule_id"]).replace(":", "_") + ".json")
        _atomic_json(result_path, result)

        row: dict[str, Any] = {
            "work_id": work_id,
            "capsule_id": capsule.get("capsule_id"),
            "provider_status": result.get("status"),
            "result_path": str(result_path),
            "presence_ref": presence.get("presence_ref"),
        }
        if result.get("status") != "READY_FOR_VALIDATION":
            row.update({"status": "FAIL_CLOSED", "reason": result.get("reason")})
            rows.append(row)
            continue

        ready_for_validation += 1
        execution = result.get("execution_result") or {}
        if not frontier:
            row["status"] = "READY_FOR_VALIDATION"
            rows.append(row)
            continue

        parsed = parse_frontier_evaluation_answer(
            answer=str(execution.get("answer") or ""),
            work_id=work_id,
            allowed_provenance_refs=list(capsule["context_envelope"].get("context_refs") or []),
        )
        frontier_path = frontier_result_dir / (work_id.replace(":", "_") + ".json")
        _atomic_json(frontier_path, parsed)
        row["frontier_result_path"] = str(frontier_path)
        if parsed.get("status") != "PASS":
            row.update({"status": "VALIDATION_FAILED", "reason": parsed.get("reason")})
            rows.append(row)
            continue

        digest = hashlib.sha256(frontier_path.read_bytes()).hexdigest()
        source_refs = [
            str(capsule.get("capsule_id")),
            "LOCAL_FRONTIER_RESULT_SHA256:" + digest,
        ] + list(parsed.get("provenance_refs") or [])
        cp = _emit_coordination_event(
            bridge=bridge,
            capsule=capsule,
            event_type="CHECKPOINT_PUBLISHED",
            summary="Validated local frontier evaluation result published.",
            source_refs=source_refs,
        )
        wc = _emit_coordination_event(
            bridge=bridge,
            capsule=capsule,
            event_type="WORK_COMPLETE",
            summary="Local frontier evaluation complete; structured result is ready for replenishment.",
            source_refs=source_refs,
        )
        if cp.get("status") != "PASS" or wc.get("status") != "PASS":
            row.update({"status": "FAIL_CLOSED", "reason": "COMPLETION_EVENT_EMIT_FAILED"})
            rows.append(row)
            continue
        completed += 1
        row["status"] = "COMPLETE"
        rows.append(row)

    success_states = {"COMPLETE", "READY_FOR_VALIDATION", "ALREADY_COMPLETE"}
    if attempted == 0 and budget_exhausted:
        status = "EXECUTION_BUDGET_EXHAUSTED"
    elif attempted == 0:
        status = "NO_WORK"
    elif all(row.get("status") in success_states for row in rows):
        status = "PASS"
    else:
        status = "DEGRADED"
    return {
        "schema": SCHEMA,
        "status": status,
        "attempted_count": attempted,
        "completed_count": completed,
        "ready_for_validation_count": ready_for_validation,
        "skipped_count": skipped,
        "results": rows,
        "provider_call_count": provider_call_count,
        "provider_calls_performed": provider_call_count > 0,
        "work_intent_count": work_intent_count,
        "durable_work_intents_emitted": work_intent_count > 0,
        "execution_budget_exhausted": budget_exhausted,
        "portfolio_exhaustion_proven": False,
        "promotion_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
