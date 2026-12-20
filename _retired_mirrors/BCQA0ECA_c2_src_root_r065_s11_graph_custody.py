"""R065 S11: explicitly persist the S10 historical PB graph in the SAME Root R155 Store.

This adds NO Store, scheduler, PB Ready Work, protected Root event or authority.
Only an already-initialized, existing RootFacingConsumer's RootCustodyRuntime.store
may receive ONE idempotent owner-local activation. The graph is selected by Root
mission and source pins, never from PB work priority or caller-supplied data.

S11 is owner-local source candidate. Native Root acceptance remains false.
"""
from __future__ import annotations
from contextlib import closing
import hashlib, json, os, sqlite3, stat
from pathlib import Path
from typing import Any, Mapping
import greenfield_root as root_store
import root_r065_graph_custody_read as s10

ROOT=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain")
WORK=ROOT/"work"
STORE_SOURCE=Path(root_store.__file__).resolve()
READER_SOURCE=Path(s10.__file__).resolve()
STORE_PIN="021989F7D64213D0388EB93AE44A51A4E70693E18D675AAE701BD4962B1C46B1"
READER_PIN="D80CC74F17ED14FDCA0CDDB05F7B7AD60C5C6AA43BDC195E1299CD391B888067"
IDENTITY="TARGET_CAPABILITY_ACTIVATION:R065_S11:"+s10.JOIN_DIGEST[:32]
CONSUMER="ORIGINAL_ROOT_M001_EXISTING_R155_SINGLE_CONSUMER"
CLASSIFICATION="OWNER_LOCAL_EXISTING_ROOT_R155_GRAPH_STORE_CUSTODY"
EFFECT_SCOPE="TARGET_DISPOSABLE_ROOT_R155_HISTORICAL_PB_GRAPH_ONLY"
SCHEMA="BG_ROOT_M001_R065_S11_ROOT_EXISTING_CONSUMER_GRAPH_CUSTODY_V1"
RESULT_SCHEMA="BG_ROOT_M001_R065_S11_HISTORICAL_PB_GRAPH_IN_EXISTING_R155_STORE_V1"
EVENT="TARGET_CAPABILITY_CONSUMER_ACTIVATED_OWNER_LOCAL"

class CustodyRefused(ValueError):pass
def need(condition:bool,code:str)->None:
    if not condition:raise CustodyRefused("R065_S11_REFUSED:"+code)
def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def _qualify_path(consumer:Any)->Path:
    state=Path(consumer.base.state_dir)
    need(state.is_absolute() and state.parent==WORK and
         state.name.startswith("TARGET_DISPOSABLE_R065_S11_")
         and len(state.name)<=85 and state.name.isascii()
         and state.name.replace("_","").replace("-","").isalnum(),
         "STATE_NOT_FIXED_ROOT_LOCAL_DISPOSABLE_SCOPE")
    need(state.is_dir() and not state.is_symlink(),"STATE_MISSING_OR_REPARSE")
    need(WORK.is_dir() and not WORK.is_symlink(),"ROOT_WORK_SOURCE_UNAVAILABLE")
    db=Path(consumer.base.runtime.store.path)
    need(db==state/"TARGET_DISPOSABLE_ROOT_LOCAL_RUNTIME.sqlite" and db.is_file()
         and not db.is_symlink(),"EXISTING_ROOT_CONSUMER_STORE_NOT_BOUND")
    for p in (state,db):
        attr=getattr(p.stat(),"st_file_attributes",0)
        need(not (attr&0x400),"WINDOWS_REPARSE_PATH_REFUSED")
    need(db.stat().st_nlink==1,"ROOT_STORE_HARDLINK_REFUSED")
    need(consumer.base.runtime.store is not None
         and consumer.base.runtime.db==db,
         "ROOT_CONSUMER_WRONG_STORE_OR_RUNTIME")
    return db

