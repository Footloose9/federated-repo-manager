"""Read-only Root-facing recovery projection for the selected R003/R009 runtime.

R018 compensation and R021 interrupted-stage evidence are distinct. This
projection intentionally never attributes a stage to a claim and never deletes,
retries, finalizes, mints credentials, or creates a native M001 grant.
"""
from __future__ import annotations

import json
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping

from root_custody_runtime import RootCustodyRuntime, CustodyRefused, MISSION_ID, enforce_root_mission, path_scope
from root_signed_stage_grant_observation import observe_signed_test_stage_grant
from target_local_workspace_effect import LocalWorkspaceEffect

SCHEMA = "BG_ROOT_OWNER_LOCAL_RECOVERY_PROJECTION_R008_V1"
TASK_RE = re.compile(r"TARGET_TASK:[0-9A-F]{32}\Z")
STAGE_NAME_RE = re.compile(r"(?:\.target-stage-[^/\\]{1,80}|\.stage-r015-[0-9a-f]{24}\.tmp)\Z")


def _require(value: bool, reason: str) -> None:
    if not value:
        raise CustodyRefused(reason)


def _stage_candidates(workspace: Path, target_parent: Path) -> tuple[int, bool]:
    """Only observe filesystem metadata; never open a stage or infer ownership."""
    count = 0
    untrusted = False
    for directory in (workspace, target_parent):
        if not directory.is_dir() or directory.is_symlink():
            continue
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if not STAGE_NAME_RE.fullmatch(entry.name):
                        continue
                    count += 1
                    if count > 64:
                        untrusted = True
                        break
                    if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                        untrusted = True
        except OSError:
            untrusted = True
    return min(count, 65), untrusted


