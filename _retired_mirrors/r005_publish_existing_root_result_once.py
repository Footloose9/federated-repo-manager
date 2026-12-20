"""R005 single review-only worker result to existing Original Root coordination log.
Shares no private IP, no exploit details, no secrets, and confers no Root/PB
authority or actual bounty submission. Reuses the existing locked append API.
"""
from __future__ import annotations
from pathlib import Path
import hashlib,importlib.util,json,os,sys
HERE=Path(__file__).resolve().parent
WORK=HERE.parent
COORD=WORK/"ROOT_PB_ASSIMILATION_R001_20261110"
WRITER=COORD/"root_coordination_log.py"
LOG=COORD/"BRAIN_COORDINATION_LOG.jsonl"
QA=HERE/"R005_FINAL_OWNER_LOCAL_REVENUE_WORKER_COLD_CHECKPOINT.json"
SCANNER=HERE/"R005_PUBLIC_SOURCE_TRANSACTION_SECURITY_LEADS.json"
EFFECT=HERE/"R005_ORIGINAL_ROOT_LOCAL_BOUNTY_RESULT_PUBLICATION.json"
INTENT=HERE/"R005_ORIGINAL_ROOT_LOCAL_BOUNTY_RESULT_INTENT.json"
PIN_API="8091761E1D8D45A4F3BF6EF45A06EC553A91623429FF4863A733CCFAFC72C274"
PIN_QA="659629DF5F7264F07B83879F9E22F4B029FA4DBE542DCEA3CE50A0C4CF026C4F"
PIN_SCAN="E327596F9FD0352F415F300D20C11000DB7D4DC5EE4B643A2F2876860611BCCC"
ID="EVENT:ROOT:BOUNTY_R005:LOCAL_AUTOMATED_SOURCE_REVIEW:659629DF5F7264F07B"
def sha(x):return hashlib.sha256(x).hexdigest().upper()
def need(x,reason):
    if not x:raise RuntimeError(reason)
def read_file(p,pin):
    need(p.is_file() and not p.is_symlink() and
         p.stat().st_nlink==1 and 0<p.stat().st_size<120000,
         "PINNED_FILE_NOT_REGULAR")
    x=p.read_bytes()
    need(sha(x)==pin,"PINNED_SOURCE_DRIFT:"+p.name)
    return x
def writer():
    read_file(WRITER,PIN_API)
    spec=importlib.util.spec_from_file_location("r005_existing_original_root_log_writer",WRITER)
    need(spec and spec.loader,"ORIGINAL_WRITER_IMPORT")
    m=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=m
    spec.loader.exec_module(m)
    need(m.DEFAULT_CANDIDATE_ROOT==COORD
         and m.LOG_NAME=="BRAIN_COORDINATION_LOG.jsonl"
         and m.LOCK_NAME=="BRAIN_COORDINATION_LOG.lock"
         and (COORD/m.LOCK_NAME).is_file(),
         "ROOT_EXISTING_LOG_LOCK_OR_SCOPE_MOVED")
    return m
def event(m):
    q=json.loads(read_file(QA,PIN_QA))
    s=json.loads(read_file(SCANNER,PIN_SCAN))
    need(q["status"]==
         "PASS_REAL_LOCAL_DETERMINISTIC_SCAN_AND_3B_INFERENCE_NO_PAYABLE_BUG"
         and q["confirmed_vulnerabilities"]==0
         and q["paid_model_calls"]==0
         and q["program_report_ready"] is False
         and q["Root_native_accepted"] is False
         and s["git_commit"]==q["git_source_commit"]
         and s["candidate_count"]==12,
         "BOUNTY_R005_REVIEW_NOT_COLD_VERIFIED")
    obj={
      "event_id":ID,
      "event_type":"RESULT_PUBLICATION",
      "work_id":"ROOT_WORK:BOUNTY_R005_ENS_APP_V3_OWNER_LOCAL",
      "source_kind":"OWNER_LOCAL_OFFLINE_ETHICAL_SECURITY_RESEARCH_UNVERIFIED",
      "source_ref":str(QA),
      "observed_at_utc":q["utc"],
      "checkpoint_ref":str(QA),
      "result_refs":[str(SCANNER)],
      "dependency_refs":["SOURCE_PUBLIC_ENS_APP_V3_COMMIT:"+q["git_source_commit"],
                         "R005_COLD_CHECKPOINT_SHA256:"+PIN_QA],
      "next_steps":[
        "Owner priority remains ethical bug-bounty revenue. R005 screened public ENS manager application source offline. Twelve static review leads but zero proved vulnerabilities; do not submit generic scanner or model output.",
        "A locally completed llama3.2:3b turn returned NO_CONCRETE_LEAD; Qwen3:4b exceeded the 165-second bounded timeout. Independent checks preserved one incorrect LLM source citation.",
        "Continue through existing non-colliding security worker lane with an impact-first target, one source-bound hypothesis and disposable in-scope local PoC. Recheck program scope, eligible deployed version and duplicate reports before any disclosure.",
        "Reuse existing Brain Code and local Ollama only when qualified. No new scheduler, PB Hive, native work grant, API spending, target probes, G2 secrets or private invention disclosure."
      ],
      "baton_or_lease_state":"NONE_OWNER_LOCAL_COMPLETED_REVIEW_ONLY",
      "collision_scope":["EXISTING_ROOT_SINGLE_LOCKED_RESULT_EVENT_ONLY",
                        "PRIVATE_ROOT_AND_SCM_IP_SOURCE_EXCLUDED",
                        "R005_PUBLIC_REPO_READONLY",
                        "NO_ROOT_PROTECTED_EFFECT"],
      "authority_effect":"NONE",
      "control_plane_effect":"COORDINATION_ONLY",
      "summary":{
        "priority":"SECURITY_BUG_BOUNTY_REVENUE_TOP_PRIORITY",
        "source_files_scanned":606,
        "static_leads_unverified":12,
        "Qwen_turn_completed":False,
        "Llama3_turn_completed":True,
        "Llama3_quote_mismatch":1,
        "validated_eligible_bounty":False,
        "external_target_testing":False,
        "paid_provider_calls":0,
        "native_root_accepted":False}}
    m.validated_event(obj)
    need(len(m.json_wire(obj))<=m.MAX_EVENT_BYTES,
         "R005_EVENT_EXCEEDS_LOG_BUDGET")
    return obj
