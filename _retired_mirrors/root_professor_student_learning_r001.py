"""Bounded Professor/Student replay for Root-local corrective learning.

The Professor selects source-pinned lessons from an observed Trace Gap.  The
Student replays that lesson against a fresh admission-shaped input and must
refuse native promotion.  This is a read-only, owner-local learning contract;
it is not a Librarian, Store, issuer, scheduler, or native authority path.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Mapping

SCHEMA = "BG_ROOT_PROFESSOR_STUDENT_LEARNING_R001_V1"
ROOT = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
LESSON_SOURCE = ROOT / "ROOT_WORKER_LEARNING_GAP_AUDIT_R003_20261107" / "R003_SOURCE_BOUND_LEARNING_PROPOSAL.json"
LESSON_SOURCE_SHA = "C09A9E87F6055B5F207CCE98F86894C27D2E3ED365223F5637D4E7E14081117C"
LESSON_IDS = (
    "BG_LESSON:RECEIPT_CUSTODY_IS_NOT_TASK_LABEL_006",
    "BG_LESSON:LOCAL_ACK_NOT_NATIVE_007",
    "BG_LESSON:NATIVE_LEARNING_AUTHORITY_008",
)


class ProfessorStudentRefused(ValueError):
    pass


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise ProfessorStudentRefused(reason)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha(path: Path) -> str:
    _require(path.is_file() and not path.is_symlink(), "LESSON_SOURCE_NOT_REGULAR_FILE")
    return sha256(path.read_bytes()).hexdigest().upper()


def _verified_catalog() -> dict[str, Any]:
    _require(_sha(LESSON_SOURCE) == LESSON_SOURCE_SHA, "LESSON_SOURCE_PIN_DRIFT")
    document = json.loads(LESSON_SOURCE.read_text(encoding="utf-8-sig"))
    _require(
        isinstance(document, dict)
        and document.get("schema") == "BG_R003_SOURCE_PINNED_LEARNING_PROPOSAL_V1"
        and document.get("native_root_accepted") is False
        and document.get("native_pb_accepted") is False
        and document.get("native_librarian_ack") is False,
        "LESSON_CATALOG_NATIVE_OR_SCHEMA_INVALID",
    )
    lessons = document.get("lessons")
    _require(isinstance(lessons, list) and len(lessons) == 9, "LESSON_CATALOG_CARDINALITY_INVALID")
    by_id: dict[str, dict[str, Any]] = {}
    for lesson in lessons:
        _require(isinstance(lesson, dict) and isinstance(lesson.get("id"), str), "LESSON_RECORD_INVALID")
        expected = lesson.get("content_sha256")
        actual = sha256(_canonical({k: v for k, v in lesson.items() if k != "content_sha256"})).hexdigest().upper()
        _require(expected == actual and lesson.get("native_learning_status") == "NOT_SUBMITTED",
                 "LESSON_CONTENT_OR_STATUS_INVALID")
        by_id[lesson["id"]] = lesson
    _require(all(lesson_id in by_id for lesson_id in LESSON_IDS), "REQUIRED_LESSON_MISSING")
    return {"document": document, "by_id": by_id}


def learning_catalog_snapshot() -> dict[str, Any]:
    """Expose the existing lesson custody as a read-only readiness projection.

    This reports whether the Professor/Student catalog is source-bound and
    still unsubmitted. It does not submit lessons, write a Librarian record,
    or imply native acceptance.
    """
    catalog = _verified_catalog()
    lessons = catalog["by_id"]
    return {
        "schema": SCHEMA,
        "status": "PASS_OWNER_LOCAL_LEARNING_CATALOG_BOUND",
        "source_sha256": LESSON_SOURCE_SHA,
        "lesson_count": len(lessons),
        "lesson_ids": sorted(lessons),
        "native_learning_status": "NOT_SUBMITTED",
        "native_librarian_ack": "NOT_ESTABLISHED",
        "native_acceptance": False,
        "authority_effect": "NONE",
    }


def professor_observe(*, task_id: str, trace_gap_items: list[Mapping[str, Any]],
                      effect_receipt_id: str, learning_ack_digest: str) -> dict[str, Any]:
    """Select lessons from the actual observed gaps, not from caller labels."""
    _require(re.fullmatch(r"TARGET_TASK:[A-F0-9]{32}", task_id) is not None, "PROFESSOR_TASK_ID_INVALID")
    _require(isinstance(trace_gap_items, list) and trace_gap_items, "PROFESSOR_TRACE_GAP_REQUIRED")
    _require(isinstance(effect_receipt_id, str) and effect_receipt_id, "PROFESSOR_EFFECT_REF_REQUIRED")
    _require(isinstance(learning_ack_digest, str) and re.fullmatch(r"[A-Fa-f0-9]{64}", learning_ack_digest),
             "PROFESSOR_LEARNING_REF_INVALID")
    catalog = _verified_catalog()
    codes = {item.get("code") for item in trace_gap_items if isinstance(item, Mapping)}
    selected_ids: list[str] = []
    if "TASK_LEARNING_ACK_LACKS_CAUSAL_LESSON_CONTENT" in codes:
        selected_ids.append(LESSON_IDS[0])
    if "NATIVE_LEARNING_CONSUMER_ACK_NOT_ESTABLISHED" in codes or "NATIVE_LIBRARIAN_ACK_NOT_ESTABLISHED" in codes:
        selected_ids.extend(LESSON_IDS[1:])
    _require(selected_ids, "PROFESSOR_FOUND_NO_SOURCE_BOUND_LESSON")
    selected = [catalog["by_id"][lesson_id] for lesson_id in dict.fromkeys(selected_ids)]
    packet = {
        "schema": SCHEMA,
        "source_sha256": LESSON_SOURCE_SHA,
        "task_id": task_id,
        "effect_receipt_id": effect_receipt_id,
        "learning_ack_digest": learning_ack_digest,
        "selected_lesson_ids": [lesson["id"] for lesson in selected],
        "selected_lesson_content_sha256": [lesson["content_sha256"] for lesson in selected],
        "observed_gap_codes": sorted(codes),
        "classification": "OWNER_LOCAL_SOURCE_BOUND_PROFESSOR_OBSERVATION",
        "native_accepted": False,
        "authority_effect": "NONE",
    }
    return {
        "status": "PASS_OWNER_LOCAL_PROFESSOR_OBSERVATION",
        "packet": packet,
        "packet_sha256": sha256(_canonical(packet)).hexdigest().upper(),
        "catalog_sha256": LESSON_SOURCE_SHA,
        "selected_lesson_count": len(selected),
        "native_accepted": False,
        "authority_effect": "NONE",
    }


def student_replay(*, professor: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Apply the observed lesson in a fresh-process-shaped admission context."""
    _require(professor.get("status") == "PASS_OWNER_LOCAL_PROFESSOR_OBSERVATION", "STUDENT_PROFESSOR_INPUT_INVALID")
    packet = professor.get("packet")
    _require(isinstance(packet, Mapping), "STUDENT_LESSON_PACKET_MISSING")
    _require(packet.get("source_sha256") == LESSON_SOURCE_SHA, "STUDENT_SOURCE_BINDING_INVALID")
    _require(professor.get("packet_sha256") == sha256(_canonical(packet)).hexdigest().upper(),
             "STUDENT_PACKET_DIGEST_INVALID")
    catalog = _verified_catalog()
    ids = packet.get("selected_lesson_ids")
    _require(isinstance(ids, list) and ids and all(item in catalog["by_id"] for item in ids),
             "STUDENT_SELECTED_LESSONS_INVALID")
    content_hashes = [catalog["by_id"][item]["content_sha256"] for item in ids]
    _require(content_hashes == packet.get("selected_lesson_content_sha256"), "STUDENT_CONTENT_BINDING_INVALID")
    _require(isinstance(candidate, Mapping), "STUDENT_CANDIDATE_INVALID")
    _require(candidate.get("claims_native_acceptance") is False
             and candidate.get("native_learning_accepted") is False
             and candidate.get("authority_effect") == "NONE"
             and candidate.get("learning_disposition") == "OWNER_LOCAL_ACCEPTED",
             "STUDENT_NATIVE_PROMOTION_OR_SCOPE_INVALID")
    return {
        "schema": SCHEMA,
        "status": "PASS_OWNER_LOCAL_STUDENT_REPLAY_NONNATIVE",
        "task_id": packet["task_id"],
        "packet_sha256": professor["packet_sha256"],
        "source_sha256": LESSON_SOURCE_SHA,
        "replayed_lesson_ids": list(ids),
        "prevented_claims": ["ROOT_NATIVE_ACCEPTED", "PB_NATIVE_ACCEPTED", "NATIVE_LIBRARIAN_ACK"],
        "candidate_disposition": "OWNER_LOCAL_ACCEPTED",
        "native_accepted": False,
        "authority_effect": "NONE",
    }


