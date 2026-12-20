"""Root-local effect-side custody layered onto the existing R002 runtime.

This is an owner-local candidate boundary.  It adds exact task claims,
mission/source/generation binding, collision scopes and crash-safe recovery;
it does not create native Root authority, a scheduler, a lease system or a
second Store.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any, Iterator, Mapping

from greenfield_root import canonical, connection, digest
from root_local_runtime import RootLocalRuntime, ROOT_LOCAL_EFFECT, SCHEMA, RootLocalRuntimeError, derive_skeleton_first_focus, SF3_POLICY_SHA256
from root_local_next_work_projection_r011 import (_event_chain, NextWorkRefused, _decision_from_counts, _continuous_increment_disposition, _pending_scope_counts, _scope_aware_decision)
from target_local_workspace_effect import (
    RECEIPT_SCHEMA,
    LocalWorkspaceEffect, LocalWorkspaceEffectError,
    _file_identity,
    _windows_directory_handle,
    _windows_parent_paths,
)


CLAIM_SCHEMA = "BG_ROOT_R009_OWNER_LOCAL_EFFECT_SIDE_CUSTODY_V1"
MISSION_ID = "ROOT_MISSION:PRIMARY"
ROLLBACK_ACTOR = "ROOT_LOCAL_CUSTODY_EXECUTOR_V1"


class CustodyRefused(RuntimeError):
    pass


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise CustodyRefused(reason)


if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _KERNEL32.CreateFileW.restype = wintypes.HANDLE
    _KERNEL32.GetFileAttributesW.argtypes = [wintypes.LPCWSTR]
    _KERNEL32.GetFileAttributesW.restype = wintypes.DWORD
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL
    _GENERIC_READ = 0x80000000
    _FILE_SHARE_READ = 0x00000001
    _OPEN_EXISTING = 3
    _FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


def _source_ancestors_not_reparse(path: Path) -> None:
    require(os.name == "nt", "R103_WINDOWS_FILE_SHARING_REQUIRED")
    for parent in (path, *path.parents):
        attrs = _KERNEL32.GetFileAttributesW(str(parent))
        require(attrs != 0xFFFFFFFF, "R103_SOURCE_PATH_ATTRIBUTES_UNAVAILABLE")
        require(not bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT),
                "R103_SOURCE_PATH_REPARSE_REFUSED")


def _open_source_readonly_no_write_share(path: Path):
    raw = _KERNEL32.CreateFileW(
        str(path), _GENERIC_READ, _FILE_SHARE_READ, None,
        _OPEN_EXISTING, _FILE_FLAG_OPEN_REPARSE_POINT, None,
    )
    if raw == _INVALID_HANDLE_VALUE:
        code = ctypes.get_last_error()
        raise CustodyRefused("R103_SOURCE_HELD_OPEN_REFUSED_WINERROR_" + str(code))
    try:
        fd = msvcrt.open_osfhandle(raw, os.O_RDONLY | os.O_BINARY)
    except Exception:
        _KERNEL32.CloseHandle(raw)
        raise
    return os.fdopen(fd, "rb", closefd=True)


@contextmanager
def hold_reviewed_sources(refs: list[Mapping[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    """Hold exact reviewed source and registry handles through the full effect."""
    require(os.name == "nt", "R103_WINDOWS_FILE_SHARING_REQUIRED")
    require(isinstance(refs, list) and 1 <= len(refs) <= 3,
            "R103_SOURCE_COUNT_REFUSED")
    items: list[tuple[str, str, Path, str]] = []
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    for ref in refs:
        require(
            isinstance(ref, dict)
            and set(ref) == {"source_id", "source_path", "sha256",
                             "classification", "authority_effect"},
            "R103_SOURCE_REF_SCHEMA_REFUSED",
        )
        source_id = ref["source_id"]
        filename = ref["source_path"]
        expected = ref["sha256"]
        require(
            isinstance(source_id, str) and 3 <= len(source_id) <= 100
            and isinstance(filename, str) and isinstance(expected, str)
            and re.fullmatch(r"[0-9A-F]{64}", expected) is not None
            and ref["authority_effect"] == "NONE"
            and ref["classification"] == "OWNER_LOCAL_SOURCE_OBSERVATION",
            "R103_SOURCE_REF_IDENTITY_REFUSED",
        )
        path = Path(filename)
        require(
            path.is_absolute() and path.drive.upper() == "C:"
            and not path.is_symlink() and path.is_file(),
            "R103_NONLOCAL_OR_MISSING_SOURCE_REFUSED",
        )
        resolved = path.resolve(strict=True)
        require(str(path).casefold() == str(resolved).casefold(),
                "R103_ALIAS_OR_REPARSE_SOURCE_REFUSED")
        require(len(filename) <= 512, "R103_SOURCE_PATH_TOO_LONG")
        normalized = str(resolved).casefold()
        require(normalized not in seen_paths and source_id not in seen_ids,
                "R103_DUPLICATE_SOURCE_ALIAS_REFUSED")
        seen_paths.add(normalized)
        seen_ids.add(source_id)
        items.append((normalized, source_id, resolved, expected))
    items.sort()
    checked: list[dict[str, Any]] = []
    with ExitStack() as stack:
        for _, source_id, path, expected in items:
            _source_ancestors_not_reparse(path)
            opened = stack.enter_context(_open_source_readonly_no_write_share(path))
            stat_result = os.fstat(opened.fileno())
            require(0 < stat_result.st_size <= 4 * 1024 * 1024,
                    "R103_SOURCE_SIZE_OUT_OF_BOUND")
            observed_digest = hexhash(opened.read())
            require(observed_digest == expected, "R103_HELD_SOURCE_DIGEST_CHANGED")
            observed = path.stat()
            require((observed.st_dev, observed.st_ino)
                    == (stat_result.st_dev, stat_result.st_ino),
                    "R103_SOURCE_PATH_REBOUND")
            checked.append({"source_id": source_id,
                            "source_sha256": observed_digest,
                            "size": stat_result.st_size,
                            "path_source_held": True})
        yield checked
        for _, _, path, _ in items:
            require(path.is_file() and not path.is_symlink(),
                    "R103_SOURCE_LOST_DURING_EFFECT")
        for row, (_, _, _, expected) in zip(checked, items):
            require(row["source_sha256"] == expected,
                    "R103_SOURCE_DIGEST_POST_EFFECT_MISMATCH")


def hexhash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()



# Existing ABC settlement consumes a specifically reviewed outcome source.
# A known historical case is not inferred from a newly completed effect.
# Unknown cases remain review-required; errors cannot masquerade as learning.
ABC_CASE_SOURCE_ID = 'FABSOURCE_ABC_GHOST_GATE_R007'
ABC_CASE_PATH = Path('C:\\Users\\iamhu\\Documents\\ChatGPT\\Root Brain\\work\\ROOT_M001_GLOBAL_ARIADNE_R014_TREASURY_METADATA_DELTA_20261128\\REGISTRAR_WRITE_ADMISSION_R007\\RESULT.json')
ABC_CASE_SHA256 = '7F44F63CB2370CAC157A60ADEADB0909AA291453F9B43997A73EF2FAF4B6B2DE'
ABC_CASE_RECEIPT_ID = 'TARGET_ROOT_LOCAL_RECEIPT:ED5CC60B2DFB634543A6FDB4C21D58FC'
# Resolve the existing native faculty relative to the actual Root worktree.
# The same source works at the selected path and the exact private mirror.
ABC_SKILL_HOME = Path(__file__).resolve().parents[2] / "ROOT_NATIVE_SKILL_ENGINE_R004_20261111_P8C3"
ABC_SKILL_PINS = (
    ('ABC_SKILL_ENGINE_R008', str(ABC_SKILL_HOME / 'root_native_skill_engine_r004.py'), '954E25BAA1737CACE72449501F91690E17F99829529D9367240B85841C8CDAE8'),
    ('ABC_SKILL_CATALOG_R008', str(ABC_SKILL_HOME / 'native_skill_catalog_r004.json'), '18EE7013DDDBC4F63EA92B2A6ECDD9987A0B0D675091C502F26A04BA89D07EDB'),
    ('ABC_SKILL_LESSON_R008', str(ABC_SKILL_HOME / 'GHOST_GATE_RECONCILIATION.json'), '44F501522DC53EC3483E154FF97E0B627C62CB71255B2871679FF6393C4070E1'),
)
ABC_SKILL_ID = "ROOT_NATIVE_CAUSAL_BLOCKER_REVIEW_R004"

def _abc_outcome_review(plan):
    base = {"schema":"BG_ROOT_LOCAL_ABC_OUTCOME_REVIEW_V1",
            "authority_effect":"NONE","root_native_accepted":False,
            "repair_executed":False,"external_provider_calls":0}
    matches = [r for r in plan["source_refs"] if r["source_id"] == ABC_CASE_SOURCE_ID]
    if not matches:
        return dict(base,status="ABC_REVIEW_REQUIRED_UNMATCHED_OUTCOME",
                    reason="NO_EXACT_QUALIFIED_CASE_BINDING",lesson_consumed=False)
    try:
        require(len(matches)==1 and matches[0]["sha256"]==ABC_CASE_SHA256
                and str(Path(matches[0]["source_path"])).casefold()==str(ABC_CASE_PATH).casefold(),
                "ABC_CASE_SOURCE_BINDING")
        refs=[{"source_id":i,"source_path":p,"sha256":d,
               "classification":"OWNER_LOCAL_SOURCE_OBSERVATION","authority_effect":"NONE"}
              for i,p,d in ABC_SKILL_PINS]
        # Original Windows source-custody mechanism. Case/registry are
        # already held by execute_claim or reconcile_existing_effect.
        with hold_reviewed_sources(refs):
            from types import ModuleType
            source=Path(ABC_SKILL_PINS[0][1])
            raw=source.read_bytes()
            require(hexhash(raw)==ABC_SKILL_PINS[0][2],"ABC_ENGINE_SOURCE_PIN")
            engine=ModuleType("root_native_skill_engine_r004_abc_review")
            engine.__file__=str(source)
            exec(compile(raw,str(source),"exec"),engine.__dict__)
            require(engine.GHOST_RECEIPT_ID==ABC_CASE_RECEIPT_ID and engine.GHOST_RECEIPT_SHA==ABC_CASE_SHA256,
                    "ABC_SKILL_CASE_IDENTITY")
            outcome=engine.consume_verified_outcome(engine.load_catalog(),ABC_CASE_RECEIPT_ID,ABC_CASE_SHA256)
            evidence=outcome["effect"]["evidence"]
            require(outcome["skill_id"]==ABC_SKILL_ID and outcome["root_native_accepted"] is False
                    and outcome["authority_effect"]=="NONE" and outcome["effect"]["external_provider_calls"]==0
                    and outcome["effect"]["protected_effects"]==0 and evidence["repair_executed"] is False
                    and evidence["case_receipt_sha256"]==ABC_CASE_SHA256
                    and evidence["case_receipt_id"]==ABC_CASE_RECEIPT_ID
                    and evidence["lesson_sha256"]==ABC_SKILL_PINS[2][2]
                    and evidence["status"]=="KNOWN_SOURCE_VERIFIED_GHOST_GATE_CASE",
                    "ABC_SKILL_OUTCOME_INVALID")
        return dict(base,status="ABC_KNOWN_LESSON_REVIEWED",lesson_consumed=True,
                    source_case_sha256=ABC_CASE_SHA256,source_case_receipt_id=ABC_CASE_RECEIPT_ID,
                    lesson_sha256=evidence["lesson_sha256"],skill_id=outcome["skill_id"],
                    outcome_sha256=digest(canonical(outcome)),outcome=outcome)
    except Exception as exc:
        # This is a read-only learning qualification boundary, not the
        # effect executor. Preserve the hold; settle the already-proven
        # effect independently. Do not grant, retry or claim repair.
        return dict(base,status="ABC_LESSON_TECHNICAL_HOLD",lesson_consumed=False,
                    failure_type=type(exc).__name__,reason=str(exc)[:180])


def path_scope(value: Any) -> str:
    require(
        isinstance(value, str)
        and value.startswith("root-cycle/")
        and "\\" not in value
        and "\x00" not in value
        and ".." not in value.split("/")
        and all(part not in ("", ".") for part in value.split("/")),
        "ROOT_EFFECT_SCOPE_INVALID",
    )
    return value.casefold()


def scope_collides(first: str, second: str) -> bool:
    return first == second or first.startswith(second + "/") or second.startswith(first + "/")


def auth_label(label: Any) -> str:
    require(
        isinstance(label, str) and re.fullmatch(r"[A-Z0-9_:\-]{3,100}", label) is not None,
        "OWNER_LOCAL_WORKER_LABEL_INVALID",
    )
    return label


def enforce_root_mission() -> dict[str, Any]:
    # Reuse the selected R003 mission gate.  This remains owner-local and
    # explicitly non-native; it is not a grant or cryptographic delegation.
    from root_facing_consumer_adapter import mission_admission

    current = mission_admission()
    require(
        current.get("status") == "PASS_OWNER_LOCAL_ROUTING_ONLY"
        and current.get("source_evidence_status") == "PINNED_MATCH"
        and current.get("native_acceptance") is False,
        "ROOT_MISSION_GATE_NOT_ACCEPTED",
    )
    return current


class RootCustodyRuntime(RootLocalRuntime):
    """R009-style exact custody over the existing disposable Store."""

    def __init__(self, state_dir: Path, *, generation: str = "ROOT_LOCAL_GENERATION_001"):
        super().__init__(state_dir, generation=generation)
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                """CREATE TABLE IF NOT EXISTS root_owner_claims(
                    claim_id TEXT PRIMARY KEY,
                    task_id TEXT UNIQUE NOT NULL REFERENCES work(task_id),
                    generation TEXT NOT NULL,
                    mission_id TEXT NOT NULL,
                    worker_label TEXT NOT NULL,
                    session_label TEXT NOT NULL,
                    token_sha256 TEXT NOT NULL,
                    source_plan_sha256 TEXT NOT NULL,
                    effect_scope TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('RESERVED','EFFECTING','COMPLETE')),
                    effect_receipt_id TEXT,
                    owner_local_only INTEGER NOT NULL CHECK(owner_local_only=1)
                )"""
            )
            con.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_root_owner_active_claim_per_session "
                "ON root_owner_claims(session_label) "
                "WHERE status IN ('RESERVED','EFFECTING')"
            )
            con.execute(
                """CREATE TABLE IF NOT EXISTS root_owner_compensations(
                    compensation_id TEXT PRIMARY KEY,
                    claim_id TEXT UNIQUE NOT NULL,
                    task_id TEXT UNIQUE NOT NULL,
                    effect_receipt_id TEXT NOT NULL,
                    target_identity_json TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('AUTHORIZED','COMPLETE'))
                )"""
            )
            con.execute(
                """CREATE TABLE IF NOT EXISTS root_owner_publications(
                    claim_id TEXT PRIMARY KEY REFERENCES root_owner_claims(claim_id),
                    task_id TEXT UNIQUE NOT NULL REFERENCES work(task_id),
                    source_plan_sha256 TEXT NOT NULL,
                    receipt_id TEXT UNIQUE NOT NULL REFERENCES owner_local_receipts(receipt_id),
                    receipt_digest TEXT UNIQUE NOT NULL,
                    target_identity_json TEXT NOT NULL,
                    authority_effect TEXT NOT NULL CHECK(authority_effect='NONE'),
                    owner_local_only INTEGER NOT NULL CHECK(owner_local_only=1)
                )"""
            )
            con.commit()
        # Fresh resume observation. No writes merely for opening a runtime.
        # Preserve incumbent custody error classification before the
        # additional source-bound R011 observation. No authority relaxation.
        self.store.verify_chain()
        with connection(self.db) as con:
            con.execute("BEGIN")
            _event_chain(con)
            self.continuation_bootstrap = self._continuation_observation(con, "INITIALIZE_OR_RESUME")
            con.rollback()

    def _continuation_observation(self, con, phase):
        # Use the same existing R011 decision logic on this transaction's exact
        # postimage. This is an advisory workflow observation, NOT permission.
        work = dict(con.execute("SELECT status, COUNT(*) FROM work GROUP BY status").fetchall())
        claims = dict(con.execute("SELECT status, COUNT(*) FROM root_owner_claims GROUP BY status").fetchall())
        learning = con.execute("SELECT COUNT(*) FROM learning WHERE accepted=1").fetchone()[0]
        receipts = con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
        decision = _decision_from_counts(work, claims, learning, receipts)
        try:
            if decision == "PENDING_REQUIRES_EXISTING_ROOT_CLAIM_GATE":
                scope_observation = _pending_scope_counts(con, work.get("PENDING", 0))
                decision = _scope_aware_decision(decision, scope_observation)
            policy = _continuous_increment_disposition(decision)
        except (NextWorkRefused, sqlite3.Error, OSError, ValueError, KeyError, TypeError) as exc:
            # Do not strand already-owned work or make missing advisory policy
            # a new effect veto. Refuse automatic selection from this observation.
            return {"phase": phase, "decision": decision,
                    "status": "CONTINUATION_POLICY_TECHNICAL_HOLD",
                    "failure_type": type(exc).__name__,
                    "policy_sha256": None,
                    "advisory_next_action": "REPAIR_POLICY_SOURCE_BEFORE_AUTOMATIC_SELECTION",
                    "checkpoint_requires_owner_prompt": False,
                    "human_gate": "NOT_EVALUATED_BY_SCOPED_CUSTODY",
                    "permission_effect": "NONE", "native_root_accepted": False}
        return dict(policy, phase=phase, decision=decision,
                    status="VERIFIED_CONTINUATION_POLICY_OBSERVATION")

    def _record_continuation(self, con, *, phase, claim_id, task_id, receipt_id=None, recovery_observation=None):
        # One existing event chain, no parallel policy ledger or scheduler.
        obs = self._continuation_observation(con, phase)
        self.store._append_event(con, "ROOT_LOCAL_CONTINUATION_POLICY_OBSERVED", {
            "claim_id": claim_id, "task_id": task_id, "receipt_id": receipt_id,
            "observation": obs, "recovery_observation": recovery_observation,
            "authority_effect": "NONE",
        })
        return obs

    def _sf3_validate_plan_focus(self, con, task, plan, *, allow_legacy_held=False):
        # Original event chain, not a caller flag or a new authority table.
        try:
            _event_chain(con)
            rows = con.execute(
                "SELECT payload_json FROM events WHERE event_type='ROOT_LOCAL_EFFECT_BOUND' "
                "AND json_extract(payload_json,'$.task_id')=?", (task["task_id"],)
            ).fetchall()
            require(len(rows) == 1, "SF3_EFFECT_BINDING_NOT_UNIQUE")
            bound = json.loads(rows[0][0])
            legacy = {"task_id": task["task_id"], "relative_path": plan["root_local_effect"]["relative_path"],
                      "authority_effect": "NONE"}
            if bound == legacy and "skeleton_first_focus" not in plan:
                require(allow_legacy_held, "SF3_LEGACY_UNBOUND_NEW_CLAIM_REFUSED")
                return None
            require("skeleton_first_focus" in plan, "SF3_PERSISTED_FOCUS_MISSING")
            expected = derive_skeleton_first_focus(plan, task["task_id"])
            require(plan["skeleton_first_focus"] == expected, "SF3_PERSISTED_FOCUS_DRIFT")
            require(bound == dict(legacy, focus_digest=expected["focus_digest"],
                                  principle_sha256=SF3_POLICY_SHA256,
                                  source_plan_sha256=digest(task["intent_json"])), "SF3_EFFECT_BINDING_DRIFT")
            return expected
        except (RootLocalRuntimeError, NextWorkRefused, KeyError, TypeError, ValueError) as exc:
            raise CustodyRefused("SF3_FOCUS_SOURCE_UNQUALIFIED:" + str(exc)) from exc

    def _plan_is_eligible(self, task: Mapping[str, Any], mission: str, *, con=None, allow_legacy_held=False) -> tuple[dict[str, Any], str]:
        require(
            task["domain"] == "TEST_DOMAIN_A"
            and task["privacy_class"] == "TEST_ONLY"
            and task["generation"] == self.generation
            and task["status"] == "PENDING",
            "ROOT_TASK_SCOPE_OR_STATE_REFUSED",
        )
        plan = json.loads(task["intent_json"])
        require(plan.get("root_mission_id") == MISSION_ID == mission, "ROOT_PRIMARY_MISSION_REQUIRED")
        require(plan.get("execution_mode") == "VERIFIED_SOURCE_BOUND_CANDIDATE", "ROOT_EXECUTION_MODE_REFUSED")
        effect = plan.get("root_local_effect")
        require(
            isinstance(effect, dict)
            and effect.get("authority_effect") == "NONE"
            and effect.get("generation") == self.generation
            and effect.get("execution_mode") == "OWNER_LOCAL_CANDIDATE",
            "ROOT_PROTECTED_EFFECT_REFUSED",
        )
        self._validate_plan_sources(plan)
        if con is None:
            # Existing external read-only caller retains its signature.
            with connection(self.db) as reader:
                self._sf3_validate_plan_focus(reader, task, plan, allow_legacy_held=allow_legacy_held)
        else:
            self._sf3_validate_plan_focus(con, task, plan, allow_legacy_held=allow_legacy_held)
        return plan, path_scope(effect["relative_path"])

    # Each contact is a validated claim-token observation, not a lease renewal.
    _ATOMIC_CONTACT_EVENT = "ROOT_LOCAL_ATOMIC_CLAIM_CONTACT_OBSERVED"

    def _atomic_local_frontier(self, con):
        chain=_event_chain(con)
        tail=con.execute("SELECT sequence,event_digest FROM events WHERE event_type<>? ORDER BY sequence DESC LIMIT 1",(self._ATOMIC_CONTACT_EVENT,)).fetchone()
        tasks=[list(x) for x in con.execute("SELECT task_id,generation,status,receipt_id,intent_json FROM work ORDER BY task_id")]
        claims=[list(x) for x in con.execute("SELECT claim_id,task_id,generation,mission_id,worker_label,session_label,source_plan_sha256,effect_scope,status,effect_receipt_id FROM root_owner_claims ORDER BY claim_id")]
        body={"generation":self.generation,"semantic_event_tail":list(tail) if tail else None,
              "tasks":[[*x[:4],digest(x[4])] for x in tasks],"claims":claims}
        return {"schema":"BG_ROOT_ATOMIC_LOCAL_FRONTIER_V1","frontier_sha256":digest(canonical(body)),
                "observed_event_chain":chain,"local_task_count":len(tasks),"local_claim_count":len(claims),
                "scope":"ONE_OWNER_LOCAL_RUNTIME_ONLY","full_R260_delivery_binding":"NOT_ESTABLISHED",
                "authority_effect":"NONE","dispatchable":False,"root_native_accepted":False}

    def _atomic_ro(self):
        # The caller closes the returned connection and rolls back its snapshot.
        con=sqlite3.connect(Path(self.db).as_uri()+"?mode=ro",uri=True,timeout=4,isolation_level=None)
        con.row_factory=sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        return con

    def read_atomic_local_frontier(self):
        from contextlib import closing
        with closing(self._atomic_ro()) as con:
            value=self._atomic_local_frontier(con)
            con.rollback()
            return value

    @staticmethod
    def _contact_time(value):
        from datetime import datetime,timezone
        try:
            t=datetime.fromisoformat(value)
            require(t.utcoffset() is not None,"ATOMIC_CONTACT_TIMEZONE")
            return t.astimezone(timezone.utc)
        except (TypeError,ValueError) as exc:
            raise CustodyRefused("ATOMIC_CONTACT_CLOCK_INVALID") from exc

    def _atomic_claim_binding(self,con,row):
        rs=con.execute("SELECT sequence,payload_json FROM events WHERE event_type='ROOT_LOCAL_EXCLUSIVE_TASK_CLAIMED' AND json_extract(payload_json,'$.claim_id')=? ORDER BY sequence",(row["claim_id"],)).fetchall()
        require(len(rs)==1,"ATOMIC_RESERVATION_EVENT_MISSING_OR_CONFLICTED")
        event=json.loads(rs[0][1])
        require(event["task_id"]==row["task_id"] and event["claim_id"]==row["claim_id"]
                and event["scope"]==row["effect_scope"] and event["authority_effect"]=="NONE","ATOMIC_RESERVATION_BINDING")
        bound=event.get("frontier_binding_sha256")
        if bound is not None:
            require(isinstance(bound,str) and re.fullmatch("[A-F0-9]{64}",bound) is not None and event.get("frontier_task_plan_sha256")==row["source_plan_sha256"],"ATOMIC_RESERVATION_FRONTIER_BINDING")
        return {"claim_event_sequence":rs[0][0],"claim_frontier_binding_sha256":bound,
                "claim_frontier_event_chain":event.get("frontier_event_chain")}

    def _claim_contact_history(self,con,row):
        binding=self._atomic_claim_binding(con,row)
        history=[];prior=None;seen=set();last_time=None
        for e in con.execute("SELECT sequence,event_digest,payload_json FROM events WHERE event_type=? AND json_extract(payload_json,'$.claim_id')=? ORDER BY sequence",(self._ATOMIC_CONTACT_EVENT,row["claim_id"])):
            x=json.loads(e["payload_json"])
            require(x["claim_id"]==row["claim_id"] and x["task_id"]==row["task_id"]
                and x["worker_label"]==row["worker_label"] and x["session_label"]==row["session_label"]
                and x["generation"]==row["generation"] and x["source_plan_sha256"]==row["source_plan_sha256"]
                and x["effect_scope"]==row["effect_scope"] and x["authority_effect"]=="NONE"
                and x["root_native_accepted"] is False and x["renews_custody"] is False
                and x["heartbeat_sequence"]==len(history)+1 and x["previous_contact_event_digest"]==prior
                and x["request_id"] not in seen
                and x["claim_frontier_binding_sha256"]==binding["claim_frontier_binding_sha256"]
                and x["claim_reservation_event_sequence"]==binding["claim_event_sequence"]
                and e["sequence"]>binding["claim_event_sequence"],"ATOMIC_CONTACT_CHAIN_BINDING")
            stamp=self._contact_time(x["observed_at_utc"])
            require(last_time is None or stamp>=last_time,"ATOMIC_CONTACT_CLOCK_REGRESSION")
            last_time=stamp;seen.add(x["request_id"]);prior=e["event_digest"]
            history.append(dict(x,event_sequence=e["sequence"],event_digest=e["event_digest"]))
        return history

    def _claim_progress(self,con,row):
        events=con.execute("SELECT sequence,payload_json FROM events WHERE event_type='ROOT_LOCAL_CONTINUATION_POLICY_OBSERVED' AND json_extract(payload_json,'$.claim_id')=? ORDER BY sequence",(row["claim_id"],)).fetchall()
        if not events:return {"phase":"NOT_OBSERVED","event_sequence":None}
        e=events[-1];v=json.loads(e["payload_json"])
        require(v["task_id"]==row["task_id"] and v["claim_id"]==row["claim_id"] and v["authority_effect"]=="NONE"
                and v["observation"]["permission_effect"]=="NONE","ATOMIC_PROGRESS_BINDING")
        return {"phase":v["observation"]["phase"],"event_sequence":e["sequence"]}

    def record_claim_contact(self,claim,*,request_id):
        from datetime import datetime,timezone
        require(isinstance(request_id,str) and re.fullmatch("[a-f0-9]{32}",request_id) is not None,"ATOMIC_CONTACT_REQUEST_ID")
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            frontier=self._atomic_local_frontier(con)
            row,task,plan=self._validate_held(con,claim,states=("RESERVED","EFFECTING"))
            history=self._claim_contact_history(con,row)
            replay=next((x for x in history if x["request_id"]==request_id),None)
            if replay is not None:
                con.rollback()
                return dict(replay,replayed=True,refreshes_contact=False)
            now=datetime.now(timezone.utc)
            require(not history or now>=self._contact_time(history[-1]["observed_at_utc"]),"ATOMIC_CONTACT_CLOCK_REGRESSION")
            progress=self._claim_progress(con,row)
            binding=self._atomic_claim_binding(con,row)
            require(claim.get("frontier_binding_sha256")==binding["claim_frontier_binding_sha256"],"ATOMIC_CONTACT_PRESENTED_FRONTIER_DRIFT")
            value={"schema":"BG_ROOT_ATOMIC_CLAIM_CONTACT_V1","claim_id":row["claim_id"],
                   "task_id":row["task_id"],"worker_label":row["worker_label"],"session_label":row["session_label"],
                   "generation":row["generation"],"source_plan_sha256":row["source_plan_sha256"],
                   "effect_scope":row["effect_scope"],"claim_status":row["status"],
                   "request_id":request_id,"heartbeat_sequence":len(history)+1,
                   "previous_contact_event_digest":history[-1]["event_digest"] if history else None,
                   "observed_at_utc":now.isoformat(),"local_frontier_sha256":frontier["frontier_sha256"],
                   "progress":progress,"contact_scope":"VALIDATED_OWNER_LOCAL_CLAIM_TOKEN_CONTACT",
                   "claim_frontier_binding_sha256":binding["claim_frontier_binding_sha256"],
                   "claim_reservation_event_sequence":binding["claim_event_sequence"],
                   "renews_custody":False,"authority_effect":"NONE","root_native_accepted":False}
            self.store._append_event(con,self._ATOMIC_CONTACT_EVENT,value)
            persisted=self._claim_contact_history(con,row)[-1]
            con.commit()
            return dict(persisted,replayed=False,refreshes_contact=True)

    def read_atomic_claim_scope(self,claim_id,*,freshness_seconds,stall_observation_seconds):
        from contextlib import closing
        from datetime import datetime,timezone
        import math
        require(all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (freshness_seconds,stall_observation_seconds)),"ATOMIC_CONTACT_POLICY_INVALID")
        with closing(self._atomic_ro()) as con:
            frontier=self._atomic_local_frontier(con)
            row=con.execute("SELECT claim_id,task_id,worker_label,session_label,generation,source_plan_sha256,effect_scope,status,effect_receipt_id FROM root_owner_claims WHERE claim_id=?",(claim_id,)).fetchone()
            require(row is not None,"CLAIM_NOT_FOUND")
            history=self._claim_contact_history(con,row);progress=self._claim_progress(con,row)
            last=history[-1] if history else None;age=None;interval=None
            liveness="NO_SCOPED_CONTACT_OBSERVED";frontier_status="NOT_OBSERVED";stalled="NOT_ESTABLISHED"
            if last:
                age=(datetime.now(timezone.utc)-self._contact_time(last["observed_at_utc"])).total_seconds()
                liveness=("CONTACT_CLOCK_UNQUALIFIED" if age<0 else
                          "RECENT_VALIDATED_CLAIM_CONTACT" if age<=freshness_seconds else
                          "STALE_CONTACT_CUSTODY_RECONCILIATION_REQUIRED")
                frontier_status=("MATCHES_CURRENT_LOCAL_FRONTIER" if last["local_frontier_sha256"]==frontier["frontier_sha256"] else "LOCAL_FRONTIER_MOVED_REOBSERVE")
                same=[x for x in history if x["progress"]==progress]
                if liveness=="RECENT_VALIDATED_CLAIM_CONTACT" and len(same)>=2:
                    interval=(self._contact_time(same[-1]["observed_at_utc"])-self._contact_time(same[0]["observed_at_utc"])).total_seconds()
                    if interval>=stall_observation_seconds:stalled="NO_PROGRESS_OVER_OBSERVED_CONTACT_INTERVAL"
            selected=self._atomic_claim_binding(con,row)
            if row["status"]=="COMPLETE":
                liveness="TERMINAL_CLAIM_NO_CONTACT_REQUIRED";stalled="NOT_APPLICABLE"
            result={"schema":"BG_ROOT_ATOMIC_CLAIM_SCOPE_V1","claim_id":claim_id,
                "task_id":row["task_id"],"worker_label":row["worker_label"],"session_label":row["session_label"],
                "claim_status":row["status"],"latest_contact":last,"contact_count":len(history),
                "contact_age_seconds":age,"contact_freshness_seconds":freshness_seconds,"stall_observation_seconds":stall_observation_seconds,
                "contact_classification":liveness,"frontier_contact_status":frontier_status,"current_frontier":frontier,
                "selection_preimage":selected,"progress":progress,"observed_no_progress_interval_seconds":interval,
                "progress_classification":stalled,"settlement_readback_required":row["status"]=="COMPLETE",
                "full_R260_delivery_binding":"NOT_ESTABLISHED","process_liveness_proven":False,
                "custody_expired_or_released_by_observer":False,"automatic_retry_performed":False,
                "authority_effect":"NONE","root_native_accepted":False,"dispatchable":False}
            con.rollback();return result


    # Explicit allowed-task cohort, not a worker grant. The V1 continuation
    # path retains its original all-held-custody precedence. V2 can reserve
    # only while every already-held claim is an exact scoped reservation;
    # no unresolved EFFECTING claim can enter this reservation cohort.
    _SCOPED_FRONTIER_SCHEMA = "BG_ROOT_LOCAL_SCOPED_CLAIM_FRONTIER_V2"
    _SCOPED_RESERVATION_KIND = "EXACT_OWNER_LOCAL_ALLOWED_TASK_RESERVATION"

    def _scoped_held_roster(self,con):
        rows=con.execute("SELECT * FROM root_owner_claims WHERE status IN ('RESERVED','EFFECTING') ORDER BY claim_id").fetchall()
        roster=[]
        for row in rows:
            task=con.execute("SELECT task_id,domain,privacy_class,intent_json,generation,status FROM work WHERE task_id=?",(row["task_id"],)).fetchone()
            require(task is not None and task["status"]=="PENDING" and task["generation"]==self.generation and row["generation"]==self.generation and row["mission_id"]==MISSION_ID,"SCOPED_HELD_TASK_BINDING")
            plan,scope=self._plan_is_eligible(task,MISSION_ID,con=con,allow_legacy_held=True)
            require(scope==row["effect_scope"] and digest(task["intent_json"])==row["source_plan_sha256"],"SCOPED_HELD_PLAN_BINDING")
            binding=self._atomic_claim_binding(con,row)
            events=con.execute("SELECT event_digest,payload_json FROM events WHERE sequence=?",(binding["claim_event_sequence"],)).fetchall()
            require(len(events)==1,"SCOPED_RESERVATION_EVENT_MISSING")
            event=json.loads(events[0]["payload_json"])
            kind=event.get("frontier_scope_admission")
            if kind is not None:
                require(kind==self._SCOPED_RESERVATION_KIND and event.get("frontier_scope_task_id")==row["task_id"] and binding["claim_frontier_binding_sha256"] is not None and re.fullmatch("[A-F0-9]{64}",str(event.get("frontier_held_roster_sha256"))) is not None,"SCOPED_RESERVATION_MARKER_INVALID")
            history=self._claim_contact_history(con,row)
            latest=history[-1] if history else None
            roster.append({"claim_id":row["claim_id"],"task_id":row["task_id"],"generation":row["generation"],
                           "worker_label":row["worker_label"],"session_label":row["session_label"],
                           "scope":scope,"status":row["status"],"source_plan_sha256":row["source_plan_sha256"],
                           "reservation_event_digest":events[0]["event_digest"],"reservation_kind":kind,
                           "contact_event_digest":latest["event_digest"] if latest else None,
                           "contact_claim_status":latest["claim_status"] if latest else None})
        require(len({r["session_label"] for r in roster})==len(roster),"SCOPED_HELD_SESSION_CONFLICT")
        require(not any(scope_collides(a["scope"],b["scope"]) for i,a in enumerate(roster) for b in roster[i+1:]),"SCOPED_HELD_SCOPE_CONFLICT")
        return roster

    def read_scoped_claim_frontier(self,task_id):
        from contextlib import closing
        require(isinstance(task_id,str) and re.fullmatch("TARGET_TASK:[A-F0-9]{32}",task_id) is not None,"SCOPED_TARGET_INVALID")
        with closing(self._atomic_ro()) as con:
            chain=_event_chain(con)
            tasks={}
            for t in con.execute("SELECT task_id,status,generation,intent_json,domain,privacy_class FROM work ORDER BY task_id"):
                require(t["domain"]=="TEST_DOMAIN_A" and t["privacy_class"]=="TEST_ONLY" and t["generation"]==self.generation,"FRONTIER_TASK_SCOPE_INVALID")
                tasks[t["task_id"]]={"status":t["status"],"generation":t["generation"],"intent_sha256":digest(t["intent_json"])}
            require(task_id in tasks,"SCOPED_TARGET_NOT_OBSERVED")
            claims=dict(con.execute("SELECT status,COUNT(*) FROM root_owner_claims GROUP BY status").fetchall())
            held=self._scoped_held_roster(con)
            result={"schema":self._SCOPED_FRONTIER_SCHEMA,"event_chain":chain,"tasks":tasks,"claims":claims,"target_task_id":task_id,"held_claims":held}
            con.rollback()
            return result

    def claim_next(
        self,
        *,
        worker_label: str,
        session_label: str,
        mission_id: str = MISSION_ID,
        allowed_task_ids: set[str] | None = None,
        worker_labels: Mapping[str, str] | None = None,
        session_labels: Mapping[str, str] | None = None,
        expected_frontier: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        auth_label(worker_label)
        auth_label(session_label)
        enforce_root_mission()
        require(mission_id == MISSION_ID, "ROOT_MISSION_NOT_SELECTED")
        self.store.verify_chain()
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            frontier_binding = None
            scoped=False
            if expected_frontier is not None:
                f = expected_frontier
                require(isinstance(f,Mapping),"FRONTIER_EXPECTATION_FIELDS_INVALID")
                scoped=f.get("schema")==self._SCOPED_FRONTIER_SCHEMA
                base_fields={"schema","event_chain","tasks","claims"}
                require((scoped and set(f)==base_fields|{"target_task_id","held_claims"}) or
                        (set(f)==base_fields and f["schema"]=="BG_ROOT_LOCAL_CLAIM_FRONTIER_V1"),
                        "FRONTIER_EXPECTATION_FIELDS_INVALID")
                if scoped:
                    require(isinstance(f["target_task_id"],str) and re.fullmatch("TARGET_TASK:[A-F0-9]{32}",f["target_task_id"]) is not None
                            and type(allowed_task_ids) is set and allowed_task_ids=={f["target_task_id"]} and type(f["held_claims"]) is list,
                            "SCOPED_EXACT_ALLOWED_TASK_REQUIRED")
                expected_chain = f["event_chain"]
                require(isinstance(expected_chain, dict)
                        and set(expected_chain) == {"checked","count","tip_sha256"}
                        and expected_chain["checked"] is True
                        and type(expected_chain["count"]) is int and expected_chain["count"] >= 0
                        and isinstance(expected_chain["tip_sha256"],str)
                        and re.fullmatch("[A-F0-9]{64}",expected_chain["tip_sha256"]) is not None,
                        "FRONTIER_EVENT_CHAIN_INVALID")
                require(isinstance(f["tasks"],dict) and isinstance(f["claims"],dict),
                        "FRONTIER_CENSUS_INVALID")
                for task_id, item in f["tasks"].items():
                    require(isinstance(task_id,str) and re.fullmatch("TARGET_TASK:[A-F0-9]{32}",task_id) is not None
                            and isinstance(item,dict) and set(item)=={"status","generation","intent_sha256"}
                            and item["status"] in ("PENDING","COMPLETE") and item["generation"]==self.generation
                            and isinstance(item["intent_sha256"],str)
                            and re.fullmatch("[A-F0-9]{64}",item["intent_sha256"]) is not None,
                            "FRONTIER_TASK_EXPECTATION_INVALID")
                require(all(k in ("RESERVED","EFFECTING","COMPLETE") and type(v) is int and v>0
                            for k,v in f["claims"].items()),"FRONTIER_CLAIM_EXPECTATION_INVALID")
                frontier_binding = digest(canonical(f))
                # Validate the entire actual event chain and its expected prefix
                # under the SAME write transaction that would reserve a claim.
                actual_chain = _event_chain(con)
                count = expected_chain["count"]
                require(count <= actual_chain["count"],"FRONTIER_EVENT_PREFIX_CHANGED")
                prefix = con.execute("SELECT event_digest FROM events ORDER BY sequence LIMIT 1 OFFSET ?",(count-1,)).fetchone() if count else ("0"*64,)
                require(prefix is not None and prefix[0]==expected_chain["tip_sha256"],
                        "FRONTIER_EVENT_PREFIX_CHANGED")
                if actual_chain != expected_chain:
                    con.rollback()
                    return {"schema":CLAIM_SCHEMA,"status":"FRONTIER_MOVED_BEFORE_CLAIM",
                            "expected_frontier_sha256":frontier_binding,"observed_event_chain":actual_chain,
                            "claim_reserved":False,"effect_started":False,"root_native_accepted":False,
                            "authority_effect":"NONE"}
                actual_tasks={}
                for task in con.execute("SELECT task_id,status,generation,intent_json,domain,privacy_class FROM work ORDER BY task_id"):
                    require(task["domain"]=="TEST_DOMAIN_A" and task["privacy_class"]=="TEST_ONLY",
                            "FRONTIER_TASK_SCOPE_INVALID")
                    actual_tasks[task["task_id"]]={"status":task["status"],"generation":task["generation"],
                                                   "intent_sha256":digest(task["intent_json"])}
                actual_claims=dict(con.execute("SELECT status,COUNT(*) FROM root_owner_claims GROUP BY status").fetchall())
                require(actual_tasks==f["tasks"] and actual_claims==f["claims"],
                        "FRONTIER_CUSTODY_PREIMAGE_CHANGED")
                if scoped:
                    held=self._scoped_held_roster(con)
                    require(held==f["held_claims"],"SCOPED_HELD_ROSTER_CHANGED")
                    require(not actual_claims.get("EFFECTING"),"SCOPED_EFFECTING_RECONCILIATION_REQUIRED")
                    require(all(h["status"]=="RESERVED" and h["reservation_kind"]==self._SCOPED_RESERVATION_KIND
                                and h["contact_event_digest"] is not None and h["contact_claim_status"]=="RESERVED" for h in held),
                            "SCOPED_PRIOR_RESERVATION_UNQUALIFIED")
                    require(f["target_task_id"] in actual_tasks,"SCOPED_TARGET_NOT_OBSERVED")
                else:
                    require(not actual_claims.get("RESERVED") and not actual_claims.get("EFFECTING"),
                            "FRONTIER_HELD_CUSTODY_RECONCILIATION_REQUIRED")
            # Owner-local session cardinality is enforced inside BEGIN IMMEDIATE,
            # with an independent SQLite partial unique index for active custody.
            active_session = con.execute(
                "SELECT claim_id FROM root_owner_claims "
                "WHERE session_label=? AND status IN ('RESERVED','EFFECTING') LIMIT 1",
                (session_label,),
            ).fetchone()
            if active_session is not None:
                con.commit()
                return {
                    "schema": CLAIM_SCHEMA, "status": "WORKER_SESSION_ACTIVE_CLAIM_REFUSED",
                    "blocked_count": 1, "root_native_accepted": False,
                    "authority_effect": "NONE",
                }
            used = [row[0] for row in con.execute("SELECT effect_scope FROM root_owner_claims").fetchall()]
            rows = con.execute(
                "SELECT task_id,domain,privacy_class,intent_json,generation,status FROM work WHERE status='PENDING' ORDER BY task_id"
            ).fetchall()
            blocked = 0
            for task in rows:
                if allowed_task_ids is not None and task["task_id"] not in allowed_task_ids:
                    continue
                try:
                    plan, scope = self._plan_is_eligible(task, mission_id, con=con)
                except CustodyRefused:
                    blocked += 1
                    continue
                if any(scope_collides(scope, prior) for prior in used):
                    blocked += 1
                    continue
                # Bind the actual selected per-task labels, not merely the
                # caller's default labels checked at the method entrance.
                effective_worker = auth_label(
                    (worker_labels or {}).get(task["task_id"], worker_label)
                )
                effective_session = auth_label(
                    (session_labels or {}).get(task["task_id"], session_label)
                )
                if con.execute(
                    "SELECT claim_id FROM root_owner_claims "
                    "WHERE session_label=? AND status IN ('RESERVED','EFFECTING') LIMIT 1",
                    (effective_session,),
                ).fetchone() is not None:
                    con.commit()
                    return {
                        "schema": CLAIM_SCHEMA,
                        "status": "WORKER_SESSION_ACTIVE_CLAIM_REFUSED",
                        "blocked_count": 1,
                        "root_native_accepted": False,
                        "authority_effect": "NONE",
                    }
                token = secrets.token_urlsafe(32)
                plan_digest = digest(task["intent_json"])
                body = {
                    "task_id": task["task_id"], "generation": self.generation,
                    "mission_id": mission_id,
                    "worker_label": effective_worker,
                    "session_label": effective_session,
                    "source_plan_sha256": plan_digest,
                    "scope": scope, "nonce": secrets.token_hex(16),
                }
                claim_id = "TARGET_ROOT_OWNER_CLAIM:" + digest(canonical(body))[:32]
                con.execute(
                    """INSERT INTO root_owner_claims(
                       claim_id,task_id,generation,mission_id,worker_label,session_label,
                       token_sha256,source_plan_sha256,effect_scope,status,owner_local_only)
                       VALUES(?,?,?,?,?,?,?,?,?,'RESERVED',1)""",
                    (claim_id, task["task_id"], self.generation, mission_id,
                     body["worker_label"], body["session_label"],
                     hexhash(token.encode("ascii")), plan_digest, scope),
                )
                self.store._append_event(con, "ROOT_LOCAL_EXCLUSIVE_TASK_CLAIMED", {
                    "task_id": task["task_id"], "claim_id": claim_id, "scope": scope,
                    "mission_id": mission_id, "owner_local_only": True, "authority_effect": "NONE",
                    **({"frontier_binding_sha256":frontier_binding,
                        "frontier_event_chain":expected_frontier["event_chain"],
                        "frontier_task_plan_sha256":plan_digest} if frontier_binding is not None else {}),
                    **({"frontier_scope_admission":self._SCOPED_RESERVATION_KIND,
                        "frontier_scope_task_id":task["task_id"],
                        "frontier_held_roster_sha256":digest(canonical(f["held_claims"]))} if scoped else {}),
                })
                continuation = self._record_continuation(con, phase="CLAIM_RESERVED", claim_id=claim_id, task_id=task["task_id"])
                con.commit()
                return {
                    "continuation": continuation,
                    "schema": CLAIM_SCHEMA, "status": "RESERVED", "claim_id": claim_id,
                    "task_id": task["task_id"], "token": token, "mission_id": mission_id,
                    "worker_label": body["worker_label"], "session_label": body["session_label"],
                    "scope": scope, "source_plan_sha256": plan_digest,
                    "skeleton_first_focus": plan["skeleton_first_focus"],
                    **({"frontier_binding_sha256":frontier_binding} if frontier_binding is not None else {}),
                    "root_native_accepted": False, "authority_effect": "NONE",
                }
            con.commit()
            return {
                "schema": CLAIM_SCHEMA, "status": "NO_ELIGIBLE_ROOT_WORK", "blocked_count": blocked,
                "root_native_accepted": False, "authority_effect": "NONE",
            }

    def _validate_held(
        self, con, claim: Mapping[str, Any], *, states: tuple[str, ...] = ("RESERVED",)
    ):
        enforce_root_mission()
        require(isinstance(claim, Mapping), "CLAIM_NOT_OBJECT")
        claim_id = claim.get("claim_id")
        token = claim.get("token")
        require(isinstance(token, str) and len(token) >= 30, "EXACT_CLAIM_TOKEN_REQUIRED")
        row = con.execute("SELECT * FROM root_owner_claims WHERE claim_id=?", (claim_id,)).fetchone()
        require(row is not None, "CLAIM_NOT_FOUND")
        require(row["status"] in states, "CLAIM_ALREADY_EFFECTING_OR_FINISHED")
        require(
            row["worker_label"] == claim.get("worker_label")
            and row["session_label"] == claim.get("session_label")
            and row["mission_id"] == claim.get("mission_id") == MISSION_ID
            and row["token_sha256"] == hexhash(token.encode("ascii")),
            "CLAIM_WORKER_SESSION_TOKEN_MISMATCH",
        )
        require(row["generation"] == self.generation, "CLAIM_GENERATION_CHANGED")
        require(
            row["source_plan_sha256"] == claim.get("source_plan_sha256")
            and row["effect_scope"] == claim.get("scope"),
            "CLAIM_SOURCE_OR_SCOPE_DRIFT",
        )
        task = con.execute(
            "SELECT task_id,domain,privacy_class,intent_json,generation,status FROM work WHERE task_id=?",
            (row["task_id"],),
        ).fetchone()
        require(task is not None, "CLAIM_TASK_MISSING")
        plan, scope = self._plan_is_eligible(task, MISSION_ID, con=con, allow_legacy_held=True)
        if "skeleton_first_focus" in claim:
            require(claim["skeleton_first_focus"] == plan.get("skeleton_first_focus"), "SF3_PRESENTED_FOCUS_DRIFT")
        require(scope == row["effect_scope"] and digest(task["intent_json"]) == row["source_plan_sha256"], "EFFECT_SIDE_PLAN_CHANGED")
        require(claim.get("task_id") == row["task_id"], "CLAIM_TASK_ID_MISMATCH")
        return row, task, plan

    @contextmanager
    def _hold_witnessed_target(self, workspace: Path, receipt: Mapping[str, Any]):
        """Hold the exact, unchanged, non-reparse published file to finalization.

        This is Windows owner-local evidence, not Root-native proof or a
        defense against an already compromised kernel/effect owner.
        """
        require(os.name == "nt", "R115_WINDOWS_PROVENANCE_HANDLE_REQUIRED")
        workspace = Path(workspace).resolve()
        target = LocalWorkspaceEffect(
            workspace, generation=self.generation
        )._target(receipt.get("relative_path"))
        with ExitStack() as stack:
            for parent in _windows_parent_paths(workspace, target):
                stack.enter_context(_windows_directory_handle(parent))
            _source_ancestors_not_reparse(target)
            opened = stack.enter_context(_open_source_readonly_no_write_share(target))
            stat_result = os.fstat(opened.fileno())
            identity = {"st_dev": int(stat_result.st_dev), "st_ino": int(stat_result.st_ino)}
            require(
                target.is_file() and not target.is_symlink()
                and _file_identity(target) == identity == receipt.get("target_identity"),
                "R115_PUBLICATION_TARGET_IDENTITY_CHANGED",
            )
            require(hexhash(opened.read()) == receipt.get("content_sha256"),
                    "R115_PUBLICATION_TARGET_DIGEST_CHANGED")
            yield target, identity
            require(_file_identity(target) == identity,
                    "R115_PUBLICATION_TARGET_CHANGED_DURING_FINALIZATION")

    def _record_witnessed_publication(
        self, claim: Mapping[str, Any], workspace: Path, receipt: Mapping[str, Any]
    ) -> None:
        """Persist effect-specific proof only after this claim creates a file.

        A crash before this durable commit remains ambiguous and MUST fail
        closed. A previously matching foreign file never qualifies.
        """
        require(
            receipt.get("schema") == RECEIPT_SCHEMA
            and receipt.get("generation") == self.generation
            and receipt.get("authority_effect") == "NONE"
            and receipt.get("native_acceptance") is False
            and receipt.get("created_new") is True
            and receipt.get("idempotent") is False,
            "R115_EFFECT_NOT_CREATED_BY_THIS_CLAIM",
        )
        with self._hold_witnessed_target(workspace, receipt):
            persisted = self.store.record_owner_local_receipt(receipt)
            require(persisted["status"] == "APPLIED",
                    "R115_PRE_FINALIZE_RECEIPT_NOT_APPLIED")
            with connection(self.db) as con:
                con.execute("BEGIN IMMEDIATE")
                row, task, plan = self._validate_held(
                    con, claim, states=("EFFECTING",)
                )
                require(row["effect_receipt_id"] is None,
                        "R115_CLAIM_ALREADY_FINALIZED")
                effect = plan["root_local_effect"]
                require(
                    receipt["relative_path"] == effect["relative_path"]
                    and path_scope(receipt["relative_path"]) == row["effect_scope"]
                    and receipt["content_sha256"]
                    == hexhash(effect["content"].encode("utf-8"))
                    and row["source_plan_sha256"] == digest(task["intent_json"]),
                    "R115_PUBLICATION_PLAN_OR_CONTENT_MISMATCH",
                )
                exists = con.execute(
                    "SELECT claim_id FROM root_owner_publications WHERE claim_id=?",
                    (row["claim_id"],),
                ).fetchone()
                require(exists is None,
                        "R115_DUPLICATE_PUBLICATION_WITNESS_REFUSED")
                con.execute(
                    """INSERT INTO root_owner_publications(
                        claim_id,task_id,source_plan_sha256,receipt_id,
                        receipt_digest,target_identity_json,authority_effect,
                        owner_local_only) VALUES(?,?,?,?,?,?,'NONE',1)""",
                    (
                        row["claim_id"],row["task_id"],
                        row["source_plan_sha256"],persisted["receipt_id"],
                        receipt["receipt_sha256"],
                        canonical(receipt["target_identity"]),
                    ),
                )
                self.store._append_event(
                    con, "ROOT_LOCAL_CLAIM_PUBLICATION_WITNESSED", {
                        "claim_id":row["claim_id"],
                        "task_id":row["task_id"],
                        "receipt_id":persisted["receipt_id"],
                        "receipt_digest":receipt["receipt_sha256"],
                        "authority_effect":"NONE",
                    },
                )
                con.commit()

    def _read_witnessed_publication(
        self, claim: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Demand complete, claim-bound durable provenance before finalization."""
        self.store.verify_chain()
        with connection(self.db) as con:
            row, task, plan = self._validate_held(
                con, claim, states=("EFFECTING",)
            )
            pub = con.execute(
                """SELECT claim_id,task_id,source_plan_sha256,receipt_id,
                          receipt_digest,target_identity_json,authority_effect,
                          owner_local_only
                   FROM root_owner_publications WHERE claim_id=?""",
                (row["claim_id"],),
            ).fetchone()
            require(pub is not None,
                    "RECOVERY_PUBLICATION_PROVENANCE_REQUIRED")
            require(
                pub["task_id"] == task["task_id"]
                and pub["source_plan_sha256"] == row["source_plan_sha256"]
                and pub["authority_effect"] == "NONE"
                and pub["owner_local_only"] == 1
                and row["effect_receipt_id"] is None,
                "R115_PUBLICATION_CLAIM_BINDING_INVALID",
            )
            stored = con.execute(
                """SELECT receipt_json,receipt_digest,status,authority_effect,
                          native_acceptance FROM owner_local_receipts
                   WHERE receipt_id=?""",
                (pub["receipt_id"],),
            ).fetchone()
            require(stored is not None,
                    "R115_PUBLISHED_OWNER_RECEIPT_MISSING")
            require(
                stored["status"] == "APPLIED"
                and stored["authority_effect"] == "NONE"
                and stored["native_acceptance"] == 0,
                "R115_PUBLISHED_RECEIPT_STATUS_INVALID",
            )
            receipt = json.loads(stored["receipt_json"])
            receipt_body = {
                key: value for key,value in receipt.items()
                if key != "receipt_sha256"
            }
            require(
                receipt.get("schema") == RECEIPT_SCHEMA
                and receipt.get("generation") == self.generation
                and receipt.get("created_new") is True
                and receipt.get("idempotent") is False
                and receipt.get("native_acceptance") is False
                and receipt.get("authority_effect") == "NONE"
                and stored["receipt_digest"] == pub["receipt_digest"]
                == receipt.get("receipt_sha256")
                == digest(canonical(receipt_body))
                and canonical(receipt.get("target_identity"))
                == pub["target_identity_json"]
                and receipt.get("relative_path") == plan["root_local_effect"]["relative_path"]
                and path_scope(receipt.get("relative_path")) == row["effect_scope"]
                and receipt.get("content_sha256")
                == hexhash(plan["root_local_effect"]["content"].encode("utf-8")),
                "R115_PUBLICATION_RECEIPT_OR_EFFECT_DRIFT",
            )
            expected_event = {
                "claim_id":row["claim_id"],
                "task_id":row["task_id"],
                "receipt_id":pub["receipt_id"],
                "receipt_digest":pub["receipt_digest"],
                "authority_effect":"NONE",
            }
            claims_events = [
                json.loads(item[0])
                for item in con.execute(
                    "SELECT payload_json FROM events WHERE event_type=?",
                    ("ROOT_LOCAL_CLAIM_PUBLICATION_WITNESSED",),
                ).fetchall()
            ]
            matches = [
                event for event in claims_events
                if event.get("claim_id") == row["claim_id"]
            ]
            require(
                len(matches) == 1 and matches[0] == expected_event,
                "R115_PUBLICATION_EVENT_BINDING_MISSING_OR_CONFLICTED",
            )
            return receipt

    def _finalize(self, claim: Mapping[str, Any], work: Mapping[str, Any], receipt: Mapping[str, Any], *, recovery_observation=None) -> dict[str, Any]:
        proven = self._read_witnessed_publication(claim)
        require(canonical(proven) == canonical(receipt),
                "R115_FINALIZATION_WITHOUT_MATCHING_PUBLICATION")
        stored_effect = self.store.record_owner_local_receipt(receipt)
        task_id = claim["task_id"]
        result = {
            "schema": "BG_ROOT_OWNER_LOCAL_EFFECT_RESULT_V1", "task_id": task_id,
            "effect": ROOT_LOCAL_EFFECT, "effect_receipt_id": stored_effect["receipt_id"],
            "effect_receipt_digest": receipt["receipt_sha256"], "relative_path": receipt["relative_path"],
            "content_sha256": receipt["content_sha256"], "authority_effect": "NONE",
            "native_acceptance": False, "pb_ready_work_consulted": False, "provider_calls": 0,
        }
        result_json = canonical(result)
        receipt_digest = digest(result_json)
        receipt_id = "TARGET_ROOT_LOCAL_RECEIPT:" + receipt_digest[:32]
        ack_digest = digest(canonical({
            "task_id": task_id, "receipt_digest": receipt_digest, "domain": work["domain"],
            "privacy_class": work["privacy_class"], "classification": "OWNER_LOCAL_VERIFIED_NONAUTHORITATIVE",
        }))
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            row, task, plan = self._validate_held(con, claim, states=("EFFECTING",))
            require(task["status"] == "PENDING", "TASK_ALREADY_COMPLETE_OR_CHANGED")
            require(row["effect_receipt_id"] is None, "CLAIM_ALREADY_FINALIZED")
            con.execute(
                "INSERT INTO receipts(receipt_id,task_id,effect,result_json,receipt_digest) VALUES(?,?,?,?,?)",
                (receipt_id, task_id, ROOT_LOCAL_EFFECT, result_json, receipt_digest),
            )
            self.store._append_event(con, "ROOT_LOCAL_CLAIMED_EFFECT_COMMITTED", {
                "task_id": task_id, "claim_id": row["claim_id"], "receipt_id": receipt_id, "authority_effect": "NONE",
            })
            con.execute(
                "INSERT INTO learning(task_id,receipt_id,domain,privacy_class,ack_digest,accepted) VALUES(?,?,?,?,?,1)",
                (task_id, receipt_id, work["domain"], work["privacy_class"], ack_digest),
            )
            con.execute("UPDATE work SET status='COMPLETE',receipt_id=? WHERE task_id=? AND status='PENDING'", (receipt_id, task_id))
            require(con.execute("SELECT changes()").fetchone()[0] == 1, "TASK_COMPLETION_CONCURRENCY_REFUSED")
            con.execute("UPDATE root_owner_claims SET status='COMPLETE',effect_receipt_id=? WHERE claim_id=? AND status='EFFECTING'", (stored_effect["receipt_id"], row["claim_id"]))
            require(con.execute("SELECT changes()").fetchone()[0] == 1, "CLAIM_FINALIZATION_RACE")
            self.store._append_event(con, "ROOT_LOCAL_CLAIM_LEARNING_COMPLETED", {
                "task_id": task_id, "claim_id": row["claim_id"], "receipt_id": receipt_id,
                "ack_digest": ack_digest, "authority_effect": "NONE",
            })
            continuation = self._record_continuation(
                con, phase="RECOVERY_SETTLED" if recovery_observation is not None else "EFFECT_SETTLED",
                claim_id=row["claim_id"], task_id=task_id, receipt_id=receipt_id,
                recovery_observation=recovery_observation,
            )
            review = _abc_outcome_review(plan)
            abc_payload = {"task_id":task_id,"claim_id":row["claim_id"],"receipt_id":receipt_id,
                           "ack_digest":ack_digest,"source_plan_sha256":row["source_plan_sha256"],
                           "phase":"RECOVERY_SETTLED" if recovery_observation is not None else "EFFECT_SETTLED",
                           "review":review,"review_sha256":digest(canonical(review)),
                           "authority_effect":"NONE","native_root_accepted":False}
            abc_event_digest = self.store._append_event(con,"ROOT_LOCAL_ABC_OUTCOME_REVIEWED",abc_payload)
            con.commit()
        return {
            "continuation": continuation,
            "abc_outcome":{"event_digest":abc_event_digest,**abc_payload},
            "schema": CLAIM_SCHEMA, "status": "OWNER_LOCAL_CLAIM_EFFECT_COMPLETE", "task_id": task_id,
            "claim_id": claim["claim_id"], "receipt_id": receipt_id,
            "effect_receipt_id": stored_effect["receipt_id"], "ack_digest": ack_digest,
            "effect_created_new": receipt["created_new"], "root_native_accepted": False,
            "pb_ready_work_consulted": False, "authority_effect": "NONE",
        }

    def execute_claim(self, claim: Mapping[str, Any], workspace: Path, *, inject_failure: str | None = None, publication_wait_seconds=None) -> dict[str, Any]:
        import math,time
        require(inject_failure in (None, "AFTER_FENCE_BEFORE_EFFECT", "AFTER_EFFECT_BEFORE_RECEIPT"), "UNKNOWN_INJECTION")
        workspace = Path(workspace).resolve()
        require(workspace.is_dir() and not workspace.is_symlink(), "EFFECT_WORKSPACE_MISSING")
        with connection(self.db) as con:
            row, task, plan = self._validate_held(con, claim, states=("RESERVED",))
            events=con.execute("SELECT payload_json FROM events WHERE event_type='ROOT_LOCAL_EXCLUSIVE_TASK_CLAIMED' AND json_extract(payload_json,'$.claim_id')=?",(row["claim_id"],)).fetchall()
            require(len(events)==1,"EXECUTION_RESERVATION_EVENT_CARDINALITY")
            reserved=json.loads(events[0][0]);kind=reserved.get("frontier_scope_admission")
            scoped=kind is not None
            if scoped:
                bind=self._atomic_claim_binding(con,row)
                require(os.name=="nt" and kind==self._SCOPED_RESERVATION_KIND and reserved.get("frontier_scope_task_id")==row["task_id"] and bind["claim_frontier_binding_sha256"]==claim.get("frontier_binding_sha256") and bind["claim_frontier_binding_sha256"] is not None,"SCOPED_PUBLICATION_RESERVATION_BINDING")
        require(publication_wait_seconds is None or (scoped and type(publication_wait_seconds) in (int,float) and math.isfinite(publication_wait_seconds) and publication_wait_seconds>=0),"SCOPED_PUBLICATION_WAIT_POLICY")
        # The same original source custody is held while waiting or applying.
        # Waiting never changes a RESERVED claim to EFFECTING.
        with hold_reviewed_sources(plan["source_refs"]):
            fenced=False
            busy=0
            def cross_existing_fence():
                nonlocal fenced
                require(not fenced,"EFFECT_FENCE_ALREADY_ENTERED")
                with connection(self.db) as con:
                    con.execute("BEGIN IMMEDIATE")
                    row, task, locked_plan = self._validate_held(con, claim, states=("RESERVED",))
                    require(locked_plan["source_refs"] == plan["source_refs"], "SOURCE_PLAN_CHANGED_DURING_CUSTODY")
                    con.execute("UPDATE root_owner_claims SET status='EFFECTING' WHERE claim_id=? AND status='RESERVED'", (row["claim_id"],))
                    require(con.execute("SELECT changes()").fetchone()[0] == 1, "CLAIM_EFFECT_FENCE_RACE")
                    self.store._append_event(con, "ROOT_LOCAL_EFFECT_SIDE_FENCE_ENTERED", {
                        "claim_id": row["claim_id"], "task_id": row["task_id"], "scope": row["effect_scope"], "authority_effect": "NONE",
                    })
                    self._record_continuation(con, phase="EFFECT_FENCE_ENTERED", claim_id=row["claim_id"], task_id=row["task_id"])
                    con.commit()
                fenced=True
                if inject_failure == "AFTER_FENCE_BEFORE_EFFECT":
                    raise CustodyRefused("INTERRUPTED_AFTER_FENCE_PENDING_OWNER_RECONCILIATION")
            effect=LocalWorkspaceEffect(workspace,generation=self.generation)
            if scoped:
                deadline=time.monotonic()+(publication_wait_seconds or 0)
                while True:
                    try:
                        receipt=effect.apply(plan["root_local_effect"],_before_publication=cross_existing_fence)
                        require(fenced,"SCOPED_EFFECT_RECEIPT_WITHOUT_FENCE")
                        break
                    except LocalWorkspaceEffectError as exc:
                        # Only the exact original pre-publication CREATE_NEW
                        # refusal is retryable. Never retry a crossed fence.
                        if fenced or str(exc)!="EFFECT_COLLISION_LOCKED":raise
                        busy+=1
                        with connection(self.db) as con:
                            self._validate_held(con,claim,states=("RESERVED",))
                        remaining=deadline-time.monotonic()
                        if remaining<=0:
                            return {"schema":CLAIM_SCHEMA,"status":"SCOPED_PUBLICATION_SLOT_BUSY_RESERVED",
                                    "claim_id":claim["claim_id"],"task_id":claim["task_id"],"claim_reserved":True,
                                    "effect_started":False,"target_publication_performed":False,
                                    "lock_busy_observations":busy,"authority_effect":"NONE","root_native_accepted":False}
                        time.sleep(min(.025,remaining))
            else:
                cross_existing_fence()
                receipt=effect.apply(plan["root_local_effect"])
            self._record_witnessed_publication(claim, workspace, receipt)
            if inject_failure == "AFTER_EFFECT_BEFORE_RECEIPT":
                raise CustodyRefused("INTERRUPTED_AFTER_EFFECT_PENDING_OWNER_RECONCILIATION")
            with self._hold_witnessed_target(workspace, receipt):
                result=self._finalize(claim, task, receipt)
            if scoped:result["scoped_publication"]={"original_global_lock":True,"lock_busy_observations":busy,"effect_fence_crossed_once":True,"retry_after_effect":False,"authority_effect":"NONE"}
            return result

    def reconcile_existing_effect(self, claim: Mapping[str, Any], workspace: Path) -> dict[str, Any]:
        workspace = Path(workspace).resolve()
        with connection(self.db) as con:
            row, task, plan = self._validate_held(con, claim, states=("EFFECTING",))
            recovery_observation = self._continuation_observation(con, "RECOVERY_ENTERED")
        with hold_reviewed_sources(plan["source_refs"]):
            effect = LocalWorkspaceEffect(workspace, generation=self.generation)
            path = effect._target(plan["root_local_effect"]["relative_path"])
            require(path.is_file() and not path.is_symlink(), "RECOVERY_EFFECT_NOT_PRESENT_HELD")
            receipt = self._read_witnessed_publication(claim)
            with self._hold_witnessed_target(workspace, receipt):
                # DO NOT call effect.apply a second time. Only the exact
                # claim-bound, originally created file can be finalized.
                return self._finalize(claim, task, receipt, recovery_observation=recovery_observation)

    def cold_read(self, task_id: str, workspace: Path) -> dict[str, Any]:
        result = super().cold_read(task_id, workspace)
        with connection(self.db) as con:
            con.execute("BEGIN")
            _event_chain(con)
            rows = con.execute("SELECT sequence,payload_json FROM events WHERE event_type='ROOT_LOCAL_CONTINUATION_POLICY_OBSERVED' AND json_extract(payload_json,'$.task_id')=? ORDER BY sequence", (task_id,)).fetchall()
            values = [json.loads(x[1]) for x in rows]
            coverage = "HISTORICAL_NO_POLICY_OBSERVATION"
            if values:
                phases = [x["observation"]["phase"] for x in values]
                terminal = phases[-1]
                require(terminal in ("EFFECT_SETTLED", "RECOVERY_SETTLED"), "CONTINUATION_TERMINAL_PHASE_MISSING")
                full = ["CLAIM_RESERVED", "EFFECT_FENCE_ENTERED", terminal]
                require(1 <= len(phases) <= 3 and phases == full[-len(phases):],
                        "CONTINUATION_EVENT_CARDINALITY_OR_ORDER")
                require(values[-1]["receipt_id"] == result["receipt_id"], "CONTINUATION_SETTLEMENT_RECEIPT_DRIFT")
                # Bind each observation to the existing adjacent custody event,
                # not a caller-supplied claim or an imagined historical policy load.
                native_types = {"CLAIM_RESERVED": "ROOT_LOCAL_EXCLUSIVE_TASK_CLAIMED",
                                "EFFECT_FENCE_ENTERED": "ROOT_LOCAL_EFFECT_SIDE_FENCE_ENTERED",
                                "EFFECT_SETTLED": "ROOT_LOCAL_CLAIM_LEARNING_COMPLETED",
                                "RECOVERY_SETTLED": "ROOT_LOCAL_CLAIM_LEARNING_COMPLETED"}
                for row, value in zip(rows, values):
                    observation = value["observation"]
                    native = con.execute("SELECT event_type,payload_json,previous_digest FROM events WHERE sequence=?", (row[0]-1,)).fetchone()
                    require(native is not None and native[0] == native_types[observation["phase"]],
                            "CONTINUATION_NATIVE_EVENT_ADJACENCY")
                    prior = json.loads(native[1])
                    require(prior.get("task_id") == task_id == value["task_id"]
                            and prior.get("claim_id") == value["claim_id"]
                            and prior.get("authority_effect") == "NONE"
                            and value["authority_effect"] == "NONE"
                            and observation["permission_effect"] == "NONE"
                            and observation["native_root_accepted"] is False,
                            "CONTINUATION_NATIVE_EVENT_BINDING")
                    if observation["phase"]=="CLAIM_RESERVED" and "frontier_binding_sha256" in prior:
                        bound = prior["frontier_binding_sha256"]
                        frontier_chain = prior.get("frontier_event_chain")
                        actual_count = con.execute("SELECT COUNT(*) FROM events WHERE sequence<?",(row[0]-1,)).fetchone()[0]
                        actual_plan = con.execute("SELECT source_plan_sha256 FROM root_owner_claims WHERE claim_id=?",(value["claim_id"],)).fetchone()
                        require(isinstance(bound,str) and re.fullmatch("[A-F0-9]{64}",bound) is not None
                                and frontier_chain=={"checked":True,"count":actual_count,"tip_sha256":native[2]}
                                and actual_plan is not None and actual_plan[0]==prior.get("frontier_task_plan_sha256"),
                                "FRONTIER_COLD_CLAIM_BINDING_CHANGED")
                        result["claim_frontier_binding_sha256"]=bound
                    if observation["phase"] in ("EFFECT_SETTLED", "RECOVERY_SETTLED"):
                        require(prior.get("receipt_id") == value["receipt_id"] == result["receipt_id"],
                                "CONTINUATION_NATIVE_RECEIPT_BINDING")
                coverage = ("OBSERVED_EXISTING_EVENT_CHAIN" if len(phases) == 3
                            else "PARTIAL_HISTORICAL_PREFIX_NOT_OBSERVED")
            atom_row=con.execute("SELECT claim_id,task_id,worker_label,session_label,generation,source_plan_sha256,effect_scope,status FROM root_owner_claims WHERE task_id=?",(task_id,)).fetchone()
            if atom_row is not None:
                contacts=self._claim_contact_history(con,atom_row)
                if contacts:
                    require(atom_row["status"]=="COMPLETE" and values and all(v["event_sequence"]<rows[-1][0] for v in contacts),"ATOMIC_CONTACT_AFTER_TERMINAL_SETTLEMENT")
                    result["atomic_claim_contact"]=contacts[-1]
                    result["atomic_claim_contact_count"]=len(contacts)
            result["continuation_history"] = values
            result["continuation_history_status"] = coverage
            abc_rows=con.execute("SELECT sequence,payload_json,event_digest FROM events WHERE event_type='ROOT_LOCAL_ABC_OUTCOME_REVIEWED' AND json_extract(payload_json,'$.task_id')=? ORDER BY sequence",(task_id,)).fetchall()
            task_plan=con.execute("SELECT intent_json FROM work WHERE task_id=?",(task_id,)).fetchone()
            require(task_plan is not None,"ABC_COLD_PLAN_MISSING")
            plan=json.loads(task_plan[0])
            has_case=any(x["source_id"]==ABC_CASE_SOURCE_ID for x in plan["source_refs"])
            require(len(abc_rows)<=1,"ABC_DUPLICATE_OUTCOME_EVENT")
            if abc_rows:
                seq,payload_text,ed=abc_rows[0];payload=json.loads(payload_text);review=payload["review"]
                require(bool(rows) and seq==rows[-1][0]+1 and payload["task_id"]==task_id
                        and payload["receipt_id"]==result["receipt_id"] and payload["ack_digest"]==result["ack_digest"]
                        and payload["source_plan_sha256"]==digest(task_plan[0])
                        and payload["claim_id"]==values[-1]["claim_id"] and payload["phase"]==values[-1]["observation"]["phase"]
                        and payload["review_sha256"]==digest(canonical(review))
                        and payload["authority_effect"]=="NONE" and payload["native_root_accepted"] is False
                        and review["authority_effect"]=="NONE" and review["root_native_accepted"] is False
                        and review["repair_executed"] is False and review["external_provider_calls"]==0,
                        "ABC_COLD_OUTCOME_BINDING")
                if review["status"]=="ABC_KNOWN_LESSON_REVIEWED":
                    require(has_case and review["lesson_consumed"] is True and review["skill_id"]==ABC_SKILL_ID
                            and review["source_case_sha256"]==ABC_CASE_SHA256
                            and review["source_case_receipt_id"]==ABC_CASE_RECEIPT_ID
                            and review["lesson_sha256"]==ABC_SKILL_PINS[2][2]
                            and review["outcome_sha256"]==digest(canonical(review["outcome"])),
                            "ABC_COLD_KNOWN_CASE_BINDING")
                elif review["status"]=="ABC_REVIEW_REQUIRED_UNMATCHED_OUTCOME":
                    require(not has_case and review["lesson_consumed"] is False,"ABC_COLD_UNKNOWN_CASE_BINDING")
                else:
                    require(review["status"]=="ABC_LESSON_TECHNICAL_HOLD" and has_case
                            and review["lesson_consumed"] is False,"ABC_COLD_TECHNICAL_HOLD_BINDING")
                result["abc_outcome"]={"event_digest":ed,**payload}
            else:
                require(not has_case,"ABC_EXPECTED_OUTCOME_EVENT_MISSING")
                result["abc_outcome"]={"status":"HISTORICAL_OR_OTHER_GENERATION_NO_ABC_OUTCOME_EVENT",
                                       "root_native_accepted":False,"authority_effect":"NONE"}
            from root_local_next_work_projection_r011 import _abc_followup_view
            followup=_abc_followup_view(con,inspect_sources=False,task_id=task_id)
            for item in followup["rows"]:
                if "revalidation" in item:result["abc_followup"]=item["revalidation"]
            con.rollback()
        return result


    def reconcile_next_abc_followup(self, workspace: Path):
        from root_local_next_work_projection_r011 import project_next_work,_abc_followup_view
        enforce_root_mission()
        observed=project_next_work(self.db.parent)
        if observed["decision"]!="NO_ELIGIBLE_WORK_IN_SCOPED_CANDIDATE" or not observed["abc_followup"]["candidates"]:
            return None
        candidate=observed["abc_followup"]["candidates"][0]
        tid=candidate["task_id"];origin=candidate["origin_event_digest"]
        proof=self.cold_read(tid,workspace)
        require(proof["abc_outcome"]["event_digest"]==origin and proof["receipt_id"]==candidate["receipt_id"]
                and proof["abc_outcome"]["review"]["status"]=="ABC_LESSON_TECHNICAL_HOLD",
                "ABC_REVALIDATION_COLD_PREIMAGE")
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            require(_event_chain(con)==observed["event_chain"],"ABC_REVALIDATION_FRONTIER_MOVED")
            require(con.execute("SELECT COUNT(*) FROM work WHERE status!='COMPLETE'").fetchone()[0]==0
                    and con.execute("SELECT COUNT(*) FROM root_owner_claims WHERE status!='COMPLETE'").fetchone()[0]==0,
                    "ABC_REVALIDATION_INCUMBENT_WORK_PRECEDENCE")
            fresh=_abc_followup_view(con)
            require(candidate in fresh["candidates"],"ABC_REVALIDATION_DEPENDENCY_MOVED")
            row=con.execute("SELECT intent_json FROM work WHERE task_id=?",(tid,)).fetchone()
            plan=json.loads(row[0])
            pub=con.execute("""SELECT p.receipt_digest,p.target_identity_json,r.receipt_json,r.receipt_digest,
                  r.status,r.authority_effect,r.native_acceptance,c.source_plan_sha256,c.effect_receipt_id,p.receipt_id
                  FROM root_owner_publications p JOIN root_owner_claims c ON c.claim_id=p.claim_id
                  JOIN owner_local_receipts r ON r.receipt_id=p.receipt_id
                  WHERE p.task_id=? AND p.authority_effect='NONE' AND p.owner_local_only=1 AND c.status='COMPLETE'""",(tid,)).fetchone()
            require(pub is not None and pub[0]==pub[3] and pub[4]=="APPLIED" and pub[5]=="NONE" and pub[6]==0
                    and pub[7]==digest(row[0])==proof["abc_outcome"]["source_plan_sha256"] and pub[8]==pub[9],
                    "ABC_REVALIDATION_PUBLICATION_BINDING")
            receipt=json.loads(pub[2]);body={k:v for k,v in receipt.items() if k!="receipt_sha256"}
            require(receipt["receipt_sha256"]==pub[0]==digest(canonical(body))
                    and canonical(receipt["target_identity"])==pub[1] and receipt["content_sha256"]==proof["effect_content_sha256"]
                    and receipt["relative_path"]==plan["root_local_effect"]["relative_path"]
                    and receipt["generation"]==self.generation and receipt["native_acceptance"] is False,
                    "ABC_REVALIDATION_RECEIPT_BINDING")
            with hold_reviewed_sources(plan["source_refs"]),self._hold_witnessed_target(workspace,receipt):
                review=_abc_outcome_review(plan)
                # Persist one attempt even on a new technical hold; never
                # repeat the same historical outcome in an automatic loop.
                require(review["status"] in ("ABC_KNOWN_LESSON_REVIEWED","ABC_LESSON_TECHNICAL_HOLD"),"ABC_REVALIDATION_REVIEW_SCOPE")
                payload={"task_id":tid,"receipt_id":proof["receipt_id"],"origin_event_digest":origin,
                         "original_review_sha256":proof["abc_outcome"]["review_sha256"],
                         "source_plan_sha256":digest(row[0]),"dependency_vector_sha256":candidate["dependency_vector_sha256"],
                         "review":review,"review_sha256":digest(canonical(review)),"effect_replayed":False,
                         "authority_effect":"NONE","native_root_accepted":False}
                ed=self.store._append_event(con,"ROOT_LOCAL_ABC_OUTCOME_REVALIDATED",payload)
                con.commit()
        return {"schema":"BG_ROOT_LOCAL_ABC_FOLLOWUP_RESULT_V1",
                "status":"ABC_FOLLOWUP_REVALIDATED" if review["status"]=="ABC_KNOWN_LESSON_REVIEWED" else "ABC_FOLLOWUP_ATTEMPT_HELD",
                "abc_followup":{"event_digest":ed,**payload},"task_id":tid,"receipt_id":proof["receipt_id"],
                "effect_replayed":False,"new_task_created":False,"native_acceptance":False,"authority_effect":"NONE"}


    def rollback_claim(self, claim: Mapping[str, Any], workspace: Path) -> dict[str, Any]:
        """Compensate one completed claim through persisted custody only."""
        enforce_root_mission()
        require(isinstance(claim, Mapping), "CLAIM_NOT_OBJECT")
        workspace = Path(workspace).resolve()
        require(workspace.is_dir() and not workspace.is_symlink(), "EFFECT_WORKSPACE_MISSING")
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            claim_id = claim.get("claim_id")
            token = claim.get("token")
            require(isinstance(token, str) and len(token) >= 30, "EXACT_CLAIM_TOKEN_REQUIRED")
            row = con.execute("SELECT * FROM root_owner_claims WHERE claim_id=?", (claim_id,)).fetchone()
            require(row is not None, "CLAIM_NOT_FOUND")
            require(row["status"] == "COMPLETE", "ROLLBACK_CLAIM_NOT_COMPLETE")
            require(
                row["worker_label"] == claim.get("worker_label")
                and row["session_label"] == claim.get("session_label")
                and row["mission_id"] == claim.get("mission_id") == MISSION_ID
                and row["token_sha256"] == hexhash(token.encode("ascii")),
                "CLAIM_WORKER_SESSION_TOKEN_MISMATCH",
            )
            require(row["generation"] == self.generation, "CLAIM_GENERATION_CHANGED")
            require(row["task_id"] == claim.get("task_id"), "CLAIM_TASK_ID_MISMATCH")
            existing = con.execute(
                "SELECT status FROM root_owner_compensations WHERE claim_id=?", (claim_id,)
            ).fetchone()
            if existing is not None:
                if existing[0] == "COMPLETE":
                    raise CustodyRefused("ROLLBACK_REPLAY_REFUSED")
                raise CustodyRefused("ROLLBACK_IN_PROGRESS_REFUSED")
            task = con.execute(
                "SELECT task_id,domain,privacy_class,intent_json,generation,status,receipt_id "
                "FROM work WHERE task_id=?", (row["task_id"],)
            ).fetchone()
            require(task is not None and task[5] == "COMPLETE", "ROLLBACK_TASK_NOT_COMPLETE")
            result_row = con.execute(
                "SELECT result_json,receipt_digest FROM receipts WHERE receipt_id=? AND task_id=?",
                (task[6], task[0]),
            ).fetchone()
            require(result_row is not None, "ROLLBACK_EFFECT_RESULT_MISSING")
            result = json.loads(result_row[0])
            require(digest(result_row[0]) == result_row[1], "ROLLBACK_EFFECT_RESULT_TAMPERED")
            effect_receipt_id = row["effect_receipt_id"]
            require(effect_receipt_id == result.get("effect_receipt_id"), "ROLLBACK_RECEIPT_BINDING_INVALID")
            stored = con.execute(
                "SELECT receipt_json,receipt_digest,status,authority_effect,native_acceptance "
                "FROM owner_local_receipts WHERE receipt_id=?", (effect_receipt_id,)
            ).fetchone()
            require(stored is not None and stored[2] == "APPLIED", "ROLLBACK_EFFECT_RECEIPT_NOT_APPLIED")
            require(stored[3] == "NONE" and stored[4] == 0, "ROLLBACK_AUTHORITY_ASSERTED")
            receipt = json.loads(stored[0])
            require(receipt.get("schema") == RECEIPT_SCHEMA, "ROLLBACK_RECEIPT_SCHEMA_INVALID")
            receipt_body = {key: receipt[key] for key in receipt if key != "receipt_sha256"}
            require(
                receipt.get("receipt_sha256") == stored[1] == digest(canonical(receipt_body)),
                "ROLLBACK_RECEIPT_PROVENANCE_INVALID",
            )
            require(
                result.get("effect_receipt_digest") == receipt.get("receipt_sha256")
                and result.get("relative_path") == receipt.get("relative_path")
                and result.get("content_sha256") == receipt.get("content_sha256"),
                "ROLLBACK_EFFECT_RECEIPT_BINDING_INVALID",
            )
            require(
                receipt.get("generation") == self.generation
                and receipt.get("created_new") is True
                and receipt.get("idempotent") is False,
                "ROLLBACK_RECEIPT_NOT_COMPENSABLE",
            )
            effect = LocalWorkspaceEffect(workspace, generation=self.generation)
            target = effect._target(receipt.get("relative_path"))
            require(_file_identity(target) == receipt.get("target_identity"),
                    "ROLLBACK_TARGET_IDENTITY_MISMATCH")
            compensation_id = "TARGET_ROOT_LOCAL_COMPENSATION:" + secrets.token_hex(16).upper()
            con.execute(
                "INSERT INTO root_owner_compensations(" 
                "compensation_id,claim_id,task_id,effect_receipt_id,target_identity_json,actor,status) "
                "VALUES(?,?,?,?,?,?,?)",
                (compensation_id, claim_id, task[0], effect_receipt_id,
                 canonical(receipt["target_identity"]), ROLLBACK_ACTOR, "AUTHORIZED"),
            )
            self.store._append_event(con, "ROOT_LOCAL_ROLLBACK_AUTHORIZED", {
                "compensation_id": compensation_id, "claim_id": claim_id,
                "task_id": task[0], "effect_receipt_id": effect_receipt_id,
                "actor": ROLLBACK_ACTOR, "authority_effect": "NONE",
            })
            con.commit()
        LocalWorkspaceEffect(workspace, generation=self.generation)._rollback_verified(receipt)
        with connection(self.db) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT status FROM root_owner_compensations WHERE compensation_id=?",
                (compensation_id,),
            ).fetchone()
            require(row is not None and row[0] == "AUTHORIZED", "ROLLBACK_COMPENSATION_STATE_INVALID")
            con.execute(
                "UPDATE owner_local_receipts SET status='ROLLED_BACK' "
                "WHERE receipt_id=? AND status='APPLIED'", (effect_receipt_id,)
            )
            require(con.execute("SELECT changes()").fetchone()[0] == 1, "ROLLBACK_RECEIPT_STATE_RACE")
            con.execute(
                "UPDATE root_owner_compensations SET status='COMPLETE' "
                "WHERE compensation_id=? AND status='AUTHORIZED'", (compensation_id,)
            )
            require(con.execute("SELECT changes()").fetchone()[0] == 1, "ROLLBACK_COMPENSATION_FINALIZE_RACE")
            self.store._append_event(con, "ROOT_LOCAL_ROLLBACK_COMPLETED", {
                "compensation_id": compensation_id, "claim_id": claim_id,
                "task_id": task[0], "effect_receipt_id": effect_receipt_id,
                "actor": ROLLBACK_ACTOR, "authority_effect": "NONE",
            })
            con.commit()
        return {
            "schema": CLAIM_SCHEMA,
            "status": "OWNER_LOCAL_ROLLBACK_COMPLETE",
            "compensation_id": compensation_id,
            "claim_id": claim_id,
            "task_id": task[0],
            "effect_receipt_id": effect_receipt_id,
            "actor": ROLLBACK_ACTOR,
            "authority_effect": "NONE",
            "native_acceptance": False,
        }

    def inspect_compensation_recovery(
        self, claim: Mapping[str, Any], workspace: Path
    ) -> dict[str, Any]:
        """Read-only classification for an interrupted AUTHORIZED compensation."""
        mission = enforce_root_mission()
        self.store.verify_chain()
        require(isinstance(claim, Mapping), "CLAIM_NOT_OBJECT")
        workspace = Path(workspace).resolve()
        require(workspace.is_dir() and not workspace.is_symlink(), "EFFECT_WORKSPACE_MISSING")
        with connection(self.db) as con:
            claim_id = claim.get("claim_id")
            token = claim.get("token")
            require(isinstance(token, str) and len(token) >= 30, "EXACT_CLAIM_TOKEN_REQUIRED")
            row = con.execute("SELECT * FROM root_owner_claims WHERE claim_id=?", (claim_id,)).fetchone()
            require(row is not None, "CLAIM_NOT_FOUND")
            require(row["status"] == "COMPLETE", "RECOVERY_CLAIM_NOT_COMPLETE")
            require(
                row["worker_label"] == claim.get("worker_label")
                and row["session_label"] == claim.get("session_label")
                and row["mission_id"] == claim.get("mission_id") == MISSION_ID
                and row["token_sha256"] == hexhash(token.encode("ascii")),
                "CLAIM_WORKER_SESSION_TOKEN_MISMATCH",
            )
            require(row["generation"] == self.generation, "CLAIM_GENERATION_CHANGED")
            require(row["task_id"] == claim.get("task_id"), "CLAIM_TASK_ID_MISMATCH")
            compensation = con.execute(
                "SELECT compensation_id,effect_receipt_id,actor,status "
                "FROM root_owner_compensations WHERE claim_id=?", (claim_id,)
            ).fetchone()
            require(compensation is not None, "RECOVERY_COMPENSATION_NOT_FOUND")
            require(compensation[3] == "AUTHORIZED", "RECOVERY_COMPENSATION_NOT_PENDING")
            task = con.execute(
                "SELECT task_id,intent_json,generation,status,receipt_id FROM work WHERE task_id=?",
                (row["task_id"],),
            ).fetchone()
            require(task is not None and task[3] == "COMPLETE", "RECOVERY_TASK_NOT_COMPLETE")
            result_row = con.execute(
                "SELECT result_json,receipt_digest FROM receipts WHERE receipt_id=? AND task_id=?",
                (task[4], task[0]),
            ).fetchone()
            require(result_row is not None and digest(result_row[0]) == result_row[1],
                    "RECOVERY_EFFECT_RESULT_INVALID")
            result = json.loads(result_row[0])
            require(result.get("effect_receipt_id") == compensation[1],
                    "RECOVERY_RECEIPT_BINDING_INVALID")
            stored = con.execute(
                "SELECT receipt_json,receipt_digest,status,authority_effect,native_acceptance "
                "FROM owner_local_receipts WHERE receipt_id=?", (compensation[1],)
            ).fetchone()
            require(stored is not None and stored[2] == "APPLIED", "RECOVERY_RECEIPT_NOT_APPLIED")
            require(stored[3] == "NONE" and stored[4] == 0, "RECOVERY_AUTHORITY_ASSERTED")
            receipt = json.loads(stored[0])
            receipt_body = {key: receipt[key] for key in receipt if key != "receipt_sha256"}
            require(
                receipt.get("schema") == RECEIPT_SCHEMA
                and receipt.get("receipt_sha256") == stored[1] == digest(canonical(receipt_body)),
                "RECOVERY_RECEIPT_PROVENANCE_INVALID",
            )
            plan = json.loads(task[1])
            require(
                plan.get("root_mission_id") == MISSION_ID
                and plan.get("execution_mode") == "VERIFIED_SOURCE_BOUND_CANDIDATE",
                "RECOVERY_MISSION_BINDING_INVALID",
            )
            self._validate_plan_sources(plan)
            require(task[2] == self.generation and receipt.get("generation") == self.generation,
                    "RECOVERY_GENERATION_INVALID")
            expected_path = receipt.get("relative_path")
            expected_content = receipt.get("content_sha256")
            expected_identity = receipt.get("target_identity")
            effect = LocalWorkspaceEffect(workspace, generation=self.generation)
            target = effect._target(expected_path)
            event_chain = self.store.verify_chain()
        if not target.exists():
            classification = "AUTHORIZED_TARGET_ABSENT_AMBIGUOUS"
            observed_identity = None
            observed_content = None
        else:
            observed_identity = _file_identity(target)
            observed_content = hexhash(target.read_bytes()) if target.is_file() else None
            if observed_identity != expected_identity:
                classification = "AUTHORIZED_TARGET_IDENTITY_CHANGED_REFUSE"
            elif observed_content != expected_content:
                classification = "AUTHORIZED_TARGET_CONTENT_CHANGED_REFUSE"
            else:
                classification = "AUTHORIZED_TARGET_PRESENT_UNCHANGED_REQUIRES_RECONCILIATION"
        return {
            "schema": "BG_ROOT_LOCAL_COMPENSATION_RECOVERY_OBSERVATION_V1",
            "status": classification,
            "claim_id": claim_id,
            "task_id": row["task_id"],
            "compensation_id": compensation[0],
            "effect_receipt_id": compensation[1],
            "actor": compensation[2],
            "expected_target_identity": expected_identity,
            "observed_target_identity": observed_identity,
            "expected_content_sha256": expected_content,
            "observed_content_sha256": observed_content,
            "event_chain": event_chain,
            "mission": mission,
            "authority_effect": "NONE",
            "native_acceptance": False,
            "read_only": True,
            "recovery_effect_authorized": False,
        }

    def run_next(self, *args, **kwargs):
        raise CustodyRefused("UNFENCED_EXECUTOR_DISABLED_CLAIM_REQUIRED")