def verify(m,obj):
    all_events=m.read_events(m.stable_read(LOG,m.MAX_LOG_BYTES))
    hits=[(i,x) for i,x in enumerate(all_events,1) if x["event_id"]==ID]
    need(len(hits)==1 and hits[0][1]==obj,
         "R005_EVENT_NOT_EXACTLY_ONCE")
    i,_=hits[0]
    receipt_path=COORD/"receipts"/("R002_EVENT_"+m.sha(ID.encode())[:32]+".json")
    raw=m.stable_read(receipt_path,8192)
    receipt=json.loads(raw,object_pairs_hook=m.unique)
    prefix=b"".join(m.json_wire(x) for x in all_events[:i])
    need(receipt["event_id"]==ID
         and receipt["event_ordinal"]==i
         and receipt["event_sha256"]==m.sha(m.json_wire(obj))
         and receipt["source_log_sha256_at_commit"]==m.sha(prefix)
         and receipt["root_native_accepted"] is False
         and receipt["authority_effect"]=="NONE",
         "R005_EVENT_CAUSAL_RECEIPT_NOT_QUALIFIED")
    return i,len(all_events),m.sha(raw)
def write(p,x):
    need(not p.exists(),"R005_ALREADY_PUBLISHED")
    with p.open("xb") as f:f.write(x);f.flush();os.fsync(f.fileno())
    need(p.read_bytes()==x,"R005_LOCAL_RECEIPT_READBACK")
def main():
    need(sys.argv[1:] in (["publish"],["verify"]),"MODE")
    m=writer();obj=event(m)
    if sys.argv[1]=="publish":
        need(not INTENT.exists() and not EFFECT.exists(),
             "R005_ALREADY_DONE_USE_VERIFY")
        log=m.read_events(m.stable_read(LOG,m.MAX_LOG_BYTES))
        need(not any(x["event_id"]==ID for x in log),
             "R005_EVENT_ALREADY_SHARED")
        write(INTENT,m.json_wire(obj))
        reply=m.append_event(obj,COORD)
        need(reply["status"]=="APPENDED_EVENT"
             and reply["root_native_acceptance"] is False
             and reply["authority_effect"]=="NONE",
             "R005_ORIGINAL_WRITER_REFUSED")
        ordinal,count,hash_receipt=verify(m,obj)
        data={
          "schema":"BG_ROOT_R005_SOURCE_CLOSED_ETHICAL_SECURITY_REVIEW_EVENT_V1",
          "status":"PASS_ONE_OWNER_LOCAL_BOUNTY_WORKER_RESULT_PUBLISHED",
          "event_id":ID,"ordinal":ordinal,"event_count":count,
          "original_event_causal_receipt_sha256":hash_receipt,
          "R005_worker_result_sha256":PIN_QA,
          "Root_native_accepted":False,"authority_effect":"NONE",
          "bug_report_submitted":False}
        raw=(json.dumps(data,sort_keys=True,indent=2)+"\n").encode()
        write(EFFECT,raw)
        print(json.dumps({"status":data["status"],
           "ordinal":ordinal,"causal_sha256":hash_receipt,
           "local_receipt_sha256":sha(raw)},sort_keys=True))
    else:
        need(m.stable_read(INTENT,m.MAX_EVENT_BYTES)==m.json_wire(obj),
             "R005_EVENT_INTENT_MOVED")
        p=json.loads(EFFECT.read_bytes())
        ordinal,count,hash_receipt=verify(m,obj)
        need(ordinal==p["ordinal"] and
             hash_receipt==p["original_event_causal_receipt_sha256"],
             "R005_IMMUTABLE_ROOT_LOG_EFFECT_CHANGED")
        print(json.dumps({"status":"PASS_R005_ORIGINAL_ROOT_LOCAL_COLD_EVENT",
         "ordinal":ordinal,"current_events":count,
         "causal_sha256":hash_receipt,
         "effect_sha256":sha(EFFECT.read_bytes()),
         "native_root_accepted":False},sort_keys=True))
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("HOLD_R005:"+type(e).__name__+":"+str(e)[:300],file=sys.stderr)
        raise SystemExit(2)