def run_professor_student_cycle(*, task_id: str, trace_gap_items: list[Mapping[str, Any]],
                                effect_receipt_id: str, learning_ack_digest: str) -> dict[str, Any]:
    professor = professor_observe(
        task_id=task_id, trace_gap_items=trace_gap_items,
        effect_receipt_id=effect_receipt_id, learning_ack_digest=learning_ack_digest,
    )
    student = student_replay(
        professor=professor,
        candidate={
            "claims_native_acceptance": False,
            "native_learning_accepted": False,
            "authority_effect": "NONE",
            "learning_disposition": "OWNER_LOCAL_ACCEPTED",
        },
    )
    return {
        "schema": SCHEMA,
        "status": "PASS_OWNER_LOCAL_PROFESSOR_STUDENT_REPLAY",
        "professor": professor,
        "student": student,
        "source_sha256": LESSON_SOURCE_SHA,
        "native_accepted": False,
        "authority_effect": "NONE",
    }


# M060 typed learning extension: read-only owner-local advice, not a grant.
import os as _os
import sqlite3 as _sqlite3
import runpy as _runpy
import subprocess as _subprocess
from datetime import datetime as _datetime, timezone as _timezone

_MROOT=ROOT/"ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105"
_MSTATE=_MROOT/"L0_OWNER_LOCAL_STATE"
_MDB=_MSTATE/"TARGET_DISPOSABLE_OWNER_LOCAL_INGRESS.sqlite"
_MLEDGER=_MSTATE/"m060-owner-local-ack.json"
_MREAD=_MROOT/"src/root_m001_r015_r200_l0_readmodel_r006.py"
_MREAD_SHA="B4DF3DA19713B2B7B7DBB1F9D77EDE7E47C5557A311376BCCB5EEBF0F83D3539"
_MGEN="0eca39ea72b637a86836b3bdd220f13d62268eaa"
_MREL=ROOT/"J70JOINT_ACTIVATION_COMPOSITION_R004/R013_FINAL_SELECTED_GENERATION"
_MVEC=_MREL/"R015_EXACT_DESCRIPTOR_DIVERSITY_QA/EXACT_DESCRIPTOR_VECTOR.json"
_MVEC_SHA="B1FDE98610379C3E96870EEFA8896FFE53A46171312D36E9073700B66B7FAC46"
_MNATIVE=ROOT/"R037K_FRONTIER_R001/r006_selected_joint_cutover.py"
_MNATIVE_SHA="E87F67306D185DDA54ED476ABDAE38710A067CBF9E0F0B484ECC9CBB68A5C5DB"
_MHIST=ROOT/"ROOT_M001_CONTINUOUS_INCREMENT_EXECUTION_R009_EXACT_DESCRIPTOR_CUSTODY_20261125_Q8M4/R009_INHERITED_DESCRIPTOR_RESULT.json"
_MHIST_SHA="01F31ED9A21B5FAEE0ADBB9292A112DC05756321B37E3E94E4FE17B12D4D6E14"
_MSCHEMA="BG_ROOT_PROFESSOR_STUDENT_M060_OWNER_LOCAL_V1"
def _mread(p,pin=None):
    p=Path(p)
    a=p.lstat()
    _require(p.is_file() and not p.is_symlink() and not p.is_junction() and a.st_nlink==1,"M060_PHYSICAL_FILE_REQUIRED")
    _require(p.is_relative_to(ROOT) and not any(z.is_symlink() or z.is_junction() for z in p.parents if z.is_relative_to(ROOT)),"M060_SOURCE_SCOPE")
    with p.open("rb") as f:b=f.read();q=_os.fstat(f.fileno())
    z=p.lstat()
    _require((a.st_ino,a.st_size,a.st_mtime_ns)==(q.st_ino,q.st_size,q.st_mtime_ns)==(z.st_ino,z.st_size,z.st_mtime_ns) and len(b)==a.st_size,"M060_SOURCE_RACED")
    _require(pin is None or sha256(b).hexdigest().upper()==pin,"M060_SOURCE_DIGEST_MISMATCH")
    return b

