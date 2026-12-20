"""Selected Root R011 source-bound read-only local next-work projection.

Adapted from R002 owner-local autonomous-dispatch read projection:
source SHA-256 950A79D25116634E4EB021A57CA41C6190B798C2E06ABAB1F697EFD84D8635F1.
This is an observer, not a dispatcher, scheduler, claim grant or PB work authority.
It never loads the disposable private issuer or starts a new worker.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

SCHEMA = "BG_ROOT_R011_SELECTED_OWNER_LOCAL_NEXT_WORK_OBSERVATION_V1"
DONOR_SHA256 = "950A79D25116634E4EB021A57CA41C6190B798C2E06ABAB1F697EFD84D8635F1"
ZERO_DIGEST = "0" * 64
_ALLOWED_WORK = {"PENDING", "COMPLETE"}
_ALLOWED_CLAIMS = {"RESERVED", "EFFECTING", "COMPLETE"}
_EXPECTED_EVENT_TYPES = {
    "ROOT_LOCAL_OBJECTIVE_SUBMITTED",
    "ROOT_LOCAL_WORK_SELECTED",
    "ROOT_OWNER_CLAIM_RESERVED",
    "ROOT_OWNER_CLAIM_EFFECTING",
    "ROOT_OWNER_CLAIM_COMPLETE",
}


class NextWorkRefused(RuntimeError):
    pass


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise NextWorkRefused(reason)


def _sha(path: Path) -> str:
    _require(path.is_file() and not path.is_symlink(), "R011_STORE_NOT_REGULAR")
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _event_chain(con: sqlite3.Connection) -> dict[str, object]:
    # R002 reads counts, but selected publication also validates the custody
    # event history before interpreting its work/claim status.
    try:
        events = con.execute(
            "SELECT event_id,event_type,payload_json,previous_digest,event_digest "
            "FROM events ORDER BY sequence"
        ).fetchall()
    except sqlite3.Error as exc:
        raise NextWorkRefused("R011_EVENT_TABLE_UNAVAILABLE") from exc
    previous = ZERO_DIGEST
    for entry in events:
        event_id, event_type, raw_payload, prior, digest = entry
        _require(prior == previous, "R011_EVENT_PREDECESSOR_MISMATCH")
        try:
            payload = json.loads(raw_payload)
        except (TypeError, ValueError) as exc:
            raise NextWorkRefused("R011_EVENT_PAYLOAD_UNDECODABLE") from exc
        expected = hashlib.sha256(_canonical({
            "previous_digest": prior,
            "event_type": event_type,
            "payload": payload,
        })).hexdigest().upper()
        _require(
            digest == expected and event_id == "TARGET_EVENT:" + expected,
            "R011_EVENT_DIGEST_OR_ID_MISMATCH",
        )
        previous = digest
    return {"checked": True, "count": len(events), "tip_sha256": previous}


def _continuous_increment_disposition(decision: str) -> dict[str, object]:
    # Advisory only. Preserve existing Root claim/effect decisions.
    policy_path = Path(__file__).with_name("CONTINUOUS_INCREMENT_EXECUTION_POLICY.json")
    _require(policy_path.is_file() and not policy_path.is_symlink(), "CONTINUATION_POLICY_UNAVAILABLE")
    policy_raw = policy_path.read_bytes()
    _require(hashlib.sha256(policy_raw).hexdigest().upper() == "05672E39E3D239D2DF2D0BF371E00095098178BB166C84E16EBD90D92999ACC1", "CONTINUATION_POLICY_DRIFT")
    policy = json.loads(policy_raw)
    _require(decision in policy["r011_advisory"], "CONTINUATION_UNKNOWN_INCUMBENT_DECISION")
    return {
        "policy_id": policy["policy_id"],
        "policy_sha256": "05672E39E3D239D2DF2D0BF371E00095098178BB166C84E16EBD90D92999ACC1",
        "advisory_next_action": policy["r011_advisory"][decision],
        "checkpoint_requires_owner_prompt": False,
        "human_gate": "NOT_EVALUATED_BY_SCOPED_READONLY_OBSERVER",
        "permission_effect": "NONE",
        "native_root_accepted": False,
        "existing_admission_required": True,
    }


def _decision_from_counts(work, claims, learning_count, receipt_count):
    if not (
        work.get("COMPLETE", 0) == claims.get("COMPLETE", 0)
        == learning_count == receipt_count
    ):
        decision = "HOLD_CUSTODY_CARDINALITY_CONFLICT"
    elif claims.get("EFFECTING", 0):
        decision = "HOLD_EFFECT_RECONCILIATION"
    elif claims.get("RESERVED", 0):
        decision = "HOLD_EXISTING_RESERVED_CLAIM"
    elif work.get("PENDING", 0):
        decision = "PENDING_REQUIRES_EXISTING_ROOT_CLAIM_GATE"
    elif work.get("COMPLETE", 0):
        decision = "NO_ELIGIBLE_WORK_IN_SCOPED_CANDIDATE"
    else:
        decision = "EMPTY_SCOPED_CANDIDATE"
    return decision


def _pending_scope_counts(con: sqlite3.Connection, expected_pending: int) -> dict[str, object]:
    # Read only, using exactly the scope predicates of claim_next. This is
    # exclusion evidence, not validation of source, focus, grants or eligibility.
    from root_custody_runtime import CustodyRefused, path_scope, scope_collides
    pending = con.execute(
        "SELECT task_id,intent_json FROM work WHERE status='PENDING' ORDER BY task_id"
    ).fetchall()
    used = con.execute("SELECT effect_scope FROM root_owner_claims").fetchall()
    _require(len(pending) == expected_pending, "R011_PENDING_SCOPE_COUNT_CONFLICT")
    colliding = unknown = not_colliding = 0
    used_scopes = []
    for row in used:
        try:
            normalized = path_scope(row[0])
            _require(normalized == row[0], "R011_CLAIM_SCOPE_NOT_CANONICAL")
            used_scopes.append(normalized)
        except CustodyRefused as exc:
            raise NextWorkRefused("R011_CLAIM_SCOPE_INVALID") from exc
    for _, raw in pending:
        try:
            plan = json.loads(raw)
            effect = plan["root_local_effect"]
            scope = path_scope(effect["relative_path"])
        except (ValueError, TypeError, KeyError, CustodyRefused):
            unknown += 1
            continue
        if any(scope_collides(scope, prior) for prior in used_scopes):
            colliding += 1
        else:
            not_colliding += 1
    return {
        "pending_count": len(pending),
        "blocked_by_existing_scope_count": colliding,
        "scope_not_colliding_count": not_colliding,
        "scope_unknown_count": unknown,
        "all_pending_scope_blocked": bool(pending) and colliding == len(pending),
        "source_focus_and_grant_eligibility_checked": False,
        "scope_not_colliding_is_not_ready_or_authorized": True,
    }


def _scope_aware_decision(decision: str, observation: dict[str, object]) -> str:
    # Do not weaken reconciliation/cardinality holds or infer eligibility.
    if (decision == "PENDING_REQUIRES_EXISTING_ROOT_CLAIM_GATE"
            and observation["all_pending_scope_blocked"]):
        return "NO_ELIGIBLE_WORK_IN_SCOPED_CANDIDATE"
    return decision


def project_next_work(state_dir: Path) -> dict[str, object]:
    """Inspect exactly the caller-selected owner-local state; no claim effect.

    Do not interpret a PENDING task as ready/authorized. A held claim takes
    precedence. The projection is a single read-only SQLite transaction with
    independent before/after file bytes; a concurrent change fails closed.
    """
    state = Path(state_dir).absolute()
    _require(
        state.is_dir() and not state.is_symlink()
        and not getattr(state, "is_junction", lambda: False)(),
        "R011_STATE_DIRECTORY_UNQUALIFIED",
    )
    db = state / "TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"
    original = _sha(db)
    uri = "file:" + db.as_posix() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=4, isolation_level=None)
    except sqlite3.Error as exc:
        raise NextWorkRefused("R011_READ_ONLY_STORE_OPEN_REFUSED") from exc
    try:
        with closing(con):
            con.execute("PRAGMA query_only=ON")
            _require(con.execute("PRAGMA query_only").fetchone()[0] == 1,
                     "R011_SQLITE_NOT_QUERY_ONLY")
            con.execute("BEGIN")
            _require(con.execute("PRAGMA quick_check").fetchone()[0] == "ok",
                     "R011_SQLITE_QUICK_CHECK_REFUSED")
            chain = _event_chain(con)
            work = dict(con.execute(
                "SELECT status, COUNT(*) FROM work GROUP BY status"
            ).fetchall())
            claims = dict(con.execute(
                "SELECT status, COUNT(*) FROM root_owner_claims GROUP BY status"
            ).fetchall())
            _require(set(work) <= _ALLOWED_WORK and set(claims) <= _ALLOWED_CLAIMS,
                     "R011_UNKNOWN_TASK_OR_CLAIM_STATE")
            learning_count = con.execute(
                "SELECT COUNT(*) FROM learning WHERE accepted=1"
            ).fetchone()[0]
            receipt_count = con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
            claim_rows = con.execute(
                "SELECT claim_id,task_id,effect_scope,status "
                "FROM root_owner_claims WHERE status IN ('RESERVED','EFFECTING') "
                "ORDER BY claim_id"
            ).fetchall()
            held = [{
                "claim_id": row[0], "task_id": row[1],
                "effect_scope": row[2], "status": row[3]
            } for row in claim_rows]
            _require(
                len(held) == claims.get("RESERVED", 0) + claims.get("EFFECTING", 0),
                "R011_HELD_CLAIM_COUNT_CONFLICT",
            )
            # Verify every held claim is attached to an actual pending task.
            for row in claim_rows:
                task = con.execute(
                    "SELECT status FROM work WHERE task_id=?", (row[1],)
                ).fetchall()
                _require(len(task) == 1 and task[0][0] == "PENDING",
                         "R011_HELD_CLAIM_TASK_CONFLICT")
            pending_scope_observation = _pending_scope_counts(con, work.get("PENDING", 0))
            con.execute("ROLLBACK")
    except sqlite3.Error as exc:
        raise NextWorkRefused("R011_READ_ONLY_QUERY_REFUSED") from exc
    after = _sha(db)
    _require(after == original, "R011_SOURCE_CHANGED_DURING_OBSERVATION")
    _require(
        all(isinstance(x, int) and x >= 0 for x in
            (*work.values(), *claims.values(), learning_count, receipt_count)),
        "R011_NEGATIVE_OR_INVALID_CARDINALITY",
    )
    decision = _decision_from_counts(work, claims, learning_count, receipt_count)
    # Existing hold precedence is never weakened. Only a demonstrated
    # exclusion of every pending scope changes the pending advisory.
    decision = _scope_aware_decision(decision, pending_scope_observation)
    return {
        "schema": SCHEMA,
        "status": "PASS_SELECTED_ROOT_READONLY_SCOPED_NEXT_WORK",
        "decision": decision,
        "continuous_increment": _continuous_increment_disposition(decision),
        "scope": "ONE_SELECTED_OWNER_LOCAL_RUNTIME_STATE_NOT_GLOBAL_ROOT",
        "classification": "OWNER_LOCAL_NONCANONICAL_PROJECTION",
        "tasks": work,
        "claims": claims,
        "held_claim_scopes": held,
        "pending_scope_observation": pending_scope_observation,
        "owner_local_receipts": receipt_count,
        "owner_local_learning_acks": learning_count,
        "event_chain": chain,
        "sqlite_sha256": original,
        "sqlite_access": "READ_ONLY_TRANSACTION_AND_BYTE_RECHECK",
        "source_donor_sha256": DONOR_SHA256,
        "next_work_not_a_grant": True,
        "does_not_select_claim_execute_or_retry": True,
        "does_not_schedule_workers": True,
        "does_not_prove_global_no_work": True,
        "does_not_infer_PB_authority": True,
        "five_to_ten_worker_capacity": "UNQUALIFIED",
        "native_root_accepted": False,
        "authority_effect": "NONE",
    }
