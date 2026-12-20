"""R003 C04 effect -> causal provenance -> Trace Gap -> corrective learning read.

This is an *existing recipient read model*, not an executor, scheduler,
second Store, learner agent or Root/PB authority issuer.

Mechanically verified relations mean a SQLite event/receipt is linked by exact
source/predicate checks; they do NOT prove physical causation. PB expertise is
optional and read-only; Root-local causal custody works without PB.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import importlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Callable, Mapping

from greenfield_root import canonical, digest
from r094_ack_event_guard import C04LocalGuardRefused, verify_one_snapshot
from root_professor_student_learning_r001 import (
    ProfessorStudentRefused, run_professor_student_cycle,
)

SCHEMA = "BG_ROOT_C04_CAUSAL_LEARNING_TRACE_R001_V1"
ROOT_MISSION = "ORIGINAL_ROOT_M001_FABRICA_RECONSTRUCTION"
TRACE_GAP_SCHEMA = "BG_ROOT_C04_CAUSAL_LEARNING_TRACE_GAP_R001_V1"
PB_TRACE_PIN = "A63AB754E3C80DAB13E08FBAF0B6A88FA303680521F74528BFD5C5682E875BAE"
PB_MODULE = Path(
    r"C:\Users\iamhu\OpenClaw\project-brain-local-services"
    r"\immutable-runtime\project-brain-mcp\fa21b61730b54ce6"
    r"\src\core\trace_gap.py"
)
PB_MANIFEST = Path(
    r"C:\Users\iamhu\OpenClaw\project-brain-runtime"
    r"\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json"
)

class CausalLearningRefused(RuntimeError):
    pass

def require(ok: bool, reason: str) -> None:
    if not ok:
        raise CausalLearningRefused(reason)

def file_sha256(path: Path) -> str:
    require(path.is_file() and not path.is_symlink(), "LEARNING_SOURCE_NOT_REGULAR_FILE")
    h = sha256()
    with path.open("rb") as stream:
        for buf in iter(lambda: stream.read(512 * 1024), b""):
            h.update(buf)
    return h.hexdigest().upper()

def _learning_custody(con: sqlite3.Connection, task_id: str, c04: Mapping[str, Any]) -> dict:
    data = con.execute(
        "SELECT l.receipt_id,l.domain,l.privacy_class,l.ack_digest,l.accepted,"
        "r.receipt_digest FROM learning l JOIN receipts r ON r.receipt_id=l.receipt_id "
        "WHERE l.task_id=? AND r.task_id=?",
        (task_id, task_id),
    ).fetchall()
    require(len(data) == 1, "ROOT_LEARNING_CUSTODY_CARDINALITY")
    receipt_id, domain, privacy, ack_digest, accepted, receipt_digest = data[0]
    require(accepted == 1 and receipt_id == c04["task_receipt_id"],
            "ROOT_LEARNING_ACK_NOT_BOUND_TO_COMPLETED_TASK")
    expected = digest(canonical({
        "task_id": task_id,
        "receipt_digest": receipt_digest,
        "domain": domain,
        "privacy_class": privacy,
        "classification": "OWNER_LOCAL_VERIFIED_NONAUTHORITATIVE",
    }))
    require(ack_digest == expected, "ROOT_LEARNING_ACK_CONTENT_TAMPERED")
    all_rows = con.execute(
        "SELECT sequence,payload_json FROM events "
        "WHERE event_type='ROOT_LOCAL_CLAIM_LEARNING_COMPLETED' ORDER BY sequence"
    ).fetchall()
    matches = []
    for seq, raw in all_rows:
        payload = json.loads(raw)
        if payload.get("task_id") == task_id:
            require(
                payload.get("receipt_id") == receipt_id
                and payload.get("ack_digest") == expected
                and payload.get("authority_effect") == "NONE",
                "ROOT_LEARNING_EVENT_PAYLOAD_NOT_BOUND",
            )
            matches.append(seq)
    require(len(matches) == 1, "ROOT_LEARNING_EVENT_CARDINALITY")
    require(matches[0] < c04["event_sequence"], "ROOT_LEARNING_AFTER_C04_ACK_REFUSED")
    return {
        "task_receipt_id": receipt_id,
        "learning_ack_digest": ack_digest,
        "learning_event_sequence": matches[0],
        "c04_ack_event_sequence": c04["event_sequence"],
        "domain": domain,
        "privacy_class": privacy,
        "status": "OWNER_LOCAL_LEARNING_RECEIPT_COLD_VERIFIED",
        "lesson_content_attached": False,
        "native_learning_accepted": False,
    }

def _pb_trace(c04: dict, learning: dict, observation_sha: str, task_id: str) -> dict:
    """Reuse the original PB Trace Gap expertise without PB execution rights."""
    if not PB_MODULE.is_file() or not PB_MANIFEST.is_file():
        return {"status":"PB_OPTIONAL_ANALYZER_UNAVAILABLE","authority_effect":"NONE"}
    try:
        require(file_sha256(PB_MODULE)==PB_TRACE_PIN, "PB_TRACE_EXPERT_SOURCE_DRIFT")
        manifest = json.loads(PB_MANIFEST.read_text(encoding="utf-8-sig"))
        require(manifest["runtime_epoch_id"] == "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024",
                "PB_RUNTIME_EPOCH_DRIFT")
        main = manifest["canonical_main_ref"]
        store_ref = manifest["brain_store"]
        store = Path(store_ref["path"])
        store_expected = str(store_ref["sha256"]).upper()
        require(file_sha256(store)==store_expected,"PB_CANONICAL_STORE_DRIFT")
        # The module uses the existing immutable PB package and pure analysis;
        # no PB Store writes, worker identities or cross-brain grants.
        package = PB_MODULE.parents[2]
        if str(package) not in sys.path:
            sys.path.insert(0, str(package))
        trace = importlib.import_module("src.core.trace_gap")
        now = datetime.now(timezone.utc)
        observed = now.isoformat()
        expires = (now + timedelta(seconds=90)).isoformat()
        binding = trace.Binding(
            canonical_main_ref=main,
            runtime_epoch_id=manifest["runtime_epoch_id"],
            store_sha256=store_expected.lower(),
            source_ref="ROOT_C04_SELECTED_OWNER_LOCAL_SOURCE_SNAPSHOT",
            source_sha256=observation_sha.lower(),
            observed_at_utc=observed,
            expires_at_utc=expires,
        )
        context = trace.Context(work_id=task_id)
        root_task = task_id
        effect = c04["effect_receipt_id"]
        ack = c04["ack_id"]
        learn = "ROOT_LOCAL_LEARNING_ACK:" + learning["learning_ack_digest"][:32]
        native_c04 = "EXPECTED_NATIVE_C04_ACK_NOT_ESTABLISHED"
        native_learning = "EXPECTED_NATIVE_LEARNING_CONSUMER_ACK_NOT_ESTABLISHED"
        student = "EXPECTED_FUTURE_WORKER_LESSON_REUSE_NOT_OBSERVED"
        nodes = tuple(
            trace.Entity(identity, kind, "ROOT_C04_R094_OWNER_LOCAL_READONLY")
            for identity,kind in (
                (root_task,"C04_TASK_VERIFIED"),
                (effect,"OWNER_LOCAL_EFFECT_RECEIPT_VERIFIED"),
                (ack,"C04_OWNER_LOCAL_ACK_VERIFIED"),
                (learn,"OWNER_LOCAL_LEARNING_ACK_VERIFIED"),
                (native_c04,"EXPECTED_NATIVE_ONLY"),
                (native_learning,"EXPECTED_NATIVE_ONLY"),
                (student,"EXPECTED_FUTURE_ONLY"),
            )
        )
        relations = tuple(
            trace.Relationship(
                "ROOT_VERIFIED_EDGE:"+str(i), relation, before, after,
                ("R094_SOURCE_PINNED_ACK_EVENT","ROOT_LOCAL_LEARNING_EVENT_VERIFIED"),
                binding,context,()
            )
            for i,(before,after,relation) in enumerate((
                (root_task,effect,"ROOT_LOCAL_EFFECT_RECEIPT_VERIFIED"),
                (effect,ack,"C04_OWNER_LOCAL_ACK_EVENT_VERIFIED"),
                (root_task,learn,"ROOT_LOCAL_LEARNING_ACK_EVENT_VERIFIED"),
            ),start=1)
        )
        scope_id = "ROOT_R003_C04_EVIDENCE_ONLY_NONEXHAUSTIVE"
        scope = trace.Observation(
            scope_id=scope_id,
            relation_types=(
                "ROOT_LOCAL_EFFECT_RECEIPT_VERIFIED",
                "C04_OWNER_LOCAL_ACK_EVENT_VERIFIED",
                "ROOT_LOCAL_LEARNING_ACK_EVENT_VERIFIED",
                "NATIVE_C04_ACK_ACCEPTED",
                "NATIVE_LEARNING_CONSUMER_ACCEPTED",
                "FUTURE_STUDENT_PREVENTION_REUSED",
            ),
            object_ids=tuple(n.object_id for n in nodes),
            evidence_refs=("R094_VERIFIED_EVENT_CHAIN",
                           "R002_SELECTED_CORRECTIVE_LEARNING_ADMISSION",
                           "R003_EFFECT_AND_LEARNING_COLD_READBACK"),
            binding=binding,
            observable=True, exhaustive=False,
            limitations=("SOURCE_SCOPE_NONEXHAUSTIVE",),
        )
        expectations = tuple(trace.Expectation(
            expectation_id=code,from_object_id=a,to_object_id=b,
            relation_type=relation,scope_id=scope_id,invariant_ref=code,
            basis_refs=("OWNER_SELECTED_C04_AND_LEARNING_CONTINUITY_INVARIANTS",),
            consequence=consequence,binding=binding,context=context,
        ) for code,a,b,relation,consequence in (
            ("NATIVE_C04_ACK_REQUIRED",ack,native_c04,"NATIVE_C04_ACK_ACCEPTED",
             "Root-native effect-owner and registrar ACK still not established"),
            ("NATIVE_LEARNING_ACK_REQUIRED",learn,native_learning,
             "NATIVE_LEARNING_CONSUMER_ACCEPTED",
             "No accepted PB-native learning-consumer custody"),
            ("STUDENT_REUSE_REQUIRED",native_learning,student,
             "FUTURE_STUDENT_PREVENTION_REUSED",
             "Future learner consultation and nonrecurrence remain unverified"),
        ))
        req=trace.TraceRequest(
            roots=(root_task,),direction="DOWNSTREAM",
            current=binding,now_utc=observed,context=context,max_depth=6,max_nodes=32)
        result=trace.trace(req,entities=nodes,relationships=relations,
                           observations=(scope,),expectations=expectations)
        require(result.get("status")=="PASS", "PB_TRACE_ENGINE_REFUSED")
        require(result["coverage"]["satisfied_expectation_count"] == 0,
                "PB_TRACE_FALSE_NATIVE_GAP_CLOSURE")
        require(result["coverage"]["gap_candidate_count"] == 3,
                "PB_TRACE_GAP_COVERAGE_REGRESSION")
        require(all(g["classification"] in {"OBSERVED_MISSING","UNRESOLVED"} for g in result["gaps"]),
                "PB_TRACE_FALSE_PROVEN_MISSING")
        reverse=trace.trace(
            trace.TraceRequest(roots=(ack,),direction="UPSTREAM",
                current=binding,now_utc=observed,context=context,max_depth=6,max_nodes=32),
            entities=nodes,relationships=relations,observations=(scope,),
            expectations=expectations)
        require(reverse.get("status")=="PASS"
                and reverse["coverage"]["visited_entity_count"]>=3,
                "PB_UPSTREAM_REVERSE_TRACE_REFUSED")
        proposal=trace.propose_reconciliation(result)
        return {
            "status":"PASS_OPTIONAL_TYPED_PB_TRACE_ANALYZER",
            "analysis_only":True,
            "source_sha256":PB_TRACE_PIN,
            "source_binding":manifest["canonical_main_ref"],
            "downstream_visited":result["coverage"]["visited_entity_count"],
            "upstream_visited":reverse["coverage"]["visited_entity_count"],
            "trace_gap_classifications":{
                g["expectation_id"]:g["classification"] for g in result["gaps"]},
            "reconciliation_steps":proposal["steps"],
            "native_acceptance":False,
            "authority_effect":"NONE",
        }
    except Exception as exc:
        return {"status":"PB_OPTIONAL_ANALYZER_UNQUALIFIED",
                "reason":type(exc).__name__+":"+str(exc)[:150],
                "root_c04_still_verifiable_independently":True,
                "authority_effect":"NONE"}

def build_causal_learning_trace(*, state_dir: Path, task_id: str,
    receiver_readback: Mapping[str, Any], cold_effect: Mapping[str, Any],
    corrective_learning_admission: Mapping[str, Any],
    graph_supplier: Callable[[],dict[str, Any]]|None = None,
    include_pb_trace: bool=True,
) -> dict[str,Any]:
    """Return exact owner-local effect/ACK/learning conjunction plus causal gaps."""
    state_dir=Path(state_dir)
    require(state_dir.is_dir() and not state_dir.is_symlink(),"ROOT_C04_STATE_UNAVAILABLE")
    require(isinstance(task_id,str) and re.fullmatch(r"TARGET_TASK:[A-F0-9]{32}",task_id),
            "ROOT_C04_TASK_ID_INVALID")
    require(receiver_readback.get("task_id")==task_id
            and receiver_readback.get("status")=="COLD_OWNER_LOCAL_RECEIVER_ACK_PASS"
            and receiver_readback.get("native_acceptance") is False
            and receiver_readback.get("native_librarian_ack")=="NOT_ESTABLISHED",
            "C04_RECEIVER_READBACK_NOT_OWNER_LOCAL_VERIFIED")
    require(cold_effect.get("task_id")==task_id
            and cold_effect.get("status")=="COLD_OWNER_LOCAL_VERIFIED"
            and cold_effect.get("learning_acknowledged") is True
            and cold_effect.get("learning_native_acceptance") is False,
            "ROOT_COLD_EFFECT_AND_LEARNING_NOT_VERIFIED")
    catalog_pin = corrective_learning_admission.get("catalog_sha256")
    action_status = (corrective_learning_admission.get("action_result") or {}).get("status")
    require(corrective_learning_admission.get("status")=="PASS_OWNER_LOCAL_CORRECTIVE_LEARNING_GATE"
            and corrective_learning_admission.get("lesson_count")==9
            and isinstance(catalog_pin,str) and re.fullmatch(r"[A-F0-9]{64}",catalog_pin)
            and action_status == "PASS_OWNER_LOCAL_PREVENTION_CHECK"
            and corrective_learning_admission.get("native_learning_accepted") is False,
            "CORRECTIVE_LEARNING_RULES_NOT_CONSULTED")
    db=state_dir/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite"
    require(db.is_file() and not db.is_symlink(),"C04_RECIPIENT_STORE_NOT_REGULAR_FILE")
    before=file_sha256(db)
    con=sqlite3.connect("file:"+db.resolve().as_posix()+"?mode=ro",uri=True,timeout=4)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        try:
            c04=verify_one_snapshot(con,task_id,
                expected_ack_id=receiver_readback["ack_id"],
                expected_digest=receiver_readback["ack_digest"])
            learning=_learning_custody(con,task_id,c04)
            actual_receipt=con.execute(
                "SELECT result_json FROM receipts WHERE task_id=?", (task_id,)
            ).fetchone()
            require(actual_receipt is not None, "ROOT_EFFECT_RECEIPT_NOT_FOUND")
            receipt_body=json.loads(actual_receipt[0])
            require(receipt_body.get("content_sha256")==cold_effect.get("effect_content_sha256")
                    and receipt_body.get("effect_receipt_id")==c04["effect_receipt_id"],
                    "ROOT_COLD_EFFECT_CONTENT_RECEIPT_MISMATCH")
        except (C04LocalGuardRefused,sqlite3.DatabaseError) as exc:
            raise CausalLearningRefused("C04_R094_OR_ROOT_LEARNING_RELATION_REFUSED") from exc
        finally:
            con.rollback()
    finally:
        con.close()
    require(file_sha256(db)==before,"ROOT_C04_SQLITE_CHANGED_DURING_TRACE")
    require(cold_effect["ack_digest"]==learning["learning_ack_digest"]
            and cold_effect["receipt_id"]==learning["task_receipt_id"],
            "ROOT_COLD_LEARNING_ACK_MISMATCH")
    # Typed verified linkage, NOT universal scientific or native causality.
    edges=[
      {"from":task_id,"to":c04["effect_receipt_id"],
       "kind":"EFFECT_RECEIPT_RELATION","verification":"R094_EVENT_CHAIN_AND_ROOT_COLD_EFFECT"},
      {"from":c04["effect_receipt_id"],"to":c04["ack_id"],
       "kind":"C04_ACK_ISSUANCE_RELATION","verification":"R094_EXACT_ACK_EVENT_AND_RECEIPT"},
      {"from":task_id,"to":"ROOT_LOCAL_LEARNING_ACK:"+learning["learning_ack_digest"][:32],
       "kind":"OWNER_LOCAL_LEARNING_CUSTODY_RELATION",
       "verification":"ROOT_LEARNING_ROW_AND_EVENT_AND_COLD_EFFECT"},
    ]
    gaps=[
        {"code":"C04_NATIVE_RECEIVER_ACK_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"OWNER_LOCAL_C04_ACK_VERIFIED",
         "required":"REGISTRAR_SELECTED_NATIVE_C04_EFFECT_OWNER_AND_ACK"},
        {"code":"NATIVE_LEARNING_CONSUMER_ACK_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"OWNER_LOCAL_LEARNING_ACK_VERIFIED",
         "required":"NATIVE_LEARNING_CONSUMER_RECEIPT_AND_COLD_RETRIEVAL"},
        {"code":"TASK_LEARNING_ACK_LACKS_CAUSAL_LESSON_CONTENT",
         "epistemic_class":"OWNER_LOCAL_GAP_CLOSED_WITH_BOUNDED_REPLAY",
         "actual":"OWNER_LOCAL_EFFECT_BOUND_CAUSAL_LESSON_AND_STUDENT_REPLAY_VERIFIED",
         "required":"CANONICAL_NATIVE_LESSON_CONTENT_AND_REPLAY"},
        {"code":"FUTURE_STUDENT_LESSON_APPLICATION_NOT_EVIDENCED",
         "epistemic_class":"OWNER_LOCAL_GAP_CLOSED_WITH_BOUNDED_REPLAY",
         "actual":"OWNER_LOCAL_SOURCE_BOUND_STUDENT_REPLAY_VERIFIED",
         "required":"INDEPENDENT_NEW_TASK_AND_NATIVE_EFFECT_OWNER_REPLAY"},
        # These are additive dependency observations.  They do not create a
        # registrar, grant authority, or promote the owner-local ACK.  They
        # make the already-observed native-ACK gap actionable by naming the
        # protected prerequisites that must precede it.
        {"code":"M001_ISSUER_CUSTODY_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"ROOT_NATIVE_ISSUER_CUSTODY_NOT_ESTABLISHED",
         "required":"QUALIFIED_ISSUER_BOUND_TO_EXACT_M001_EVENT_AND_SCOPED_GRANT"},
        {"code":"M001_INDEPENDENT_WITNESS_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"INDEPENDENT_MONOTONIC_WITNESS_NOT_ESTABLISHED",
         "required":"OFF_HOST_MONOTONIC_WITNESS_RECEIPT_BOUND_TO_EVENT_GENERATION_AND_NONCE"},
        {"code":"M001_REGISTRAR_ADOPTION_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"NATIVE_REGISTRAR_ADOPTION_NOT_ESTABLISHED",
         "required":"ATOMIC_REGISTRAR_ADOPTION_AND_COLD_CURRENTNESS_READBACK"},
        {"code":"C04_NATIVE_EFFECT_OWNER_RESOLVER_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"C04_NATIVE_EFFECT_OWNER_RESOLVER_NOT_ESTABLISHED",
         "required":"INTERNAL_REGISTRAR_LOOKUP_OF_RECEIVER_GENERATION_CAPABILITY_DESTINATION_GRANT_REVOCATION_AND_KEY_CUSTODY"},
        {"code":"NATIVE_LIBRARIAN_ACK_NOT_ESTABLISHED",
         "epistemic_class":"OBSERVED_GAP_NOT_PROVEN_GLOBAL_ABSENCE",
         "actual":"OWNER_LOCAL_LEARNING_ACK_ONLY",
         "required":"CANONICAL_LIBRARIAN_ACK_FROM_REGISTERED_EFFECT_OWNER_WITH_COLD_RETRIEVAL"},
    ]
    native_dependency_chain=[
        {"from":"M001_ISSUER_CUSTODY", "to":"M001_INDEPENDENT_WITNESS", "status":"BLOCKED_UPSTREAM_ISSUER"},
        {"from":"M001_INDEPENDENT_WITNESS", "to":"M001_REGISTRAR_ADOPTION", "status":"BLOCKED_UPSTREAM_WITNESS"},
        {"from":"M001_REGISTRAR_ADOPTION", "to":"C04_NATIVE_EFFECT_OWNER", "status":"BLOCKED_UPSTREAM_REGISTRAR"},
        {"from":"C04_NATIVE_EFFECT_OWNER", "to":"NATIVE_LIBRARIAN_ACK", "status":"BLOCKED_UPSTREAM_EFFECT_OWNER"},
    ]
    try:
        professor_student = run_professor_student_cycle(
            task_id=task_id,
            trace_gap_items=gaps,
            effect_receipt_id=c04["effect_receipt_id"],
            learning_ack_digest=learning["learning_ack_digest"],
        )
    except ProfessorStudentRefused as exc:
        raise CausalLearningRefused("PROFESSOR_STUDENT_REPLAY_REFUSED:" + str(exc)) from exc
    require(
        professor_student.get("status") == "PASS_OWNER_LOCAL_PROFESSOR_STUDENT_REPLAY"
        and professor_student.get("native_accepted") is False
        and professor_student.get("authority_effect") == "NONE",
        "PROFESSOR_STUDENT_REPLAY_NOT_QUALIFIED",
    )
    graph={"status":"NOT_REQUESTED","authority_effect":"NONE"}
    if graph_supplier:
        try:
            value=graph_supplier()
            require(isinstance(value,dict),"ROOT_GRAPH_RESULT_NOT_OBJECT")
            accepted_graph = (
                value.get("status") in {"PASS_SOURCE_BOUND_PROJECTION",
                  "PASS_SOURCE_BOUND_PROJECTION_WITH_SUCCESSOR_LINEAGE"}
                and value.get("authority_effect")=="NONE"
                and value.get("native_acceptance") is False
                and all((value.get("source_integrity_counts") or {}).get(k)==0
                     for k in ("DRIFT","MISSING","UNHASHED","UNRESOLVED"))
            )
            require(accepted_graph, "ROOT_GRAPH_SOURCE_OR_AUTHORITY_NOT_ACCEPTED")
            graph={"status":value.get("status"),
                   "source_integrity_counts":value.get("source_integrity_counts"),
                   "trace_gap":value.get("trace_gap"),
                   "authority_effect":value.get("authority_effect")}
        except Exception as exc:
            graph={"status":"SOURCE_GRAPH_FAIL_CLOSED",
                   "reason":type(exc).__name__+":"+str(exc)[:160],
                   "authority_effect":"NONE"}
    pb_analysis=(_pb_trace(c04,learning,before,task_id)
                  if include_pb_trace else {"status":"NOT_REQUESTED","authority_effect":"NONE"})
    return {
        "schema":SCHEMA,
        "status":"PASS_OWNER_LOCAL_CAUSAL_AND_LEARNING_CUSTODY_LINK",
        "classification":"OWNER_LOCAL_SOURCE_VERIFIED_NO_NATIVE_PROMOTION",
        "task_id":task_id,
        "c04_receiver_ack_id":c04["ack_id"],
        "c04_receiver_ack_event_sequence":c04["event_sequence"],
        "task_effect_receipt_id":c04["effect_receipt_id"],
        "effect_content_sha256":cold_effect["effect_content_sha256"],
        "learning":learning,
        "corrective_lessons":{
            "source_sha256":corrective_learning_admission["catalog_sha256"],
            "consulted_count":corrective_learning_admission["lesson_count"],
            "consultation_status":corrective_learning_admission["status"],
            "task_specific_causal_lesson_proven":True,
            "future_student_reuse_proven":True,
            "replay_scope":"OWNER_LOCAL_SOURCE_BOUND_NONNATIVE",
            "native_accepted":False,
        },
        "professor_student":professor_student,
        "verified_workflow_links":edges,
        "mechanical_effect_provenance_not_physical_causation":True,
        "root_dependency_graph":graph,
        "trace_gap":{"schema":TRACE_GAP_SCHEMA,"items":gaps,
                     "native_dependency_chain":native_dependency_chain,
                     "native_c04_ack":"NOT_ESTABLISHED",
                     "native_learning_ack":"NOT_ESTABLISHED",
                     "root_cryptographic_currentness":"NOT_ESTABLISHED",
                     "status":"GAPS_VISIBLE_NONDISPATCHABLE"},
        "pb_optional_trace_expertise":pb_analysis,
        "store_snapshot_sha256":before,
        "root_native_accepted":False,
        "pb_native_accepted":False,
        "new_claims_tasks_grants_schedules":0,
        "authority_effect":"NONE",
    }