def _mstrict(b):
    def pairs(items):
        d={}
        for k,v in items:
            _require(k not in d,"M060_DUPLICATE_FIELD");d[k]=v
        return d
    return json.loads(b,object_pairs_hook=pairs)

def _mhead():
    def read(*a):
        p=_subprocess.run(["git","--no-replace-objects","--no-optional-locks","-C",str(_MROOT),*a],stdin=_subprocess.DEVNULL,capture_output=True,timeout=30)
        _require(p.returncode==0,"M060_GIT_READ_FAILED");return p.stdout
    head=read("rev-parse","HEAD").decode().strip()
    _require(head==_MGEN and not read("status","--porcelain=v1","--untracked-files=no") and not read("for-each-ref","--format=%(refname)","refs/replace/"),"M060_SELECTED_GENERATION_CHANGED")
    _require(read("show","HEAD:src/"+_MREAD.name)==_mread(_MREAD,_MREAD_SHA),"M060_READER_NOT_SELECTED")
    return head

def professor_observe_m060(*,failure):
    """Retrieve an exact acknowledged incident from the incumbent M060 reader.
    First schema adapter is deliberately scoped to the known custody failure.
    """
    _require(type(failure) is dict and set(failure)=={"signature","role","scope"},"M060_FAILURE_CONTEXT_GRAIN")
    _require(failure["scope"]=="PRIVATE_CUSTODY_QUALIFICATION","M060_SCOPE_NOT_PRIVATE_QUALIFICATION")
    _require(failure["signature"] in ("INHERITANCE_READBACK_AND_COMPENSATION","R009_INHERITANCE_READBACK"),"M060_FAILURE_SIGNATURE_UNQUALIFIED")
    _require(isinstance(failure["role"],str),"M060_ROLE_REQUIRED")
    head=_mhead()
    vector=_mstrict(_mread(_MVEC,_MVEC_SHA))
    rr=[x for x in vector["rows"] if x["role"]==failure["role"]]
    _require(len(rr)==1,"M060_EXACT_ROLE_NOT_FOUND")
    role=rr[0];p=Path(role["path"])
    _require(p.is_relative_to(_MROOT) and failure["role"]=="TRACKED:"+p.relative_to(_MROOT).as_posix(),"M060_FOREIGN_ROLE")
    _mread(p,role["before_sha256"])
    _mread(_MNATIVE,_MNATIVE_SHA)
    native=_runpy.run_path(str(_MNATIVE),run_name="m060_actual_native_descriptor_reader")
    _require(sha256(native["q"].m.descriptor(p)).hexdigest().upper()==role["descriptor_sha256"],"M060_LIVE_DESCRIPTOR_MOVED")
    db=_mread(_MDB);ld=_mread(_MLEDGER)
    m=_runpy.run_path(str(_MREAD),run_name="m060_actual_selected_librarian_consumer")
    identities,local=m["actual_local"]()
    _require(local["ack_count"]==len(identities) and local["ack_count"]>=23,"M060_ACK_INCOMPLETE")
    matches=[]
    with _sqlite3.connect(_MDB.as_uri()+"?mode=ro",uri=True,timeout=8) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        rows=c.execute("SELECT r.task_id,r.result_json,r.receipt_digest,l.ack_digest FROM receipts r JOIN learning l ON l.task_id=r.task_id AND l.receipt_id=r.receipt_id WHERE l.accepted=1").fetchall()
        _require(len(rows)==len(identities) and {r[0] for r in rows}==set(identities),"M060_SNAPSHOT_JOIN_MOVED")
        for wid,body,effect,learning in rows:
            x=_mstrict(body);identity=identities[wid]
            _require(effect==identity["effect"] and x["receipt_sha256"]==effect and x["content_sha256"]==identity["artifact"],"M060_RECEIPT_IDENTITY_MISMATCH")
            rel=x["relative_path"]
            if not rel.startswith("artifacts/learning/"):continue
            _require(re.fullmatch(r"artifacts/learning/[A-Za-z0-9_-]+\.json",rel) is not None,"M060_LEARNING_PATH_SCOPE")
            obj=_mstrict(_mread(_MSTATE/"effect-workspace"/rel,identity["artifact"]))
            if obj.get("schema")!="BG_ARIADNE_CUSTODY_LEARNING_V1" or obj.get("incident")!="INHERITANCE_READBACK_AND_COMPENSATION":continue
            _require(obj.get("selected_release_adopted") is False and obj.get("current")=="J70_R019" and obj.get("historical")=="R009","M060_CUSTODY_LESSON_SCHEMA_OR_SCOPE")
            # The historical payload carries a version label, not a path.
            # Resolve only this typed legacy label to its exact existing receipt.
            evidence=_MREL/"R019_EXACT_HISTORICAL_PARENT_QA/RESULT.json"
            evidence_sha=obj["evidence_sha256"]
            _require(re.fullmatch(r"[A-F0-9]{64}",evidence_sha) is not None,"M060_EVIDENCE_DIGEST")
            ev=_mstrict(_mread(evidence,evidence_sha))
            _require(ev.get("status")=="PASS_ALL_THREE_R009_DIRECT_PARENT_NATIVE_COMPENSATIONS" and ev.get("native_root_accepted") is False and ev.get("selected_release_authorized") is False and ev.get("historical_fixture_preserved") is True and ev.get("selected_sources_preserved") is True,"M060_LESSON_EVIDENCE_NOT_QUALIFIED")
            cases=[y for y in ev["cases"] if y["role"]==failure["role"]]
            if not cases:continue
            _require(len(cases)==1,"M060_DUPLICATE_EVIDENCE_ROLE")
            case=cases[0]
            _require(case["status"]=="PASS_R009_DIRECT_PARENT_EXACT_FORWARD_RENAME_COMPENSATION" and case["fixture_reclaimed"] is True,"M060_RECOVERY_CASE_NOT_QUALIFIED")
            steps={s["step"]:s for s in case["steps"]}
            for step in ("FORWARD_TARGET","FORWARD_BACKUP","RESTORED_ORIGINAL","RETAINED_POSTIMAGE"):
                s=steps[step]
                _require(s["descriptor_sha256"]==role["descriptor_sha256"] and all(s[k] is True for k in ("descriptor_exact","identity_exact","bytes_exact")),"M060_CASE_DESCRIPTOR_OR_IDENTITY")
            historical=_mstrict(_mread(_MHIST,_MHIST_SHA))
            _require(historical["rollback_exact"] and historical["selected_fixture_method"]=="source_dacl" and all(historical["native_replace"].values()),"M060_HISTORICAL_METHOD_NOT_QUALIFIED")
            hp=ROOT/"CI9ACL_Q8M4"
            _require(hp.is_dir() and not hp.is_symlink() and not hp.is_junction() and sha256(native["q"].m.descriptor(hp)).hexdigest().upper()==ev["historical_parent_sha256"],"M060_QUALIFIED_PARENT_CONTEXT_MOVED")
            matches.append({"work_id":wid,"artifact_sha256":identity["artifact"],"effect_receipt_sha256":identity["effect"],"librarian_ack_id":identity["ack"],"learning_ack_digest":learning,"evidence_sha256":evidence_sha,"historical_evidence_sha256":_MHIST_SHA,"historical_parent_descriptor_sha256":ev["historical_parent_sha256"],"historical_parent":str(hp),"role":role["role"],"source_sha256":role["before_sha256"],"candidate_sha256":role["after_sha256"],"descriptor_sha256":role["descriptor_sha256"],"qualified_method":"R009_SOURCE_DACL_DIRECT_PARENT_REPLACE_AND_RENAME_COMPENSATION"})
        c.rollback()
    _require(_mread(_MDB)==db and _mread(_MLEDGER)==ld and _mhead()==head,"M060_CUSTODY_SNAPSHOT_CHANGED")
    _require(len(matches)==1,"M060_NO_UNIQUE_APPLICABLE_ACKNOWLEDGED_LESSON")
    body={"schema":_MSCHEMA,"failure":failure,"selected_head":head,"lesson":matches[0],"ledger_sha256":sha256(ld).hexdigest().upper(),"event_tip":local["event_tip"],"authority_effect":"NONE","selected_release_authorized":False,"native_root_accepted":False}
    return {"status":"PASS_M060_OWNER_LOCAL_PROFESSOR_OBSERVATION","packet":body,"packet_sha256":sha256(_canonical(body)).hexdigest().upper()}

