"""R012 opt-in additive retention-policy read via the EXISTING Root-facing
R010 JSON-RPC process. No new daemon, listener, scheduler or effect path.
The R012 evaluation accepts caller-provided claims ONLY as tentative, not
independent observations and never an authorization for physical deletion.
Actual qualified effects remain at original R004/M060 effect side.
"""
from __future__ import annotations
import hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
from typing import Any,Mapping
ROOT=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
SELECTED=ROOT/"ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105"
SRC=SELECTED/"src"
STAGE=ROOT/"ROOT_M001_R030_TYPED_ARTIFACT_RECLAMATION_20261121_B7T9"
MODULE="root_m001_l0_retention_facing_extension_r012.py"
if str(SRC) not in sys.path:sys.path.insert(0,str(SRC))
import root_facing_consumer_adapter as base
import root_m001_l0_root_facing_extension_r009 as r009
import root_m001_l0_graph_facing_extension_r010 as r010
POLICY=SRC/"root_m001_l0_artifact_retention_policy_r011.py"
POLICY_SHA="C0E810762A2FECA9B480A2FAAD25D3F5CFAA963569BFD8FC629ABE9DCCCD63F5"
R010=SRC/"root_m001_l0_graph_facing_extension_r010.py"
R010_SHA="3B40E3E630EC625E7475B56F001CF8106DF99A2C18AFBD0CD2E0510D15234AC4"
METHOD="root_local_l0_retention_policy"
SCHEMA="BG_ORIGINAL_ROOT_M001_R012_ROOT_FACING_TYPED_RETENTION_READ_V1"
def need(cond,why):
    if not cond:raise base.ConsumerRefused("R012_"+why)
def sha(b):return hashlib.sha256(b).hexdigest().upper()
def stable(p,digest=None):
    need(p.is_file() and not p.is_symlink() and p.stat().st_nlink==1,
         "SOURCE_NOT_SINGLE_PHYSICAL")
    before=p.stat();raw=p.read_bytes();after=p.stat()
    need(before.st_size==after.st_size==len(raw)
         and before.st_mtime_ns==after.st_mtime_ns,"SOURCE_CHANGED_DURING_READ")
    if digest:need(sha(raw)==digest,"SOURCE_HASH_MISMATCH")
    return raw
def git_blob(rel):
    p=subprocess.run(["git","-C",str(SELECTED),"show","HEAD:"+rel],
        capture_output=True,stdin=subprocess.DEVNULL,timeout=25)
    need(p.returncode==0,"SELECTED_GIT_BLOB_NOT_PRESENT")
    return p.stdout
def checked_sources():
    head,class010=r010.exact_source_cohort()
    need(stable(R010,R010_SHA)==git_blob("src/"+R010.name),
         "R010_ORIGINAL_SOURCE_CHANGED")
    need(stable(POLICY,POLICY_SHA)==git_blob("src/"+POLICY.name),
         "POLICY_NOT_SELECTED_GIT_SOURCE")
    self_file=Path(__file__).resolve()
    need(self_file in (STAGE/MODULE,SRC/MODULE),"UNQUALIFIED_R012_MODULE_PATH")
    own=stable(self_file)
    if self_file==SRC/MODULE:
        need(git_blob("src/"+MODULE)==own,"R012_SELECTED_SOURCE_BLOB_DRIFT")
        self_state="SELECTED_GIT_SOURCE_ON_DEMAND"
    else:self_state="STAGED_OWNER_LOCAL_CANDIDATE"
    later,_=r010.exact_source_cohort()
    need(head==later,"SELECTED_SOURCE_GENERATION_MOVED")
    return head,self_state
def import_policy():
    spec=importlib.util.spec_from_file_location("root_original_m001_selected_retention_r011",POLICY)
    need(spec is not None and spec.loader is not None,"POLICY_IMPORT_NOT_AVAILABLE")
    mod=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
    need(mod.SCHEMA=="BG_ORIGINAL_ROOT_M001_R030_TYPED_RECLAIM_POLICY_V1",
         "POLICY_SCHEMA_CHANGED")
    return mod
