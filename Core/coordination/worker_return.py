# Provenance: adapted from the Project Brain control plane checkout
# C:/Users/iamhu/OpenClaw/project-brain-control-plane (HEAD 82268637), src/core/worker_return.py
# Only import paths are changed to the FU coordination package (S6 assimilation).
"""Epoch-safe typed worker return for evidence publication and work completion."""
from __future__ import annotations
import hashlib, json, os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .runtime_epoch_attachment_projection import validate_epoch_manifest_for_attachment
from .session_clerical_projection import project_session_coordination
from .frontier_authority import evaluate_frontier_capability
from .worker_return_custody import evaluate_exact_worker_return_custody
from .sqlite_store import ProjectBrainStore

SCHEMA="PB_TYPED_WORKER_RETURN_RESULT_V1"


def _canon(v: Any)->str:
    return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False)


def _runtime_ref(m):
    return "PB_RUNTIME_EPOCH_CURRENT:"+hashlib.sha256(_canon(m).encode()).hexdigest()


def _stable(prefix,v):
    return prefix+":"+hashlib.sha256(_canon(v).encode()).hexdigest()


def _fail(reason,**extra):
    return {"schema":SCHEMA,"status":"FAIL_CLOSED","reason":reason,
            "events_emitted":[],"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY",**extra}