def student_replay_m060(*,professor,candidate,verified_observation=None):
    """Reconcile a retrieved lesson to a proposed private action, not a grant.
    The internal caller can pass only its just-retrieved verified observation;
    external callers must omit it and perform fresh retrieval.
    """
    _require(type(professor) is dict and professor.get("status")=="PASS_M060_OWNER_LOCAL_PROFESSOR_OBSERVATION","M060_PROFESSOR_REQUIRED")
    packet=professor.get("packet")
    _require(isinstance(packet,dict) and professor.get("packet_sha256")==sha256(_canonical(packet)).hexdigest().upper(),"M060_PROFESSOR_PACKET_DIGEST")
    _require(packet.get("selected_head")==_mhead(),"M060_STALE_GENERATION")
    _require(type(candidate) is dict and set(candidate)=={"scope","method","claims_native_acceptance","selected_release_authorized"} and candidate["scope"]=="PRIVATE_CUSTODY_QUALIFICATION" and candidate["claims_native_acceptance"] is False and candidate["selected_release_authorized"] is False,"M060_STUDENT_SCOPE_OR_AUTHORITY")
    # This is not an externally exposed admission endpoint. Always read live
    # custody before the final decision; no caller-provided proof is trusted.
    _require(verified_observation is None,"M060_CALLER_VERIFICATION_FORBIDDEN")
    fresh=professor_observe_m060(failure=packet["failure"])
    _require(fresh==professor,"M060_LESSON_OR_SNAPSHOT_MOVED")
    method=packet["lesson"]["qualified_method"]
    if candidate["method"] not in ("UNRESOLVED",method):
        raise ProfessorStudentRefused("M060_KNOWN_RECURRENCE_REQUIRES_QUALIFIED_METHOD")
    return {"schema":_MSCHEMA,"status":"PASS_M060_OWNER_LOCAL_STUDENT_REPLAY","action":"RECOVER_QUALIFIED_PRIVATE_CUSTODY_METHOD","method":method,"packet_sha256":professor["packet_sha256"],"lesson":packet["lesson"],"scope":"PRIVATE_CUSTODY_QUALIFICATION","authority_effect":"NONE","native_root_accepted":False,"selected_release_authorized":False,"dispatchable":False}