def _source_bound_historical(selected_graph:Mapping[str,Any])->dict[str,Any]:
    need(STORE_SOURCE==s10.STORE_CODE.resolve() and
         READER_SOURCE==(s10.SRC/"root_r065_graph_custody_read.py").resolve() and
         STORE_SOURCE.is_file() and READER_SOURCE.is_file()
         and sha(STORE_SOURCE)==STORE_PIN and sha(READER_SOURCE)==READER_PIN,
         "EXISTING_ROOT_OR_S10_SOURCE_DRIFT")
    observed=s10.read_historical_pb_source(selected_graph)
    need(observed["status"]=="PASS_ROOT_FIRST_HISTORICAL_PB_GRAPH_SOURCE_AND_STORE_COLD"
         and observed["root_owner"]=="ORIGINAL_ROOT_M001"
         and observed["root_work_selection_source"]=="ROOT_FIRST_ONLY_NO_WORK_SELECTED"
         and observed["root_dispatchable"] is False
         and observed["pb_ready_work_consulted"] is False
         and observed["native_root_accepted"] is False
         and observed["authority_effect"]=="NONE",
         "ROOT_MISSION_OR_PB_DONOR_SCOPE_UNQUALIFIED")
    return observed

def activation_for(selected_graph:Mapping[str,Any])->dict[str,Any]:
    historical=_source_bound_historical(selected_graph)
    result={
        "schema":RESULT_SCHEMA,
        "status":"OWNER_LOCAL_GRAPH_EVIDENCE_CUSTODIED_R155",
        "root_owner":"ORIGINAL_ROOT_M001",
        "root_graph_source_sha256":s10.PINS[s10.ROOT_GRAPH],
        "joined_source_sha256":s10.PINS[s10.GRAPH],
        "join_sha256":s10.JOIN_DIGEST,
        "graph":historical["historical_pb_graph"],
        "historical_S3_existing_Root_Store":historical["existing_Root_store_custody"],
        "root_dispatchable":False,
        "root_work_selected":False,
        "pb_ready_work_consulted":False,
        "pb_native_store_written":False,
        "new_scheduler_or_store_created":False,
        "native_root_accepted":False,
        "authority_effect":"NONE",
    }
    return {
        "activation_id":IDENTITY,
        "capability_id":"COG-GRAPH-PROJECTION",
        "source_sha256":s10.PINS[s10.GRAPH],
        "result":result,
        "result_digest":root_store.digest(root_store.canonical(result)),
        "classification":CLASSIFICATION,
        "consumer_identity":CONSUMER,
        "effect_scope":EFFECT_SCOPE,
        "authority_effect":"NONE",
        "native_acceptance":False,
    }

