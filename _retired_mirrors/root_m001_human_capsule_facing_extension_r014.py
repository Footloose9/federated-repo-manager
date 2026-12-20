"""R014: one owner-local Human Principal/hardware/Root semantic Stitch read
on EXISTING selected R012 Root-facing session, without a new backend or signer.

Read only. Original R001 semantic IDs and R013 current source QA are reused.
Not the live remote R043 MCP tool surface, native actor or protected Root Store.
"""
from __future__ import annotations
import hashlib,json,os,subprocess,sys
from pathlib import Path
from typing import Any,Mapping

W=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
ROOT=W/"ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105"
SRC=ROOT/"src"
STAGE=W/"ROOT_M001_R014_SELECTED_HUMAN_CAPSULE_ROOT_FACING_20261121_M8V4"
FILE="root_m001_human_capsule_facing_extension_r014.py"
if str(SRC) not in sys.path:sys.path.insert(0,str(SRC))
import root_facing_consumer_adapter as base
import root_m001_l0_retention_facing_extension_r012 as r012
import root_m001_l0_graph_facing_extension_r010 as r010

METHOD="root_local_human_hardware_capsule_read"
SCHEMA="BG_ORIGINAL_ROOT_M001_R014_EXISTING_SESSION_HUMAN_HARDWARE_STITCH_V1"
R012=SRC/"root_m001_l0_retention_facing_extension_r012.py"
R012_SHA="272BEC76DECB6E4EE91CD7608637F9D63B6ECC540821182F769080A2E7DCA694"
AUD=W/"ROOT_M001_R013_HUMAN_DEVICE_CAPSULE_STITCH_EXISTING_R010_20261121_B8J3"
R013= AUD/"r013_existing_r001_stitch_human_capsule_r006_derived.py"
R013_SHA="3B9A8593C7998CD85C615871E321F0981E83FE631D6A973AB716D2C6615F9855"
CAPSULE=AUD/"R013_HUMAN_HARDWARE_CURRENT_SELECTED_R006_SOURCE_QUALIFIED_STITCHES.json"
CAPSULE_SHA="44C5B6248C302A9A84BA5F0AE28DC072A9488090C886752290D2B498F940F410"
NEG=AUD/"R013_INDEPENDENT_CAPSULE_NEGATIVE_QA.json"
NEG_SHA="968495C5EA9BEA9B16D8E74BD4622036160DEA3A822D6E830097646458FFC58E"
LEDGER=ROOT/"L0_OWNER_LOCAL_STATE"/"m060-owner-local-ack.json"
def refuse(ok:bool,why:str)->None:
    if not ok:raise base.ConsumerRefused("R014_"+why)
def sha(x:bytes)->str:return hashlib.sha256(x).hexdigest().upper()
def physical(path:Path,expected:str|None=None)->bytes:
    refuse(path.is_file() and not path.is_symlink() and
           not getattr(path,"is_junction",lambda:False)()
           and path.stat().st_nlink==1,"SOURCE_NOT_PHYSICAL:"+path.name)
    a=path.stat();raw=path.read_bytes();b=path.stat()
    refuse(len(raw)==a.st_size==b.st_size and
           a.st_mtime_ns==b.st_mtime_ns,"SOURCE_CHANGED_DURING_READ:"+path.name)
    if expected:refuse(sha(raw)==expected,"SOURCE_HASH_DRIFT:"+path.name)
    return raw
def strict(raw:bytes)->Any:
    def unique(items):
        result={}
        for k,v in items:
            refuse(k not in result,"DUPLICATE_SOURCE_JSON:"+k)
            result[k]=v
        return result
    def nonfinite(v):raise base.ConsumerRefused("R014_NONFINITE_SOURCE_JSON:"+v)
    return json.loads(raw,object_pairs_hook=unique,parse_constant=nonfinite)
def git_blob(rel:str)->bytes:
    p=subprocess.run(["git","-C",str(ROOT),"show","HEAD:"+rel],
        stdin=subprocess.DEVNULL,capture_output=True,timeout=28)
    refuse(p.returncode==0,"SELECTED_GIT_BLOB_UNAVAILABLE:"+rel)
    return p.stdout