def record_worker_return(*, current_manifest, current_manifest_path:Path, catalog, work_id, evidence_path:Path,
                         expected_evidence_sha256, expected_current_runtime_epoch_ref,
                         frontier_id, frontier_state_version, task_id, lease_id, worker_id,
                         session_id, process_id, expected_task_state_version,
                         expected_lease_state_version):
    valid=validate_epoch_manifest_for_attachment(current_manifest)
    if valid.get("status")!="PASS": return _fail("CURRENT_RUNTIME_MANIFEST_INVALID")
    m=valid["manifest"]
    if _runtime_ref(m)!=expected_current_runtime_epoch_ref: return _fail("CURRENT_RUNTIME_REF_MISMATCH")
    if catalog.get("schema")!="PB_PORTFOLIO_READY_WORK_CATALOG_V1" or catalog.get("observed_main_ref")!=m.get("canonical_main_ref"):
        return _fail("CURRENT_CATALOG_BINDING_INVALID")
    rows=[r for r in catalog.get("work_records",[]) if r.get("work_id")==work_id]
    if len(rows)!=1: return _fail("EXACT_CURRENT_WORK_REQUIRED",work_count=len(rows))
    work=rows[0]
    if work.get("authority_state")!="ALLOW": return _fail("WORK_AUTHORITY_NOT_ALLOW")
    # Current frontier-derived Ready Work uses the durable frontier identity as
    # work_id and carries the exact state version in provenance. Never allow a
    # caller to borrow authority from a different authorized frontier.
    expected_frontier_ref = f"{frontier_id}@state_version:{frontier_state_version}"
    if work_id != frontier_id:
        return _fail("WORK_FRONTIER_IDENTITY_MISMATCH")
    if expected_frontier_ref not in (work.get("provenance_refs") or []):
        return _fail("WORK_FRONTIER_VERSION_BINDING_MISSING")
    # EVIDENCE_PUBLISHED and WORK_COMPLETE are persistent mutations. A caller
    # cannot omit IMPLEMENT from a forged ALLOW catalog row and thereby skip
    # the exact frontier-scoped live authorization checks below.
    capabilities = work.get("capability_requirements")
    if not isinstance(capabilities, list) or "IMPLEMENT" not in capabilities:
        return _fail("WORKER_RETURN_IMPLEMENT_CAPABILITY_REQUIRED")
    if not isinstance(expected_evidence_sha256, str) or len(expected_evidence_sha256) != 64 or any(
        c not in "0123456789abcdefABCDEF" for c in expected_evidence_sha256
    ):
        return _fail("EVIDENCE_SHA256_INVALID")
    if not evidence_path.is_file() or hashlib.sha256(evidence_path.read_bytes()).hexdigest().lower()!=expected_evidence_sha256.lower():
        return _fail("EVIDENCE_HASH_MISMATCH_OR_UNAVAILABLE")
    store_path=Path(m["brain_store"]["path"]).resolve()
    if not store_path.is_file():
        return _fail("RUNTIME_STORE_UNAVAILABLE")
    observed_store_hash=hashlib.sha256(store_path.read_bytes()).hexdigest()
    store_hash_drift=observed_store_hash!=m["brain_store"]["sha256"]
    # Whole-file SHA remains integrity evidence, but a live SQLite database can
    # move under unrelated append-only coordination/audit traffic. Mutation
    # currentness is therefore re-established from exact semantic dependencies.
    store=ProjectBrainStore(store_path)
    if store.schema_version()!=m["brain_store"]["schema_version"]:
        return _fail("RUNTIME_STORE_SCHEMA_MISMATCH")
    frontier=store.get_object(frontier_id)
    if not frontier or frontier.get("_state_version")!=frontier_state_version:
        return _fail("FRONTIER_VERSION_MISMATCH")
    # Require actual owner-bound TASK/WORK_ITEM lease custody before generating
    # an evidence publication or completion event. A catalog ALLOW is not a
    # lease, worker identity, session, or mutation grant.
    task=store.get_object(task_id)
    lease=store.get_object(lease_id)
    active_leases=store.list_objects(
        subject_id=frontier["subject_id"], domain_id=frontier["domain_id"],
        object_types=["LEASE"],
    )
    custody=evaluate_exact_worker_return_custody(
        frontier=frontier, task=task, lease=lease,
        active_task_leases=active_leases,
        frontier_id=frontier_id, task_id=task_id, lease_id=lease_id,
        worker_id=worker_id, session_id=session_id, process_id=process_id,
        expected_task_state_version=expected_task_state_version,
        expected_lease_state_version=expected_lease_state_version,
    )
    if custody.get("status")!="PASS_CUSTODY_ONLY":
        return _fail("EXACT_WORKER_CUSTODY_NOT_QUALIFIED", custody_reason=custody.get("reason"))
    with store.connect() as con:
        auth=[dict(x) for x in con.execute("SELECT grant_id,actor_id,subject_id,domain_id,capability,authorized_by,status FROM authority_grants WHERE actor_id=? AND subject_id=? AND domain_id=? ORDER BY grant_id",
             (m["scope"]["actor_id"],m["scope"]["subject_id"],frontier["domain_id"])).fetchall()]
    for cap in work.get("capability_requirements") or []:
        # RETRIEVE and VALIDATE are non-mutating capabilities; the return mutation
        # is gated by exact frontier-scoped IMPLEMENT authority.
        if cap in {"RETRIEVE","VALIDATE"}: continue
        projection=evaluate_frontier_capability(frontier={**frontier,"state_version":frontier["_state_version"]},
                                                semantic_capability=cap,authority_rows=auth)
        if projection.get("decision")!="ALLOW": return _fail("REQUIRED_CAPABILITY_NOT_AUTHORIZED",capability=cap)
    now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    ref=f"LOCAL_FILE:{evidence_path.resolve()}#sha256={expected_evidence_sha256}"
    base={"work_id":work_id,"evidence_ref":ref,"main":m["canonical_main_ref"],"frontier_id":frontier_id,
          "frontier_state_version":frontier_state_version,"task_id":task_id,
          "task_state_version":expected_task_state_version,"lease_id":lease_id,
          "lease_state_version":expected_lease_state_version,"worker_id":worker_id,
          "session_id":session_id,"process_id":process_id}
    event_rows=[]
    for et in ("EVIDENCE_PUBLISHED","WORK_COMPLETE"):
        event_id=_stable("PB_COORD_EVENT:WORKER_RETURN",{**base,"event_type":et})
        source_refs=[ref,frontier_id]
        event_rows.append({"schema":"PB_SESSION_COORDINATION_EVENT_V1","event_id":event_id,"event_type":et,
               "session_id":session_id,"process_id":process_id,
               "work_id":work_id,"observed_main_ref":m["canonical_main_ref"],"emitted_at_utc":now,
               "source_refs":source_refs,"collision_scopes":list(work.get("collision_scope") or []),
               "related_refs":[work_id,frontier_id,task_id,lease_id,worker_id],"summary":f"Typed worker return: {et}.",
               "reselection_required":True,"authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"})
    # Replays reuse the original timestamp/payload. Any other payload drift for
    # a stable event identity fails closed before the transaction begins.
    with store.connect() as con:
        for index,event in enumerate(event_rows):
            prior=con.execute("SELECT payload_json FROM events WHERE event_id=?",(event["event_id"],)).fetchone()
            if not prior: continue
            prior_event=json.loads(prior["payload_json"])
            comparable_new={k:v for k,v in event.items() if k!="emitted_at_utc"}
            comparable_old={k:v for k,v in prior_event.items() if k!="emitted_at_utc"}
            if comparable_new!=comparable_old:
                return _fail("COORDINATION_EVENT_IDENTITY_COLLISION",event_id=event["event_id"])
            event_rows[index]=prior_event
    validation=project_session_coordination(event_rows)
    if validation.get("status")!="PASS": return _fail("COORDINATION_BUNDLE_INVALID",detail=validation)
    disk=json.loads(current_manifest_path.read_text(encoding="utf-8-sig"))
    if _runtime_ref(disk)!=expected_current_runtime_epoch_ref:
        return _fail("CURRENT_MANIFEST_CHANGED_BEFORE_COORDINATION_BUNDLE")
    # Publish evidence + completion in one IMMEDIATE SQLite transaction.
    # Revalidate exact frontier version and scoped authority under the same write
    # lock so concurrent revocation/frontier mutation cannot race completion.
    with store.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        live=con.execute("SELECT state_version,payload_json FROM objects WHERE object_id=?",(frontier_id,)).fetchone()
        if not live or live["state_version"]!=frontier_state_version:
            return _fail("FRONTIER_VERSION_CHANGED_BEFORE_COMMIT")
        live_frontier=json.loads(live["payload_json"]); live_frontier["_state_version"]=live["state_version"]
        def _locked_object(object_id):
            row=con.execute(
                "SELECT object_id,state_version,payload_json FROM objects WHERE object_id=?",
                (object_id,),
            ).fetchone()
            if row is None:
                return None
            obj=json.loads(row["payload_json"])
            obj["_state_version"]=row["state_version"]
            return obj
        current_task=_locked_object(task_id)
        current_lease=_locked_object(lease_id)
        active_rows=con.execute(
            "SELECT object_id,state_version,payload_json FROM objects "
            "WHERE object_type='LEASE' AND subject_id=? AND domain_id=?",
            (live_frontier["subject_id"],live_frontier["domain_id"]),
        ).fetchall()
        active_census=[]
        for row in active_rows:
            obj=json.loads(row["payload_json"])
            obj["_state_version"]=row["state_version"]
            active_census.append(obj)
        committed_custody=evaluate_exact_worker_return_custody(
            frontier=live_frontier, task=current_task, lease=current_lease,
            active_task_leases=active_census,
            frontier_id=frontier_id, task_id=task_id, lease_id=lease_id,
            worker_id=worker_id, session_id=session_id, process_id=process_id,
            expected_task_state_version=expected_task_state_version,
            expected_lease_state_version=expected_lease_state_version,
        )
        if committed_custody.get("status")!="PASS_CUSTODY_ONLY":
            return _fail(
                "EXACT_WORKER_CUSTODY_CHANGED_BEFORE_COMMIT",
                custody_reason=committed_custody.get("reason"),
            )
        live_auth=[dict(x) for x in con.execute(
            "SELECT grant_id,actor_id,subject_id,domain_id,capability,authorized_by,status FROM authority_grants WHERE actor_id=? AND subject_id=? AND domain_id=? ORDER BY grant_id",
            (m["scope"]["actor_id"],m["scope"]["subject_id"],live_frontier["domain_id"])).fetchall()]
        for cap in work.get("capability_requirements") or []:
            if cap in {"RETRIEVE","VALIDATE"}: continue
            projection=evaluate_frontier_capability(frontier=live_frontier,semantic_capability=cap,authority_rows=live_auth)
            if projection.get("decision")!="ALLOW":
                return _fail("REQUIRED_CAPABILITY_CHANGED_BEFORE_COMMIT",capability=cap)
        # A new lease, session or evidence digest cannot be used to
        # complete the same work a second time under another return ID.
        # This is checked under the same write lock as the event insertion.
        terminal=con.execute(
            "SELECT event_id,payload_json FROM events WHERE event_type='WORK_COMPLETE'"
        ).fetchall()
        current_event_ids={event["event_id"] for event in event_rows}
        for terminal_row in terminal:
            prior_completion=json.loads(terminal_row["payload_json"])
            if (
                prior_completion.get("work_id")==work_id
                and prior_completion.get("observed_main_ref")==m["canonical_main_ref"]
                and terminal_row["event_id"] not in current_event_ids
            ):
                return _fail("WORK_ALREADY_COMPLETED_UNDER_DIFFERENT_RETURN")
        for event in event_rows:
            payload=_canon(event)
            prior=con.execute("SELECT payload_json FROM events WHERE event_id=?",(event["event_id"],)).fetchone()
            if prior and prior["payload_json"]!=payload:
                return _fail("COORDINATION_EVENT_IDENTITY_COLLISION",event_id=event["event_id"])
            if not prior:
                con.execute("INSERT INTO events(event_id,event_type,payload_json,created_at_utc) VALUES(?,?,?,?)",
                            (event["event_id"],event["event_type"],payload,event.get("emitted_at_utc")))
    events=[event["event_id"] for event in event_rows]
    after_hash=hashlib.sha256(store_path.read_bytes()).hexdigest()
    successor=deepcopy(m); successor["brain_store"]["sha256"]=after_hash
    refs=list(successor.get("evidence_refs") or [])
    for x in (ref,*events):
        if x not in refs: refs.append(x)
    successor["evidence_refs"]=refs
    marker="CURRENT_SCHEDULER_OBSERVATION_STALE_AFTER_WORKER_RETURN"
    limits=list(successor.get("limitations") or [])
    if marker not in limits: limits.append(marker)
    successor["limitations"]=limits
    disk=json.loads(current_manifest_path.read_text(encoding="utf-8-sig"))
    if _runtime_ref(disk)!=expected_current_runtime_epoch_ref:
        return _fail("STORE_MUTATED_CURRENT_MANIFEST_CHANGED",events_emitted=events,
                     brain_store_sha256_after=after_hash,manifest_recovery_required=True)
    tmp=current_manifest_path.with_name(current_manifest_path.name+".worker-return.tmp")
    tmp.write_text(json.dumps(successor,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    os.replace(tmp,current_manifest_path)
    return {"schema":SCHEMA,"status":"PASS","work_id":work_id,"evidence_ref":ref,
            "events_emitted":events,"reselection_required":True,"manifest_updated":True,
            "brain_store_sha256_after":after_hash,"successor_current_runtime_epoch_ref":_runtime_ref(successor),
            "authority_effect":"NONE","control_plane_effect":"COORDINATION_ONLY"}
