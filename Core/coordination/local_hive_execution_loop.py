# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/local_hive_execution_loop.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .hive_capsule_executor import execute_hive_capsule
from .worker_presence_sidecar import register_or_refresh_sidecar_presence
from .worker_interface import ModelProvider

SCHEMA = "PB_LOCAL_HIVE_PROVIDER_EXECUTION_LOOP_V1"

def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()

def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
def _presence_check_in(capsule: Mapping[str, Any]) -> dict[str, Any]:
    envelope = capsule["context_envelope"]
    return {
        "worker_id": capsule["worker_id"],
        "session_id": capsule["session_id"],
        "process_id": capsule["process_id"],
        "domain_scope": [envelope["domain_id"]],
        "supported_capabilities": list(capsule.get("supported_capabilities") or []),
        "authority_granted": False,
    }

def execute_provider_capsules(
    *,
    capsules: Sequence[Mapping[str, Any]],
    provider: ModelProvider,
    subject_id: str,
    context_materializer: Callable[[Mapping[str, Any]], Sequence[Mapping[str, Any]]],
    result_dir: Path,
    worker_presence_store_path: Path | None = None,
    presence_ttl_seconds: int = 180,
    max_executions: int | None = None,
) -> dict[str, Any]:
    if max_executions is not None and max_executions < 0:
        raise ValueError("MAX_EXECUTIONS_INVALID")
    result_dir = result_dir.resolve()
    result_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    attempted = 0
    succeeded = 0
    for capsule in capsules:
        if max_executions is not None and attempted >= max_executions:
            break
        if capsule.get("status") != "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR":
            continue
        attempted += 1
        now = _utc_now()
        presence = None
        if worker_presence_store_path is not None:
            presence = register_or_refresh_sidecar_presence(
                worker_presence_store_path,
                worker_check_in=_presence_check_in(capsule),
                subject_id=subject_id,
                domain_id=str(capsule["context_envelope"]["domain_id"]),
                heartbeat_at_utc=now.isoformat().replace("+00:00", "Z"),
                expires_at_utc=(now + timedelta(seconds=presence_ttl_seconds)).isoformat().replace("+00:00", "Z"),
                source_class="LOCAL_HIVE_PROVIDER_WORKER",
            )
        try:
            context_items = list(context_materializer(capsule))
            result = execute_hive_capsule(
                provider=provider,
                capsule=capsule,
                subject_id=subject_id,
                context_items=context_items,
            )
        except Exception as exc:
            result = {
                "schema": "PB_LOCAL_HIVE_EXECUTION_RESULT_V1",
                "status": "FAIL_CLOSED",
                "reason": "EXECUTION_LOOP_FAILED",
                "error_class": type(exc).__name__,
                "error": str(exc),
                "execution_performed": False,
                "authority_granted": False,
                "authority_effect": "NONE",
                "control_plane_effect": "EXECUTION_RESULT_ONLY",
            }
        if presence is not None:
            result["worker_presence_ref"] = presence["presence_ref"]
        result["capsule_id"] = capsule.get("capsule_id")
        result["work_id"] = capsule.get("work_id")
        result_path = result_dir / (str(capsule["capsule_id"]).replace(":", "_") + ".json")
        _atomic_json(result_path, result)
        results.append({
            "capsule_id": capsule["capsule_id"],
            "work_id": capsule["work_id"],
            "status": result.get("status"),
            "result_path": str(result_path),
        })
        if result.get("status") == "READY_FOR_VALIDATION":
            succeeded += 1

    basis = {"attempted": attempted, "succeeded": succeeded, "results": results}
    return {
        "schema": SCHEMA,
        "status": "PASS" if attempted == succeeded else ("DEGRADED" if attempted else "NO_WORK"),
        "execution_loop_ref": _stable("PB_LOCAL_HIVE_PROVIDER_EXECUTION_LOOP", basis),
        "attempted_count": attempted,
        "ready_for_validation_count": succeeded,
        "results": results,
        "provider_calls_performed": attempted > 0,
        "subprocesses_started": attempted > 0,
        "durable_work_intents_emitted": False,
        "promotion_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "EXECUTION_RESULT_ONLY",
    }
