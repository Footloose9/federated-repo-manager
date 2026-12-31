# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/local_hive_service.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .runtime_epoch_attachment_projection import (
    validate_epoch_manifest_for_attachment,
)
from .local_coordination_bridge import LocalCoordinationBridge
from .configured_hive_provider import (
    ProviderExecutionPolicy,
    execute_configured_hive_capsule,
)
from .local_hive_supervisor import plan_local_hive
from .hive_catalog_source_guard import guard_hive_catalog_source
from .windows_host_resources import (
    observe_windows_host_resources,
    evaluate_hive_measured_resource_admission,
)
from .completion_replenishment_driver import (
    replenish_catalog_from_terminal_projection,
)
from .persistent_hive_execution import execute_persistent_hive_capsules
from .portfolio_intent_liveness import project_portfolio_intent_liveness
from .worker_presence import current_worker_registry
from .worker_presence_sidecar import current_sidecar_worker_registry
from .universal_worker_presence import (
    project_universal_worker_presence,
    universal_presence_as_worker_registry,
)
from .sqlite_store import ProjectBrainStore

SCHEMA = "PB_LOCAL_HIVE_SERVICE_CYCLE_V1"
STATE_SCHEMA = "PB_LOCAL_HIVE_SERVICE_STATE_V1"
HEARTBEAT_SCHEMA = "PB_LOCAL_HIVE_HEARTBEAT_V1"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stable(prefix: str, value: Any) -> str:
    return prefix + ":" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("JSON_DOCUMENT_NOT_OBJECT")
    return value


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    encoded = json.dumps(value, indent=2, sort_keys=True) + "\n"
    tmp.write_text(encoded, encoding="utf-8", newline="\n")
    try:
        os.replace(tmp, path)
    except PermissionError:
        with path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            tmp.unlink()
        except OSError:
            pass


def _publish_bound_catalog(
    *,
    catalog: Mapping[str, Any],
    catalog_path: Path,
    catalog_binding_path: Path | None,
    current_main_ref: str,
) -> Path:
    if catalog_binding_path is None:
        _atomic_json(catalog_path, catalog)
        return catalog_path
    binding = _load_json(catalog_binding_path)
    if binding.get("schema") != "PB_LOCAL_HIVE_CATALOG_BINDING_V1" or binding.get("status") != "ACTIVE":
        raise ValueError("CATALOG_BINDING_INVALID")
    if binding.get("current_main_ref") != current_main_ref:
        raise ValueError("CATALOG_BINDING_MAIN_REF_MISMATCH")
    if Path(str(binding.get("catalog_path") or "")).resolve() != catalog_path.resolve():
        raise ValueError("CATALOG_BINDING_PATH_MISMATCH")
    catalog_id = catalog.get("catalog_id")
    if not isinstance(catalog_id, str) or not catalog_id:
        raise ValueError("CATALOG_ID_REQUIRED")
    target = catalog_path.parent / (catalog_id.replace(":", "_") + ".json")
    _atomic_json(target, catalog)
    successor = dict(binding)
    successor["catalog_id"] = catalog_id
    successor["catalog_path"] = str(target)
    successor["current_main_ref"] = current_main_ref
    _atomic_json(catalog_binding_path, successor)
    return target