def selected_sources()->tuple[str,str]:
    refuse(os.name=="nt" and sys.flags.isolated and sys.dont_write_bytecode,
           "WIN32_ISOLATED_OWNER_LOCAL_ONLY")
    head,state=r012.checked_sources()
    original=physical(R012,R012_SHA)
    refuse(git_blob("src/"+R012.name)==original,
           "INCUMBENT_R012_BLOB_CHANGED")
    physical(R013,R013_SHA);physical(CAPSULE,CAPSULE_SHA);physical(NEG,NEG_SHA)
    own=Path(__file__).resolve()
    refuse(own==STAGE/FILE or own==SRC/FILE,"R014_NOT_IN_EXACT_SOURCE_SCOPE")
    code=physical(own)
    if own==SRC/FILE:
        refuse(git_blob("src/"+FILE)==code,"R014_SELECTED_GIT_BLOB_CHANGED")
        source_state="SELECTED_GIT_SOURCE_ON_DEMAND"
    else:
        source_state="OWNER_LOCAL_STAGED_SOURCE_NOT_SELECTED"
    later,_=r012.checked_sources()
    refuse(later==head,"ROOT_SOURCE_CHANGED_DURING_CAPSULE_READ")
    return head,source_state
def capsule_current(head:str)->dict[str,Any]:
    before=sha(physical(LEDGER))
    previous=strict(physical(CAPSULE,CAPSULE_SHA))
    refuse(previous.get("status")==
       "PASS_R013_HUMAN_HARDWARE_CAPSULE_CURRENT_SELECTED_R006_STITCH_REJOIN"
       and previous.get("root_native_accepted") is False
       and previous.get("new_original_hyperedges_published")==0
       and previous.get("capsule_stitch_count")==11
       and len(previous.get("capsule_semantic_stitches",[]))==11,
       "ORIGINAL_ELEVEN_SEMANTIC_STITCH_RECEIPT_NOT_QUALIFIED")
    # R013 reruns the already selected R006/R015/R200 source consumer and
    # original R001 semantic Stitch formula, never the raw 11 cached IDs alone.
    cmd=[sys.executable,"-I","-B",str(R013),"inspect"]
    p=subprocess.run(cmd,capture_output=True,stdin=subprocess.DEVNULL,timeout=175)
    refuse(p.returncode==0 and not p.stderr and 0<len(p.stdout)<=14000,
           "CURRENT_R013_SOURCE_INSPECTION_HOLD")
    view=strict(p.stdout)
    refuse(view.get("status")==
       "PASS_R013_HUMAN_HARDWARE_CAPSULE_CURRENT_SELECTED_R006_STITCH_REJOIN"
       and view.get("root_native_accepted") is False
       and view.get("capsule_stitches")==11
       and view.get("source_selected_head")==head,
       "CURRENT_CAPSULE_READ_OR_HEAD_NOT_SOURCE_CURRENT")
    # Existing selected R010 read-only summary qualifies the SAME exact
    # original journal, source generation, local M060 ACK and graph counts.
    current=r010.read_selected_graph("summary",head)
    refuse(current.get("selected_root_git_head")==head
       and current.get("root_native_accepted") is False
       and current.get("L0_native_accepted") is False
       and current.get("authority_effect")=="NONE"
       and current.get("external_local_work_count")==view["local_work_count"]
       and current.get("external_local_librarian_ACK_count")==view["local_work_count"]
       and current.get("external_local_ledger_sha256")==before
       and current.get("external_local_pending_work_count")==0,
       "CURRENT_R010_AND_R013_SOURCE_COHORT_MISMATCH")
    ids=[x["semantic_stitch_id"] for x in previous["capsule_semantic_stitches"]]
    refuse(len(set(ids))==11 and
       all(x.get("original_canonical_hyperedge_id") is None
           and x.get("root_native_accepted") is False
           and x.get("verified_owner_device_control") is False
           and x.get("independent_device_actor_attestation") is False
           for x in previous["capsule_semantic_stitches"]),
       "STITCHS_FABRICATED_AS_NATIVE_EDGES")
    refuse(sha(physical(LEDGER))==before,
           "CURRENT_SELECTED_LEDGER_MOVED_DURING_STITCH_READ")
    return {
      "schema":"BG_ORIGINAL_ROOT_M001_R014_CURRENT_HUMAN_CAPSULE_DERIVED_VIEW_V1",
      "status":"PASS_R014_CURRENT_SELECTED_R001_CAPSULE_SEMANTIC_STITCHS",
      "selected_root_git_head":head,
      "current_R006_l0_work_count":current["external_local_work_count"],
      "current_R006_l0_event_count":current["external_local_real_SQLite_events"],
      "current_R006_m060_ack_count":current["external_local_librarian_ACK_count"],
      "original_R200_events":current["R200_selected_original_events"],
      "R200_receipt_qualified_events":current["R200_receipt_qualified_events"],
      "current_R006_graph_counts":current["derived_graph_counts"],
      "original_R015_graph_counts":current["original_R015_graph_counts"],
      "current_R013_live_android_PnP_observation":view["current_android_PnP"],
      "original_R001_capsule_semantic_stitches":previous["capsule_semantic_stitches"],
      "existing_current_evidence_state":"SOURCE_REQUALIFIED_R013_OVER_R010_AND_ORIGINAL_R001_STITCHS",
      "source_current_selected_l0_m060_ledger_sha256":before,
      "source_R013_original_11_ID_historical_receipt_sha256":CAPSULE_SHA,
      "source_R013_current_reader_sha256":R013_SHA,
      "source_R012_original_incumbent_sha256":R012_SHA,
      "original_root_governance_declared_not_crypto_signing":True,
      "principal_device_actor_identity_verified":False,
      "existing_R015_R200_source_mutated":False,
      "new_canonical_hyperedges_published":0,
      "new_scheduler_or_listener":False,
      "registered_remote_R043_MCP":False,
      "root_native_acceptance":False,"authority_effect":"NONE"}