def inspect_recovery(
    runtime: RootCustodyRuntime,
    task_id: str,
    workspace: Path,
    *,
    exact_compensation_claim: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify current owner-local task custody without an execution effect.

    A stage filename is NOT proof of claim ownership. An AUTHORIZED
    compensation remains unresolved unless the original claim token is
    provided and R018's strict inspector independently accepts it.
    """
    _require(isinstance(task_id, str) and TASK_RE.fullmatch(task_id) is not None,
             "RECOVERY_TASK_ID_INVALID")
    _require(
        exact_compensation_claim is None or isinstance(exact_compensation_claim, Mapping),
        "RECOVERY_EXACT_CLAIM_NOT_OBJECT",
    )
    mission = enforce_root_mission()
    runtime.store.verify_chain()
    workspace = Path(workspace).resolve()
    _require(workspace.is_dir() and not workspace.is_symlink(),
             "RECOVERY_WORKSPACE_INVALID")
    db = Path(runtime.db)
    _require(db.is_file() and not db.is_symlink(), "RECOVERY_STORE_UNAVAILABLE")
    # SQLite read-only mode is mandatory: the inspection is not a task actuator.
    uri = "file:" + db.as_posix() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.row_factory = sqlite3.Row
        task = con.execute(
            "SELECT task_id,generation,status,receipt_id,intent_json "
            "FROM work WHERE task_id=?", (task_id,)
        ).fetchone()
        _require(task is not None, "RECOVERY_TASK_NOT_FOUND")
        claim_rows = con.execute(
            "SELECT claim_id,task_id,generation,mission_id,effect_scope,status,"
            "effect_receipt_id,owner_local_only,worker_label,session_label,"
            "token_sha256,source_plan_sha256 FROM root_owner_claims WHERE task_id=?",
            (task_id,)
        ).fetchall()
        _require(len(claim_rows) <= 1, "RECOVERY_CLAIM_CARDINALITY_REFUSED")
        claim = claim_rows[0] if claim_rows else None
        comp = con.execute(
            "SELECT compensation_id,claim_id,status FROM root_owner_compensations "
            "WHERE task_id=?", (task_id,)
        ).fetchall()
        _require(len(comp) <= 1, "RECOVERY_COMPENSATION_CARDINALITY_REFUSED")
        compensation = comp[0] if comp else None
        receipt_rows = con.execute(
            "SELECT receipt_id FROM receipts WHERE task_id=?", (task_id,)
        ).fetchall()
        learning_rows = con.execute(
            "SELECT task_id FROM learning WHERE task_id=?", (task_id,)
        ).fetchall()
        signed_test_stage = observe_signed_test_stage_grant(
            con,
            task=task,
            claim=claim,
            workspace=workspace,
            generation=runtime.generation,
        )
    _require(task["generation"] == runtime.generation, "RECOVERY_GENERATION_CHANGED")
    plan = json.loads(task["intent_json"])
    _require(
        plan.get("root_mission_id") == MISSION_ID
        and plan.get("execution_mode") == "VERIFIED_SOURCE_BOUND_CANDIDATE",
        "RECOVERY_MISSION_OR_MODE_INVALID",
    )
    runtime._validate_plan_sources(plan)
    effect = plan.get("root_local_effect")
    _require(isinstance(effect, Mapping)
             and effect.get("authority_effect") == "NONE"
             and effect.get("generation") == runtime.generation,
             "RECOVERY_EFFECT_NOT_OWNER_LOCAL")
    scope = path_scope(effect.get("relative_path"))
    if claim is not None:
        _require(
            claim["generation"] == runtime.generation
            and claim["mission_id"] == MISSION_ID
            and claim["effect_scope"] == scope
            and claim["owner_local_only"] == 1,
            "RECOVERY_CLAIM_SOURCE_OR_AUTHORITY_INVALID",
        )
    stage_count = 0
    stage_untrusted = False
    path_trusted = False
    target_present = False
    try:
        target = LocalWorkspaceEffect(workspace, generation=runtime.generation)._target(
            effect["relative_path"]
        )
        # The result is an observation only; no target file is opened or
        # trusted as a receipt. The target can move after this read.
        path_trusted = True
        target_present = target.exists() and not target.is_symlink()
        stage_count, stage_untrusted = _stage_candidates(workspace, target.parent)
    except (OSError, RuntimeError, ValueError):
        path_trusted = False
        stage_untrusted = True
    claim_state = claim["status"] if claim is not None else None
    comp_state = compensation["status"] if compensation is not None else None
    exact = None
    if exact_compensation_claim is not None:
        _require(comp_state == "AUTHORIZED",
                 "RECOVERY_EXACT_COMPENSATION_NOT_AUTHORIZED")
        exact = runtime.inspect_compensation_recovery(
            exact_compensation_claim, workspace
        )
        _require(exact.get("read_only") is True and
                 exact.get("recovery_effect_authorized") is False,
                 "RECOVERY_STRICT_INSPECTOR_UNQUALIFIED")
    if not path_trusted or stage_untrusted:
        status = "RECOVERY_PATH_OR_STAGE_UNTRUSTED_HOLD"
    elif compensation is not None and comp_state == "AUTHORIZED":
        status = exact["status"] if exact is not None else "COMPENSATION_AUTHORIZED_EXACT_CLAIM_REQUIRED"
    elif compensation is not None and comp_state == "COMPLETE":
        status = "COMPENSATED_INDEPENDENT_READBACK_REQUIRED"
    elif task["status"] == "COMPLETE" and claim_state == "COMPLETE":
        status = "RECEIPTED_INDEPENDENT_READBACK_REQUIRED"
    elif task["status"] == "PENDING" and claim_state == "EFFECTING" and target_present:
        status = "PUBLISHED_UNRECEIPTED_RECONCILIATION_REQUIRED"
    elif task["status"] == "PENDING" and claim_state == "EFFECTING" and stage_count:
        status = "STAGED_UNPUBLISHED_CANDIDATE_UNBOUND_HOLD"
    elif task["status"] == "PENDING" and claim_state == "EFFECTING":
        status = "EFFECT_OUTCOME_AMBIGUOUS_HOLD"
    elif task["status"] == "PENDING" and claim_state == "RESERVED":
        status = "RESERVED_NOT_EFFECTED"
    elif task["status"] == "PENDING" and claim is None:
        status = "UNCLAIMED_PENDING"
    else:
        status = "CUSTODY_STATE_UNQUALIFIED_HOLD"
    return {
        "schema": SCHEMA,
        "status": status,
        "task_id": task_id,
        "task_state": task["status"],
        "claim_id": claim["claim_id"] if claim is not None else None,
        "claim_state": claim_state,
        "compensation_state": comp_state,
        "durable_result_receipt_count": len(receipt_rows),
        "learning_row_count": len(learning_rows),
        "target_present_observed": target_present if path_trusted else None,
        "candidate_stage_entry_count": stage_count,
        "candidate_stages_attributed_to_claim": False,
        "filesystem_observation_is_atomic": False,
        "source_plan_verified": True,
        "exact_compensation_inspection": exact,
        "signed_stage_compensation_test_only": signed_test_stage,
        "mission": mission,
        "effect_performed": False,
        "stage_cleanup_authorized": False,
        "retry_authorized": False,
        "compensation_replay_authorized": False,
        "native_root_accepted": False,
        "authority_effect": "NONE",
        "read_only": True,
    }