def _load_sequence(state_path: Path) -> int:
    if not state_path.is_file():
        return 0
    try:
        state = _load_json(state_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return 0
    value = state.get("cycle_sequence")
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _load_frontier_results(frontier_result_dir: Path) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    if not frontier_result_dir.is_dir():
        return results
    for path in sorted(frontier_result_dir.glob("*.json")):
        try:
            value = _load_json(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        work_id = value.get("work_id")
        if (
            value.get("schema") == "PB_FRONTIER_EVALUATION_RESULT_V1"
            and value.get("status") == "PASS"
            and isinstance(work_id, str)
            and work_id
        ):
            results[work_id] = value
    return results


def _retire_stale_capsules(
    outbox_dir: Path,
    *,
    active_capsule_ids: list[str],
    cycle_id: str,
) -> list[str]:
    """Move no-longer-current capsule files to an audit archive.

    Retirement is non-destructive: stale capsules are moved under
    outbox/retired/<cycle>/ rather than deleted.
    """
    if not outbox_dir.is_dir():
        return []
    active_names = {
        capsule_id.replace(":", "_") + ".json"
        for capsule_id in active_capsule_ids
        if isinstance(capsule_id, str) and capsule_id
    }
    retired_dir = outbox_dir / "retired" / cycle_id.replace(":", "_")
    retired: list[str] = []
    for path in sorted(outbox_dir.glob("PB_LOCAL_HIVE_WORK_CAPSULE_*.json")):
        if path.name in active_names:
            continue
        retired_dir.mkdir(parents=True, exist_ok=True)
        target = retired_dir / path.name
        if target.exists():
            target = retired_dir / (path.stem + ".retired.json")
        path.replace(target)
        retired.append(str(target))
    return retired


def run_local_hive_service_cycle(
    *,
    hive_id: str,
    runtime_manifest_path: Path,
    catalog_path: Path,
    slots_path: Path,
    state_dir: Path,
    current_main_ref: str,
    currentness_observation_path: Path | None = None,
    max_active_slots: int | None = None,
    worker_presence_store_path: Path | None = None,
    hosted_presence_attestations_path: Path | None = None,
    auto_replenish: bool = False,
    catalog_binding_path: Path | None = None,
    auto_execute: bool = False,
    provider_registry_path: Path | None = None,
    provider_id: str | None = None,
    provider_repo_root: Path | None = None,
    provider_max_executions: int = 1,
) -> dict[str, Any]:
    if not isinstance(hive_id, str) or not hive_id:
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "HIVE_ID_REQUIRED",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

    if auto_execute and (
        provider_registry_path is None
        or provider_repo_root is None
        or worker_presence_store_path is None
    ):
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "AUTO_EXECUTE_CONFIGURATION_INCOMPLETE",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    if (
        not isinstance(provider_max_executions, int)
        or isinstance(provider_max_executions, bool)
        or provider_max_executions < 0
    ):
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "PROVIDER_MAX_EXECUTIONS_INVALID",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

    manifest_doc = _load_json(runtime_manifest_path)
    validated = validate_epoch_manifest_for_attachment(manifest_doc)
    if validated.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "RUNTIME_MANIFEST_INVALID",
            "validation": validated,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    manifest = validated["manifest"]

    runtime_main_ref = manifest.get("canonical_main_ref")
    if not isinstance(runtime_main_ref, str) or not runtime_main_ref:
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "RUNTIME_CANONICAL_MAIN_REF_REQUIRED",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    if current_main_ref != runtime_main_ref:
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "HIVE_CURRENT_MAIN_RUNTIME_MISMATCH",
            "runtime_main_ref": runtime_main_ref,
            "hive_current_main_ref": current_main_ref,
            "capsule_count": 0,
            "provider_calls_performed": False,
            "durable_work_intents_emitted": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

    catalog = _load_json(catalog_path)
    if catalog_binding_path is not None:
        binding = _load_json(catalog_binding_path)
        if (
            binding.get("schema") != "PB_LOCAL_HIVE_CATALOG_BINDING_V1"
            or binding.get("status") != "ACTIVE"
        ):
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "CATALOG_BINDING_INVALID",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        if Path(str(binding.get("catalog_path") or "")).resolve() != catalog_path.resolve():
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "CATALOG_BINDING_PATH_MISMATCH",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        catalog_id = catalog.get("catalog_id")
        canonical_path = (
            catalog_path.parent / (str(catalog_id).replace(":", "_") + ".json")
            if isinstance(catalog_id, str) and catalog_id
            else catalog_path
        )
        if binding.get("catalog_id") != catalog_id or canonical_path.resolve() != catalog_path.resolve():
            # A bound Hive source must not mutate/rebind a stale catalog before
            # the separately bound source observation has been validated.
            if currentness_observation_path is not None:
                return {
                    "schema": SCHEMA,
                    "status": "FAIL_CLOSED",
                    "reason": "CATALOG_BINDING_RECONCILIATION_REQUIRED_BEFORE_WRITE",
                    "capsule_count": 0,
                    "provider_calls_performed": False,
                    "authority_effect": "NONE",
                    "control_plane_effect": "COORDINATION_ONLY",
                }
            catalog_path = _publish_bound_catalog(
                catalog=catalog,
                catalog_path=catalog_path,
                catalog_binding_path=catalog_binding_path,
                current_main_ref=current_main_ref,
            )

    catalog_main_ref = catalog.get("observed_main_ref")
    if not isinstance(catalog_main_ref, str) or not catalog_main_ref:
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "CATALOG_OBSERVED_MAIN_REF_REQUIRED",
            "capsule_count": 0,
            "provider_calls_performed": False,
            "durable_work_intents_emitted": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    if catalog_main_ref != runtime_main_ref:
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "CATALOG_RUNTIME_MAIN_MISMATCH",
            "runtime_main_ref": runtime_main_ref,
            "catalog_main_ref": catalog_main_ref,
            "catalog_id": catalog.get("catalog_id"),
            "capsule_count": 0,
            "provider_calls_performed": False,
            "durable_work_intents_emitted": False,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    slots_doc = _load_json(slots_path)
    worker_slots = slots_doc.get("worker_slots")
    if not isinstance(worker_slots, list):
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "WORKER_SLOTS_INVALID",
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

    observation = (
        _load_json(currentness_observation_path)
        if currentness_observation_path is not None
        else None
    )

    # Real Hive integration: the portfolio broker can accept an exact catalog
    # main revision without checking an independent stale source-bundle main.
    # Refuse the mismatch before coordination, planning, outbox or execution.
    if catalog_binding_path is not None:
        binding_doc = _load_json(catalog_binding_path)
        if observation is None:
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "HIVE_BOUND_CURRENT_SOURCE_OBSERVATION_REQUIRED",
                "capsule_count": 0,
                "provider_calls_performed": False,
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        source_guard = guard_hive_catalog_source(
            runtime_manifest=manifest,
            catalog=catalog,
            binding=binding_doc,
            source_observation=observation,
        )
        if source_guard.get("status") != "PASS":
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "HIVE_BOUND_CURRENT_SOURCE_UNQUALIFIED",
                "source_guard": source_guard,
                "capsule_count": 0,
                "provider_calls_performed": False,
                "durable_work_intents_emitted": False,
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }

    bridge = LocalCoordinationBridge(manifest["brain_store"]["path"])
    snap = bridge.snapshot()
    if snap.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "LIVE_COORDINATION_SNAPSHOT_FAILED",
            "coordination_snapshot": snap,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }

    state_dir = state_dir.resolve()
    now_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    if worker_presence_store_path is not None:
        local_worker_registry = current_sidecar_worker_registry(
            worker_presence_store_path,
            now_utc=now_utc,
        )
    else:
        store = ProjectBrainStore(manifest["brain_store"]["path"])
        local_worker_registry = current_worker_registry(store, now_utc=now_utc)

    hosted_attestations: list[Mapping[str, Any]] = []
    if hosted_presence_attestations_path is not None:
        hosted_doc = _load_json(hosted_presence_attestations_path)
        if hosted_doc.get("schema") != "PB_HOSTED_WORKER_PRESENCE_FEED_V1":
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "HOSTED_PRESENCE_FEED_SCHEMA_MISMATCH",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        raw_attestations = hosted_doc.get("attestations")
        if not isinstance(raw_attestations, list):
            return {
                "schema": SCHEMA,
                "status": "FAIL_CLOSED",
                "reason": "HOSTED_PRESENCE_ATTESTATIONS_INVALID",
                "authority_effect": "NONE",
                "control_plane_effect": "COORDINATION_ONLY",
            }
        hosted_attestations = [
            row for row in raw_attestations if isinstance(row, Mapping)
        ]

    universal_presence = project_universal_worker_presence(
        local_registry=local_worker_registry,
        hosted_attestations=hosted_attestations,
        now_utc=now_utc,
        coordination_projection=snap["projection"],
    )
    if universal_presence.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "UNIVERSAL_WORKER_PRESENCE_FAILED",
            "universal_worker_presence": universal_presence,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    universal_presence_path = (
        state_dir / "PB_UNIVERSAL_WORKER_PRESENCE_CURRENT.json"
    )
    _atomic_json(universal_presence_path, universal_presence)
    worker_registry = universal_presence_as_worker_registry(universal_presence)

    liveness = project_portfolio_intent_liveness(
        coordination_projection=snap["projection"],
        worker_registry=worker_registry,
    )
    if liveness.get("status") != "PASS":
        return {
            "schema": SCHEMA,
            "status": "FAIL_CLOSED",
            "reason": "PORTFOLIO_INTENT_LIVENESS_PROJECTION_FAILED",
            "liveness": liveness,
            "authority_effect": "NONE",
            "control_plane_effect": "COORDINATION_ONLY",
        }
    liveness_path = state_dir / "PB_LOCAL_HIVE_INTENT_LIVENESS_CURRENT.json"
    _atomic_json(liveness_path, liveness)

    state_path = state_dir / "PB_LOCAL_HIVE_SERVICE_STATE.json"
    sequence = _load_sequence(state_path) + 1
    cycle_id = f"PB_HIVE_CYCLE:{hive_id}:{sequence:08d}"

    plan = plan_local_hive(
        hive_id=hive_id,
        cycle_id=cycle_id,
        catalog=catalog,
        current_main_ref=current_main_ref,
        worker_slots=worker_slots,
        coordination_projection=snap["projection"],
        currentness_observation=observation,
        max_active_slots=max_active_slots,
    )

    frontier_result_dir = state_dir / "frontier-results"
    frontier_results = _load_frontier_results(frontier_result_dir)

    replenishment = {
        "schema": "PB_COMPLETION_REPLENISHMENT_DRIVER_V1",
        "status": "NOT_REQUESTED",
        "processed_completion_count": 0,
        "generated_frontier_evaluator_count": 0,
        "catalog_mutation_required": False,
        "reselection_required": False,
        "foreman_reprioritization_required": False,
        "portfolio_exhaustion_proven": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    if (
        auto_replenish
        and plan.get("status") == "PASS"
        and int(plan.get("capsule_count") or 0) == 0
        and (
            plan.get("replenishment_evaluation_required") is True
            or plan.get("frontier_evaluation_required") is True
        )
    ):
        replenishment = replenish_catalog_from_terminal_projection(
            current_catalog=catalog,
            coordination_projection=snap["projection"],
            current_main_ref=current_main_ref,
            frontier_results=frontier_results,
        )
        if replenishment.get("status") == "REFRESHED":
            catalog = deepcopy(replenishment["refreshed_catalog"])
            catalog_path = _publish_bound_catalog(
                catalog=catalog,
                catalog_path=catalog_path,
                catalog_binding_path=catalog_binding_path,
                current_main_ref=current_main_ref,
            )
            plan = plan_local_hive(
                hive_id=hive_id,
                cycle_id=cycle_id,
                catalog=catalog,
                current_main_ref=current_main_ref,
                worker_slots=worker_slots,
                coordination_projection=snap["projection"],
                currentness_observation=observation,
                max_active_slots=max_active_slots,
            )

    replenishment_path = state_dir / "PB_LOCAL_HIVE_REPLENISHMENT_CURRENT.json"
    _atomic_json(replenishment_path, replenishment)

    outbox_dir = state_dir / "outbox"
    outbox_dir.mkdir(parents=True, exist_ok=True)
    active_capsule_ids = [
        str(row.get("capsule_id"))
        for row in plan.get("capsules") or []
        if isinstance(row, Mapping)
        and isinstance(row.get("capsule_id"), str)
        and row.get("capsule_id")
    ]
    retired_capsules = _retire_stale_capsules(
        outbox_dir,
        active_capsule_ids=active_capsule_ids,
        cycle_id=cycle_id,
    )
    published_capsules: list[str] = []
    if plan.get("status") == "PASS":
        for capsule in plan.get("capsules") or []:
            capsule_id = capsule.get("capsule_id")
            if not isinstance(capsule_id, str) or not capsule_id:
                continue
            path = outbox_dir / (capsule_id.replace(":", "_") + ".json")
            if not path.is_file():
                _atomic_json(path, capsule)
            published_capsules.append(str(path))

    plan_path = state_dir / "PB_LOCAL_HIVE_PLAN_CURRENT.json"
    _atomic_json(plan_path, plan)

    execution = {
        "schema": "PB_PERSISTENT_HIVE_EXECUTION_CYCLE_V1",
        "status": "NOT_REQUESTED",
        "attempted_count": 0,
        "completed_count": 0,
        "ready_for_validation_count": 0,
        "provider_call_count": 0,
        "work_intent_count": 0,
        "provider_calls_performed": False,
        "durable_work_intents_emitted": False,
        "execution_budget_exhausted": False,
        "portfolio_exhaustion_proven": False,
        "promotion_performed": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    # Actual native execution boundary: sample the host, then admit only
    # marginal source-bound demand. Never reject a lightweight worker solely
    # for being below an arbitrary 2048 MiB free-memory threshold. Existing
    # planning-only Hive remains operational even if host telemetry is absent.
    host_resources = observe_windows_host_resources()
    resource_admission = evaluate_hive_measured_resource_admission(
        host_resources,
        capsules=plan.get("capsules") or [],
        auto_execute=auto_execute and plan.get("status") == "PASS",
        provider_max_executions=provider_max_executions,
    )
    allowed_resource_decisions = {
        "ADMIT_MEASURED",
        "ADMIT_ONE_REQUIRES_POST_EXECUTION_OBSERVATION",
    }
    resource_after_execution = None
    if auto_execute and plan.get("status") == "PASS" and plan.get("capsules"):
        if resource_admission.get("status") not in allowed_resource_decisions:
            execution["status"] = "DEFERRED_MEASURED_RESOURCE_ADMISSION"
            execution["resource_admission_status"] = resource_admission.get("status")
        else:
            execution = execute_persistent_hive_capsules(
                capsules=plan.get("capsules") or [],
                brain_store_path=Path(manifest["brain_store"]["path"]),
                worker_presence_store_path=worker_presence_store_path,
                provider_registry_path=provider_registry_path,
                provider_id=provider_id,
                repo_root=provider_repo_root,
                result_dir=state_dir / "execution-results",
                frontier_result_dir=frontier_result_dir,
                subject_id="SUBJECT:PROJECT_BRAIN_LOCAL_HIVE:001",
                max_executions=resource_admission["provider_max_executions_after_admission"],
            )
            # Actual post-run measurement even for an unestimated worker.
            # This is a bounded observation, not a reservation or extra loop.
            resource_after_execution = observe_windows_host_resources()
    resource_path = state_dir / "PB_LOCAL_HIVE_RESOURCE_ADMISSION_CURRENT.json"
    _atomic_json(resource_path, {
        "schema": "PB_LOCAL_HIVE_RESOURCE_ADMISSION_CYCLE_V1",
        "hive_id": hive_id,
        "cycle_id": cycle_id,
        "runtime_epoch_id": manifest["runtime_epoch_id"],
        "current_main_ref": current_main_ref,
        "host_before": host_resources,
        "admission": resource_admission,
        "host_after": resource_after_execution,
        "provider_calls_performed": bool(execution.get("provider_calls_performed")),
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    })
    execution_path = state_dir / "PB_LOCAL_HIVE_EXECUTION_CURRENT.json"
    _atomic_json(execution_path, execution)

    post_execution_reconciliation = "NOT_REQUIRED"
    if execution.get("durable_work_intents_emitted") or int(execution.get("completed_count") or 0) > 0:
        post_snapshot = bridge.snapshot()
        if post_snapshot.get("status") != "PASS":
            post_execution_reconciliation = "FAIL_CLOSED:COORDINATION_SNAPSHOT"
        else:
            post_now_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            if worker_presence_store_path is not None:
                post_local_registry = current_sidecar_worker_registry(
                    worker_presence_store_path,
                    now_utc=post_now_utc,
                )
            else:
                post_store = ProjectBrainStore(manifest["brain_store"]["path"])
                post_local_registry = current_worker_registry(
                    post_store,
                    now_utc=post_now_utc,
                )
            post_universal = project_universal_worker_presence(
                local_registry=post_local_registry,
                hosted_attestations=hosted_attestations,
                now_utc=post_now_utc,
                coordination_projection=post_snapshot["projection"],
            )
            if post_universal.get("status") != "PASS":
                post_execution_reconciliation = "FAIL_CLOSED:UNIVERSAL_PRESENCE"
            else:
                post_registry = universal_presence_as_worker_registry(post_universal)
                post_liveness = project_portfolio_intent_liveness(
                    coordination_projection=post_snapshot["projection"],
                    worker_registry=post_registry,
                )
                if post_liveness.get("status") != "PASS":
                    post_execution_reconciliation = "FAIL_CLOSED:INTENT_LIVENESS"
                else:
                    universal_presence = post_universal
                    worker_registry = post_registry
                    liveness = post_liveness
                    _atomic_json(universal_presence_path, universal_presence)
                    _atomic_json(liveness_path, liveness)
                    post_execution_reconciliation = "PASS"

    heartbeat_core = {
        "schema": HEARTBEAT_SCHEMA,
        "hive_id": hive_id,
        "runtime_epoch_id": manifest["runtime_epoch_id"],
        "cycle_sequence": sequence,
        "cycle_id": cycle_id,
        "plan_status": plan.get("status"),
        "plan_id": plan.get("plan_id"),
        "capsule_count": plan.get("capsule_count", 0),
        "current_main_ref": current_main_ref,
        "catalog_id": catalog.get("catalog_id"),
        "auto_replenish_enabled": auto_replenish,
        "replenishment_status": replenishment.get("status"),
        "replenishment_processed_completion_count": replenishment.get("processed_completion_count", 0),
        "generated_frontier_evaluator_count": replenishment.get("generated_frontier_evaluator_count", 0),
        "stale_capsule_retired_count": len(retired_capsules),
        "intent_liveness_status": liveness.get("status"),
        "healthy_occupied_count": liveness.get("healthy_occupied_count", 0),
        "unbound_liveness_count": liveness.get("unbound_liveness_count", 0),
        "stale_recovery_candidate_count": liveness.get(
            "stale_recovery_candidate_count", 0
        ),
        "liveness_reconciliation_required": liveness.get(
            "reconciliation_required", False
        ),
        "worker_presence_registry_source": worker_registry.get(
            "registry_source", "CANONICAL_BRAIN_STORE"
        ),
        "provider_calls_performed": bool(execution.get("provider_calls_performed")),
        "durable_work_intents_emitted": bool(execution.get("durable_work_intents_emitted")),
        "execution_status": execution.get("status"),
        "resource_observation_status": host_resources.get("status"),
        "host_available_physical_mib": host_resources.get("available_physical_mib"),
        "host_system_commit_headroom_mib": host_resources.get("system_commit_headroom_mib"),
        "resource_admission_status": resource_admission.get("status"),
        "resource_admission_path": str(resource_path),
        "resource_after_execution_status": (
            resource_after_execution.get("status")
            if resource_after_execution is not None else None
        ),
        "execution_budget_exhausted": bool(execution.get("execution_budget_exhausted")),
        "post_execution_reconciliation": post_execution_reconciliation,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    heartbeat = {
        **heartbeat_core,
        "heartbeat_ref": _stable("PB_LOCAL_HIVE_HEARTBEAT", heartbeat_core),
    }
    heartbeat_path = state_dir / "PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json"
    _atomic_json(heartbeat_path, heartbeat)

    state = {
        "schema": STATE_SCHEMA,
        "status": "ACTIVE",
        "hive_id": hive_id,
        "runtime_epoch_id": manifest["runtime_epoch_id"],
        "cycle_sequence": sequence,
        "last_cycle_id": cycle_id,
        "last_plan_id": plan.get("plan_id"),
        "last_plan_status": plan.get("status"),
        "last_capsule_count": plan.get("capsule_count", 0),
        "catalog_id": catalog.get("catalog_id"),
        "current_main_ref": current_main_ref,
        "outbox_dir": str(outbox_dir),
        "auto_replenish_enabled": auto_replenish,
        "replenishment_status": replenishment.get("status"),
        "replenishment_path": str(replenishment_path),
        "replenishment_processed_completion_count": replenishment.get("processed_completion_count", 0),
        "generated_frontier_evaluator_count": replenishment.get("generated_frontier_evaluator_count", 0),
        "stale_capsule_retired_count": len(retired_capsules),
        "intent_liveness_path": str(liveness_path),
        "healthy_occupied_count": liveness.get("healthy_occupied_count", 0),
        "unbound_liveness_count": liveness.get("unbound_liveness_count", 0),
        "stale_recovery_candidate_count": liveness.get(
            "stale_recovery_candidate_count", 0
        ),
        "liveness_reconciliation_required": liveness.get(
            "reconciliation_required", False
        ),
        "worker_presence_registry_source": worker_registry.get(
            "registry_source", "CANONICAL_BRAIN_STORE"
        ),
        "provider_calls_performed": bool(execution.get("provider_calls_performed")),
        "durable_work_intents_emitted": bool(execution.get("durable_work_intents_emitted")),
        "execution_status": execution.get("status"),
        "resource_observation_status": host_resources.get("status"),
        "host_available_physical_mib": host_resources.get("available_physical_mib"),
        "host_system_commit_headroom_mib": host_resources.get("system_commit_headroom_mib"),
        "resource_admission_status": resource_admission.get("status"),
        "resource_admission_path": str(resource_path),
        "resource_after_execution_status": (
            resource_after_execution.get("status")
            if resource_after_execution is not None else None
        ),
        "execution_budget_exhausted": bool(execution.get("execution_budget_exhausted")),
        "post_execution_reconciliation": post_execution_reconciliation,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    _atomic_json(state_path, state)

    return {
        "schema": SCHEMA,
        "status": "PASS" if plan.get("status") == "PASS" else "DEGRADED",
        "hive_id": hive_id,
        "runtime_epoch_id": manifest["runtime_epoch_id"],
        "cycle_sequence": sequence,
        "cycle_id": cycle_id,
        "plan_path": str(plan_path),
        "heartbeat_path": str(heartbeat_path),
        "state_path": str(state_path),
        "intent_liveness_path": str(liveness_path),
        "liveness_reconciliation_required": liveness.get(
            "reconciliation_required", False
        ),
        "worker_presence_registry_source": worker_registry.get(
            "registry_source", "CANONICAL_BRAIN_STORE"
        ),
        "universal_worker_presence_path": str(universal_presence_path),
        "universal_active_worker_count": universal_presence.get("worker_count", 0),
        "universal_completed_worker_count": universal_presence.get(
            "completed_worker_count", 0
        ),
        "capsule_count": plan.get("capsule_count", 0),
        "published_capsules": published_capsules,
        "retired_capsules": retired_capsules,
        "replenishment_path": str(replenishment_path),
        "replenishment": replenishment,
        "auto_replenish_enabled": auto_replenish,
        "provider_calls_performed": bool(execution.get("provider_calls_performed")),
        "subprocesses_started": bool(execution.get("provider_calls_performed")),
        "durable_work_intents_emitted": bool(execution.get("durable_work_intents_emitted")),
        "execution_status": execution.get("status"),
        "resource_observation_status": host_resources.get("status"),
        "host_available_physical_mib": host_resources.get("available_physical_mib"),
        "host_system_commit_headroom_mib": host_resources.get("system_commit_headroom_mib"),
        "resource_admission_status": resource_admission.get("status"),
        "resource_admission_path": str(resource_path),
        "resource_after_execution_status": (
            resource_after_execution.get("status")
            if resource_after_execution is not None else None
        ),
        "execution_budget_exhausted": bool(execution.get("execution_budget_exhausted")),
        "post_execution_reconciliation": post_execution_reconciliation,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }



def execute_local_hive_service_capsule(
    *,
    registry_path: Path,
    provider_id: str | None,
    capsule: Mapping[str, Any],
    subject_id: str,
    context_items: list[Mapping[str, Any]],
    command_resolver,
    secret_resolver=None,
    usage: Mapping[str, Any] | None = None,
    policy: ProviderExecutionPolicy = ProviderExecutionPolicy(),
) -> dict[str, Any]:
    """Execute one published Hive capsule through local provider configuration.

    This is intentionally separate from planning cycles: provider execution does
    not create authority, claims, leases, durable work intents, or promotion.
    """
    return execute_configured_hive_capsule(
        registry_path=registry_path,
        provider_id=provider_id,
        capsule=capsule,
        subject_id=subject_id,
        context_items=context_items,
        command_resolver=command_resolver,
        secret_resolver=secret_resolver,
        usage=usage,
        policy=policy,
    )