class ExistingRootFacingRetentionR012(r010.ExistingRootFacingGraphR010):
    """Add one read-only method atop the incumbent R010 34-method Root session."""
    def handle(self,request:Mapping[str,Any])->dict[str,Any]|None:
        if not isinstance(request,Mapping):return super().handle(request)
        method=request.get("method")
        if method=="initialize":
            head,state=checked_sources()
            result=super().handle(request)
            need(len(result["methods"])==34 and len(set(result["methods"]))==34
                 and r009.METHOD in result["methods"]
                 and r010.METHOD in result["methods"]
                 and METHOD not in result["methods"]
                 and result["root_native_acceptance"] is False
                 and result["selected_live_runtime"] is False,
                 "INCUMBENT_R010_METHOD_CONTRACT_CHANGED")
            result["methods"]=[*result["methods"],METHOD]
            result["selected_retention_policy_source_sha256"]=POLICY_SHA
            result["R012_classification"]=state
            result["retention_policy_opt_in_read_only"]=True
            result["source_root_generation"]=head
            return result
        if method!=METHOD:return super().handle(request)
        params=request.get("params") or {}
        need(isinstance(params,Mapping),"PARAMS_NOT_OBJECT")
        self._auth(params)
        base.mission_admission()
        need(params.get("operation") in ("describe","evaluate"),
             "ONLY_DESCRIBE_OR_PURE_EVALUATE_ALLOWED")
        op=params["operation"]
        expected={"session_token","operation"} if op=="describe" else {
              "session_token","operation","artifact_document","claimed_observation"}
        need(set(params)==expected,"EXACT_INPUT_FIELDS_REQUIRED")
        head,state=checked_sources()
        policy=import_policy()
        if op=="describe":
            return {
              "schema":SCHEMA,
              "status":"PASS_R012_SOURCE_VERIFIED_RETENTION_POLICY_DESCRIPTION",
              "selected_root_git_head":head,"current_source_class":state,
              "method":METHOD,
              "retention_policy_schema":policy.SCHEMA,
              "artifact_classes":list(policy.ALLOWED),
              "recoveries":dict(policy.MODES),
              "existing_R004_R006_M060_effect_path_unmodified":True,
              "delete_capability":False,
              "input_provenance":"NONE_DESCRIPTION_ONLY",
              "source_policy_sha256":POLICY_SHA,
              "original_R010_sha256":R010_SHA,
              "root_native_acceptance":False,"authority_effect":"NONE",
              "registered_remote_MCP_method":False}
        doc=params["artifact_document"]
        observation=params["claimed_observation"]
        # Source-qualified pure checking is not independently verified input.
        # Honest classification: no effect/physical deletion is authorized.
        try:
            evaluation=policy.check(doc,observation)
        except policy.Refused as e:
            raise base.ConsumerRefused("R012_PURE_POLICY_REFUSED:"+str(e)) from e
        head2,state2=checked_sources()
        need(head2==head and state2==state,"SOURCE_GENERATION_MOVED_DURING_EVALUATE")
        return {
            "schema":SCHEMA,
            "status":"PASS_R012_TENTATIVE_PURE_POLICY_EVALUATION_UNTRUSTED_INPUT",
            "selected_root_git_head":head,"current_source_class":state,
            "source_policy_sha256":POLICY_SHA,
            "input_provenance":"CALLER_SUPPLIED_NOT_INDEPENDENTLY_VERIFIED",
            "pure_policy_result":evaluation,
            "actual_R004_M060_ACK_ALREADY_VERIFIED":False,
            "delete_capability":False,
            "native_root_accepted":False,"root_native_acceptance":False,
            "registered_remote_MCP_method":False,
            "authority_effect":"NONE"}
def main():
    # One incumbent JSON-RPC stdin/stdout, no second service.
    base.RootFacingConsumer=ExistingRootFacingRetentionR012
    return base.main()
if __name__=="__main__":
    raise SystemExit(main())