class ExistingRootFacingCapsuleR014(r012.ExistingRootFacingRetentionR012):
    """One new *read-only* method after 35 existing methods; same session."""
    def handle(self,request:Mapping[str,Any])->dict[str,Any]|None:
        if not isinstance(request,Mapping):return super().handle(request)
        method=request.get("method")
        if method=="initialize":
            head,source_state=selected_sources()
            original=super().handle(request)
            refuse(len(original["methods"])==len(set(original["methods"]))==35
                   and original["methods"][-1]==r012.METHOD
                   and r010.METHOD in original["methods"]
                   and METHOD not in original["methods"]
                   and original["root_native_acceptance"] is False
                   and original["selected_live_runtime"] is False,
                   "INCUMBENT_35_METHOD_ROOT_FACING_CHANGED")
            original["methods"]=[*original["methods"],METHOD]
            original["R014_capsule_source_classification"]=source_state
            original["R014_capsule_exact_source_sha256"]=R013_SHA
            original["R014_opt_in_read_only"]=True
            original["source_root_generation"]=head
            return original
        if method!=METHOD:return super().handle(request)
        params=request.get("params") or {}
        refuse(isinstance(params,Mapping),"PARAMETERS_MUST_BE_OBJECT")
        self._auth(params)
        base.mission_admission()
        refuse(set(params)=={"session_token","view"},
               "EXACT_SESSION_AND_VIEW_REQUIRED")
        mode=params.get("view")
        refuse(type(mode) is str and mode in ("summary","capsule"),
               "CAPSULE_VIEW_NOT_ALLOWED")
        head,state=selected_sources()
        current=capsule_current(head)
        later,state2=selected_sources()
        refuse(head==later and state==state2,
               "CURRENT_GIT_SOURCE_MOVED_DURING_CAPSULE_READ")
        if mode=="summary":
            current={k:v for k,v in current.items()
                     if k!="original_R001_capsule_semantic_stitches"}
            current["capsule_stitch_count"]=11
        return {
          "schema":SCHEMA,
          "status":"PASS_R014_EXISTING_ROOT_FACING_HUMAN_CAPSULE_"+mode.upper(),
          "source_root_git_head":head,
          "source_classification":state,
          "current_opt_in_method_count":36,
          "method":METHOD,
          "read_only":True,
          "existing_root_m001_source_qualified_capsule":current,
          "registered_remote_R043_MCP":False,
          "new_graph_engine":False,"root_native_acceptance":False,
          "authority_effect":"NONE"}
def main()->int:
    base.RootFacingConsumer=ExistingRootFacingCapsuleR014
    return base.main()
if __name__=="__main__":
    raise SystemExit(main())