def _cold_verified(db:Path,expected:Mapping[str,Any])->dict[str,Any]:
    # SQLite readonly URI and a single snapshot; do not construct a Store or
    # issue even a TEST-ONLY signer while validating historical readback.
    try:
        conn=sqlite3.connect("file:"+db.as_posix()+"?mode=ro",uri=True,timeout=0.5)
        with closing(conn) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            rows=con.execute(
                "SELECT activation_id,capability_id,source_sha256,result_json,"
                "result_digest,classification,consumer_identity,effect_scope,"
                "authority_effect,native_acceptance FROM capability_activations "
                "WHERE activation_id=?",(IDENTITY,)
            ).fetchall()
            events=con.execute(
                "SELECT event_id,event_type,payload_json,previous_digest,event_digest "
                "FROM events ORDER BY sequence"
            ).fetchall()
            counts={table:con.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
                    for table in ("work","authorizations","receipts","learning")}
            all_activations=con.execute(
                "SELECT COUNT(*) FROM capability_activations").fetchone()[0]
            anchors=con.execute(
                "SELECT issuer_id,classification,status FROM issuer_anchors"
            ).fetchall()
            con.rollback()
    except sqlite3.Error as exc:
        raise CustodyRefused("R065_S11_REFUSED:COLD_SQLITE_READBACK_UNAVAILABLE") from exc
    need(len(rows)==1 and all_activations==1,"ACTIVATION_NOT_UNIQUE_OR_MISSING")
    row=rows[0]
    need(row[0]==IDENTITY and row[1]==expected["capability_id"]
         and row[2]==expected["source_sha256"]
         and row[4]==expected["result_digest"]
         and row[5]==CLASSIFICATION and row[6]==CONSUMER
         and row[7]==EFFECT_SCOPE and row[8]=="NONE" and row[9]==0,
         "STORE_RECORD_NOT_SOURCE_BOUND")
    payload=json.loads(row[3])
    need(row[3]==root_store.canonical(payload)
         and root_store.digest(row[3])==row[4]
         and payload==expected["result"],
         "STORE_RESULT_NOT_SOURCE_IDENTICAL")
    prev="0"*64
    matching=[]
    for event_id,kind,data,last,h in events:
        body=json.loads(data)
        need(data==root_store.canonical(body)
             and last==prev
             and root_store.digest(root_store.canonical({
                 "previous_digest":last,"event_type":kind,"payload":body
             }))==h
             and event_id=="TARGET_EVENT:"+h,
             "COLD_HASH_CHAIN_TAMPERED")
        prev=h
        if kind==EVENT and body.get("activation_id")==IDENTITY:
            matching.append(body)
    need(len(matching)==1 and matching[0]=={
        "activation_id":IDENTITY,
        "capability_id":expected["capability_id"],
        "result_digest":expected["result_digest"],
        "consumer_identity":CONSUMER,
        "authority_effect":"NONE",
        "native_acceptance":False},
        "COLD_ACTIVATION_EVENT_MISSING_OR_DUPLICATED")
    need(all(x==0 for x in counts.values()),"ROOT_WORK_OR_PROTECTED_EFFECT_UNEXPECTED")
    # The existing RootLocalRuntime initializes one explicitly TEST-ONLY
    # issuer anchor and records its own hash-linked event before our write.
    # It is not a native Root signer or protected authorization. Allow exactly
    # that pre-existing event plus the one S11 activation, nothing else.
    need(len(events)==2 and [x[1] for x in events]==[
         "TARGET_TEST_ANCHOR_ENROLLED",EVENT],
         "S11_DISPOSABLE_SCOPE_UNEXPECTED_HISTORY")
    need(anchors==[("TEST_ONLY_ROOT_LOCAL_ISSUER_001","TEST_ONLY_NOT_NATIVE","ACTIVE")],
         "S11_UNEXPECTED_ISSUER_ANCHOR_OR_NATIVE_CUSTODY")
    return {
        "schema":SCHEMA,
        "status":"PASS_OWNER_LOCAL_R155_SAME_STORE_COLD_CUSTODY",
        "root_owner":"ORIGINAL_ROOT_M001",
        "activation_id":IDENTITY,
        "source_sha256":expected["source_sha256"],
        "result_digest":expected["result_digest"],
        "event_count":len(events),
        "S11_activation_event_count":len(matching),
        "preexisting_test_only_anchor_event_count":1,
        "event_head_digest":prev,
        "historical_nodes":len(payload["graph"]["nodes"]),
        "historical_edges":len(payload["graph"]["edges"]),
        "work_claims_grants_receipts_learning_created":0,
        "pb_ready_work_consulted":False,
        "root_dispatchable":False,
        "native_root_accepted":False,
        "authority_effect":"NONE",
    }

def handle(consumer:Any,selected_graph:Mapping[str,Any],operation:str)->dict[str,Any]:
    need(operation in {"record","readback"},"GRAPH_OPERATION_NOT_ALLOWLISTED")
    db=_qualify_path(consumer)
    expected=activation_for(selected_graph)
    if operation=="record":
        # Only the EXACT Store instance created by the existing Root consumer
        # may execute. No source/path/issuer/grant supplied by a caller.
        store=consumer.base.runtime.store
        store.verify_chain()
        written=store.record_capability_activation(expected)
        need(written["authority_effect"]=="NONE"
             and written["native_acceptance"] is False
             and written["activation_id"]==IDENTITY,
             "ROOT_STORE_RECORDING_RESULT_UNQUALIFIED")
        out=_cold_verified(db,expected)
        return {**out,
                "operation":"record",
                "idempotent":written["idempotent"],
                "writer":"EXISTING_SINGLE_ROOT_R155_CONSUMER_OWNER_LOCAL",
                "native_root_accepted":False,"authority_effect":"NONE"}
    out=_cold_verified(db,expected)
    return {**out,"operation":"readback","writes_performed":0,
            "native_root_accepted":False,"authority_effect":"NONE"}
