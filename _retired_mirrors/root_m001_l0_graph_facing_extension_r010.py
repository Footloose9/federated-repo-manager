"""R010 — opt-in R015/R200/L0 graph read on EXISTING Root-facing JSON-RPC.

Add exactly one read-only method to the R009 existing session-gated consumer.
No second server, scheduler, graph writer, Root issuer, work registrar, worker,
MCP registration or unqualified Root protected effect.

When this exact file is Git-selected at src/, it requires exact HEAD blob
equality. In the existing R006 evidence workspace it runs as an explicit
owner-local staging candidate, never claims selected R010 deployment.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping

WORK=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
SELECTED=WORK/"ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105"
SRC=SELECTED/"src"
STAGING=WORK/"ROOT_M001_SELECTED_R015_R200_L0_CONSUMER_R006_20261121_H7N4"
FILE="root_m001_l0_graph_facing_extension_r010.py"
if str(SRC) not in sys.path:
    sys.path.insert(0,str(SRC))
import root_facing_consumer_adapter as base
import root_m001_l0_root_facing_extension_r009 as r009

METHOD="root_local_l0_graph_read"
R009_METHOD=r009.METHOD
GRAPH=SRC/"root_m001_r015_r200_l0_readmodel_r006.py"
GRAPH_SHA="7DA0EFA8DCEE4277CFF3594BB71B1E2F2FCD163CF791646358D80AB6ED534F7A"
R009=SRC/"root_m001_l0_root_facing_extension_r009.py"
R009_SHA="24F6DC01C5F01F57A5B0DDD250EACFE0C68E2441C35EC0FCDED801FB097998CE"
SCHEMA="BG_ORIGINAL_ROOT_M001_R010_EXISTING_ROOT_FACING_L0_GRAPH_V1"
READ_SCHEMA="BG_ORIGINAL_ROOT_M001_R006_R015_R200_L0_SELECTED_VIEW_V1"

def require(ok:bool,message:str)->None:
    if not ok:
        raise base.ConsumerRefused("R010_"+message)

def sha(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest().upper()

def stable(path:Path,digest:str|None=None)->bytes:
    require(path.is_file() and not path.is_symlink()
            and not getattr(path,"is_junction",lambda:False)()
            and path.stat().st_nlink==1,
            "SOURCE_NOT_SINGLE_REGULAR:"+path.name)
    before=path.stat()
    raw=path.read_bytes()
    after=path.stat()
    require(before.st_size==after.st_size==len(raw)
            and before.st_mtime_ns==after.st_mtime_ns,
            "SOURCE_CHANGED_DURING_READ:"+path.name)
    if digest is not None:
        require(sha(raw)==digest,"SOURCE_HASH_MOVED:"+path.name)
    return raw

def git_blob(relative:str)->bytes:
    p=subprocess.run(["git","-C",str(SELECTED),"show","HEAD:"+relative],
       stdin=subprocess.DEVNULL,capture_output=True,timeout=25)
    require(p.returncode==0,"SELECTED_GIT_BLOB_UNAVAILABLE:"+relative)
    return p.stdout

def exact_source_cohort()->tuple[str,str]:
    require(os.name=="nt" and sys.flags.isolated and sys.dont_write_bytecode,
            "ISOLATED_WINDOWS_SOURCE_PROCESS_REQUIRED")
    r009.selected_source()
    for name,path,digest in (
        ("root_m001_l0_root_facing_extension_r009.py",R009,R009_SHA),
        ("root_m001_r015_r200_l0_readmodel_r006.py",GRAPH,GRAPH_SHA)):
        raw=stable(path,digest)
        require(git_blob("src/"+name)==raw,
                "SELECTED_CURRENT_DEPENDENCY_BLOB_MOVED:"+name)
    root=Path(__file__).resolve()
    require(root==STAGING/FILE or root==SRC/FILE,
            "R010_SOURCE_NOT_IN_SELECTED_OR_EXACT_OWNER_LOCAL_STAGE")
    own=stable(root)
    if root==SRC/FILE:
        require(git_blob("src/"+FILE)==own,
                "R010_SELECTED_SOURCE_NOT_TRACKED_EXACT_HEAD")
        source_class="SELECTED_GIT_SOURCE_ON_DEMAND"
    else:
        source_class="OWNER_LOCAL_STAGED_SOURCE_NOT_SELECTED"
    p=subprocess.run(["git","-C",str(SELECTED),"rev-parse","HEAD"],
          stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
    require(p.returncode==0 and
            len(p.stdout.strip())==40,
            "CURRENT_SELECTED_ROOT_GIT_GENERATION_UNAVAILABLE")
    head=p.stdout.decode("ascii").strip()
    # Reinspect source cohort after Git HEAD read.
    require(stable(R009,R009_SHA)==git_blob("src/"+R009.name)
            and stable(GRAPH,GRAPH_SHA)==git_blob("src/"+GRAPH.name),
            "SOURCE_COHORT_MOVED_DURING_CURRENTNESS_READ")
    return head,source_class

def strict_json(raw:bytes)->Any:
    def pairs(rows):
        out={}
        for k,v in rows:
            require(k not in out,"JSON_DUPLICATE_PROPERTY:"+k)
            out[k]=v
        return out
    def constant(value:str):
        raise base.ConsumerRefused("R010_NONFINITE_JSON_VALUE:"+value)
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)

def read_selected_graph(mode:str,head:str)->dict[str,Any]:
    require(mode in ("summary","graph"),"READ_VIEW_NOT_ALLOWED")
    journal=WORK/"ROOT_PB_ASSIMILATION_R001_20261110"/"BRAIN_COORDINATION_LOG.jsonl"
    ledger=SELECTED/"L0_OWNER_LOCAL_STATE"/"m060-owner-local-ack.json"
    original_log=sha(stable(journal))
    original_ledger=sha(stable(ledger))
    state=WORK/"ROOT_SYNERGY_R015_EVENT_PULSE_HEARTBEAT_GRAPH_CONVERGENCE_20261110_N8F4"/"R015_CURRENT_EVENT_PULSE_GRAPH_STATE.json"
    snapshot=strict_json(stable(state))
    graph_snapshot=Path(snapshot["graph_snapshot_path"])
    input_graph_sha=sha(stable(graph_snapshot))
    # The 16x observed graph size allows growth without an arbitrary 100KB
    # output cap.  It is a bounded owner-local read, not a network push.
    output_budget=max(16*1024*1024,16*graph_snapshot.stat().st_size)
    p=subprocess.run([sys.executable,"-I","-B",str(GRAPH),
                      "--summary" if mode=="summary" else "--graph"],
           stdin=subprocess.DEVNULL,capture_output=True,timeout=140)
    require(p.returncode==0 and not p.stderr
            and 0<len(p.stdout)<=output_budget,
            "SOURCE_R006_GRAPH_READ_HOLD")
    value=strict_json(p.stdout)
    require(isinstance(value,dict),"SOURCE_R006_GRAPH_NOT_JSON_OBJECT")
    if mode=="summary":
        require(value.get("schema")==READ_SCHEMA
                and value.get("status")=="PASS_R006_SELECTED_R015_R200_L0_GRAPH_CONSUMER"
                and value.get("selected_root_git_head")==head
                and value.get("root_native_accepted") is False
                and value.get("L0_native_accepted") is False
                and value.get("authority_effect")=="NONE"
                and value.get("source_original_R015_graph_snapshot_sha256")==input_graph_sha
                and value.get("source_original_R200_log_SHA256")==original_log
                and value.get("source_selected_l0_SHA256")==r009.L0_SHA
                and value.get("external_local_librarian_ACK_count")==
                    value.get("external_local_work_count"),
                "SOURCE_R006_SUMMARY_GENERATION_OR_AUTHORITY_MISMATCH")
    else:
        facet=value.get("owner_local_noncanonical_facet")
        counts=value.get("counts")
        require(value.get("root_native_accepted") is False
                and value.get("authority_effect")=="NONE"
                and isinstance(facet,dict)
                and facet.get("schema")==READ_SCHEMA
                and facet.get("selected_root_git_head")==head
                and facet.get("native_root_accepted") is False
                and facet.get("authority_effect")=="NONE"
                and isinstance(counts,dict)
                and counts.get("nodes")==len(value.get("nodes",[]))
                and counts.get("hyperedges")==len(value.get("hyperedges",[]))
                and isinstance(value.get("original_R015_selected_counts"),dict)
                and counts["verified_result_events"]==
                    value["original_R015_selected_counts"]["verified_result_events"],
                "SOURCE_R006_GRAPH_GENERATION_OR_AUTHORITY_MISMATCH")
    require(sha(stable(journal))==original_log
            and sha(stable(ledger))==original_ledger
            and sha(stable(graph_snapshot))==input_graph_sha,
            "READ_MODEL_SOURCE_COHORT_CHANGED_DURING_USE")
    return value

class ExistingRootFacingGraphR010(r009.RootFacingExistingL0R009):
    """Additive session-gated graph mode on the actual R009 Root-facing entry."""

    def handle(self,request:Mapping[str,Any])->dict[str,Any]|None:
        if not isinstance(request,Mapping):
            return super().handle(request)
        method=request.get("method")
        if method=="initialize":
            head,source_class=exact_source_cohort()
            result=super().handle(request)
            require(len(result["methods"])==33
                    and len(set(result["methods"]))==33
                    and R009_METHOD in result["methods"]
                    and METHOD not in result["methods"]
                    and result["root_native_acceptance"] is False
                    and result["selected_live_runtime"] is False,
                    "EXISTING_R009_33_METHOD_CONTRACT_CHANGED")
            result["methods"]=[*result["methods"],METHOD]
            result["source_root_generation"]=head
            result["source_R010_classification"]=source_class
            result["opt_in_r015_r200_read_only_graph"]=True
            return result
        if method!=METHOD:
            return super().handle(request)
        params=request.get("params") or {}
        require(isinstance(params,Mapping),"METHOD_PARAMS_NOT_MAPPING")
        self._auth(params)
        base.mission_admission()
        require(set(params)=={"session_token","view"},
                "EXACT_SESSION_AND_VIEW_FIELD_SET_REQUIRED")
        mode=params.get("view")
        require(type(mode) is str and mode in ("summary","graph"),
                "GRAPH_VIEW_NOT_ALLOWLISTED")
        head,source_class=exact_source_cohort()
        projection=read_selected_graph(mode,head)
        later,classification=exact_source_cohort()
        require(later==head and classification==source_class,
                "SOURCE_HEAD_CHANGED_DURING_ROOT_FACING_GRAPH_RESPONSE")
        return {
          "schema":SCHEMA,
          "status":"PASS_R010_EXISTING_ROOT_FACING_R015_R200_L0_"+mode.upper(),
          "consumer_id":base.CONSUMER_ID,
          "original_RootFacing_method_count":32,
          "incumbent_R009_root_facing_method_count":33,
          "current_opt_in_method_count":34,
          "source_root_git_head":head,
          "source_R010_classification":source_class,
          "source_R009_SHA256":R009_SHA,
          "source_R006_SHA256":GRAPH_SHA,
          "view":mode,
          "existing_root_m001_r015_r200_l0_readmodel":projection,
          "root_native_acceptance":False,
          "authority_effect":"NONE",
          "selected_R043_MCP_tool_catalog_changed":False,
          "new_scheduler_or_graph_engine":False
        }

def main()->int:
    # Reuse exactly the existing Root-facing JSONL session, framing and
    # incumbent methods. No additional service listener or new daemon.
    base.RootFacingConsumer=ExistingRootFacingGraphR010
    return base.main()

if __name__=="__main__":
    raise SystemExit(main())
