"""Publish once to already-existing selected Root owner-local coordination log.

This is publicly sourced scope/result metadata, NOT secret Root/SCM/G2 IP,
bounty disclosure, a native Root issuer effect, a PB execution lease,
or authorization to run live ENS-target probes.
"""
from pathlib import Path
import hashlib,importlib.util,json,os,sys
HERE=Path(__file__).resolve().parent
WORK=HERE.parent
COORD=WORK/"ROOT_PB_ASSIMILATION_R001_20261110"
WRITER=COORD/"root_coordination_log.py"
LOG=COORD/"BRAIN_COORDINATION_LOG.jsonl"
QA=HERE/"R006_MAINNET_TAG_SIX_SOURCE_AND_BOUNDARY_COLD_ACCEPTANCE.json"
HCA=HERE/"R006_SOURCE_PINNED_HCA_BOUNDARY_TRIAGE.json"
HANDOFF=HERE/"R006_BOUNTY_SCOPE_MAINNET_HCA_FABRICA_RESEARCH_HANDOFF.md"
INTENT=HERE/"R006_EXISTING_ROOT_COORD_RESULT_INTENT.json"
RECEIPT=HERE/"R006_EXISTING_ROOT_COORD_RESULT_EFFECT_AND_CAUSAL_RECEIPT.json"
WRITER_SHA="8091761E1D8D45A4F3BF6EF45A06EC553A91623429FF4863A733CCFAFC72C274"
QA_SHA="F01E61E4243CBB47D30823B90BDCB0F8FF37C5C0A0A281BF8B831108A15F6D21"
AUDIT_SHA="EE38E29622543A7F3367D7165185EC9CD04EEDF98291AA8FFC0821A2CE2E560C"
EVENT_ID="EVENT:ROOT:BOUNTY_R006:CURRENT_SCOPE_MAINNET_HCA_SOURCE:F01E61E4243CBB47D30823B"
def sha(x):return hashlib.sha256(x).hexdigest().upper()
def need(v,reason):
    if not v:raise RuntimeError(reason)
def read(p,pin,maxbytes=240000):
    need(p.is_file() and not p.is_symlink() and
         not getattr(p,"is_junction",lambda:False)()
         and p.stat().st_nlink==1 and 0<p.stat().st_size<=maxbytes,
         "SOURCE_NOT_SAFE:"+p.name)
    b=p.read_bytes()
    need(sha(b)==pin,"EXACT_SOURCE_PIN_DRIFT:"+p.name)
    return b
def selected_writer():
    read(WRITER,WRITER_SHA)
    sp=importlib.util.spec_from_file_location("r006_original_root_coord_log",WRITER)
    need(sp and sp.loader,"ROOT_LOG_WRITER_ABSENT")
    m=importlib.util.module_from_spec(sp)
    sys.modules[sp.name]=m
    sp.loader.exec_module(m)
    need(m.DEFAULT_CANDIDATE_ROOT==COORD
         and m.LOG_NAME=="BRAIN_COORDINATION_LOG.jsonl"
         and m.LOCK_NAME=="BRAIN_COORDINATION_LOG.lock"
         and (COORD/m.LOCK_NAME).is_file(),
         "ROOT_EXISTING_WRITER_SCOPE_OR_LOCK_CHANGED")
    return m
def event(m):
    qa=json.loads(read(QA,QA_SHA))
    audit=json.loads(read(HCA,AUDIT_SHA))
    need(qa["status"]=="SOURCE_LINEAGE_QUALIFIED_NO_REAL_EVM_EXPLOIT"
         and qa["all_six_mainnet_tag_HCA_files_equal_Sepolia"] is True
         and qa["mainnet_deployed_bytecode_verified"] is False
         and qa["vulnerability_proved"] is False
         and qa["independent_false_acceptance_mutations_rejected"]==10
         and audit["source_checks_passed"]==42
         and audit["source_mutation_negative_checks_passed"]==34
         and audit["funding_and_refund_review"]["actual_token_loss_outside_grant_demonstrated"] is False
         and qa["Root_native_accepted"] is False,
         "BOUNTY_R006_COLD_ACCEPTANCE_NOT_QUALIFIED")
    need(HANDOFF.is_file() and HANDOFF.stat().st_size<18000,
         "HANDOFF_NOT_PRESENT")
    e={
      "event_id":EVENT_ID,
      "event_type":"RESULT_PUBLICATION",
      "work_id":"ROOT_WORK:BOUNTY_R006_ETHICAL_REVENUE_HCA_SCOPE",
      "source_kind":"OWNER_LOCAL_PUBLIC_ENS_SCOPE_SOURCE_AND_GUARD_TRIAGE",
      "source_ref":str(QA),
      "observed_at_utc":qa["observed_utc"],
      "checkpoint_ref":str(QA),
      "result_refs":[str(HCA),str(HANDOFF)],
      "dependency_refs":[
         "CURRENT_OFFICIAL_ENS_SCOPE_HTTP_SHA256:"+qa["program_scope_captured_SHA256"],
         "ENSCONTRACTS_V2_MAINNET_TAG_TARGET:"+qa["mainnet_tag_target_commit"],
         "ENS_APPS_MONOREPO_SOURCE:"+qa["selected_apps_monorepo_commit"]],
      "next_steps":[
        "Revenue-priority security lane: the official Nov10 ENS Immunefi scope lists apps-monorepo and contracts-v2, not old ens-app-v3. Stop using R005 app-v3 as an enumerated bounty source target.",
        "Six pinned HCA core Solidity files match exactly between Sepolia Sep15 and annotated mainnet v2-mainnet-deployment-1 tag. Historical commit/source tag alignment is not verified deployed bytecode or payout eligibility.",
        "42 source guards, 34 mutation negatives, 10 forged-evidence refusals passed. The uint256.max ERC20 allowance to Permit2 is in the repository's intentional test fixture and is not by itself a grant bypass.",
        "No attacker-controlled loss, actual EVM exploit, eligible deployed-bytecode match, bug report, bounty payment or Root native execution grant established.",
        "Next isolate a high-impact in-scope entry point with concrete attacker control and real local proof; use existing Brain Code/Ollama only through accepted bounded QA; no extra scheduler or private SCM/G2 invention disclosure."
      ],
      "baton_or_lease_state":"NONE_OWNER_LOCAL_REVIEW_COMPLETED",
      "collision_scope":["ONE_EXISTING_LOCKED_SELECTED_ROOT_COORDINATION_EVENT",
                         "NO_SELECTED_ROOT_SOURCE_EDIT",
                         "NO_PROTECTED_STORE_WRITE",
                         "NO_PRIVATE_INVENTION_CONTENT"],
      "authority_effect":"NONE",
      "control_plane_effect":"COORDINATION_ONLY",
      "summary":{
         "owner_priority":"SECURITY_BUG_BOUNTY_REVENUE_P0",
         "fresh_official_scope_versioned":True,
         "old_app_v3_removed_from_enumerated_scope":True,
         "mainnet_Sepolia_source_identical_count":6,
         "pinned_static_source_guards":42,
         "negative_guard_mutations":34,
         "forged_cold_receipt_refusals":10,
         "verified_eligible_vulnerabilities":0,
         "report_submitted":False,
         "paid_provider_calls":0,
         "live_ens_target_probes":0,
         "root_native_accepted":False}}
    m.validated_event(e)
    need(len(m.json_wire(e))<=m.MAX_EVENT_BYTES,"EVENT_BUDGET_EXCEEDED")
    return e
def verify(m,e):
    events=m.read_events(m.stable_read(LOG,m.MAX_LOG_BYTES))
    matches=[(i,v) for i,v in enumerate(events,1) if v["event_id"]==EVENT_ID]
    need(len(matches)==1 and matches[0][1]==e,
         "ROOT_SHARED_EVENT_ABSENT_DUPLICATE_OR_CHANGED")
    ordinal,_=matches[0]
    receipt_path=COORD/"receipts"/("R002_EVENT_"+m.sha(EVENT_ID.encode())[:32]+".json")
    raw=m.stable_read(receipt_path,8192)
    v=json.loads(raw,object_pairs_hook=m.unique)
    prefix=b"".join(m.json_wire(item) for item in events[:ordinal])
    need(v.get("event_id")==EVENT_ID and
         v.get("event_ordinal")==ordinal and
         v.get("event_sha256")==m.sha(m.json_wire(e)) and
         v.get("source_log_sha256_at_commit")==m.sha(prefix) and
         v.get("root_native_accepted") is False and
         v.get("authority_effect")=="NONE",
         "EVENT_CAUSAL_RECEIPT_NOT_VERIFIED")
    return ordinal,len(events),m.sha(raw)
def write(p,b):
    need(not p.exists(),"ONE_SHOT_EFFECT_EXISTS")
    with p.open("xb") as f:
        f.write(b);f.flush();os.fsync(f.fileno())
    need(p.read_bytes()==b,"OUTPUT_COLD_READBACK_FAILURE")
def main():
    need(sys.argv[1:] in (["publish"],["verify"]),"ONLY_PUBLISH_OR_VERIFY")
    m=selected_writer();e=event(m)
    if sys.argv[1]=="publish":
        need(not INTENT.exists() and not RECEIPT.exists(),
             "R006_ALREADY_PUBLISHED")
        old=m.read_events(m.stable_read(LOG,m.MAX_LOG_BYTES))
        need(all(v["event_id"]!=EVENT_ID for v in old),
             "R006_EXISTING_EVENT_NO_REPUBLISH")
        write(INTENT,m.json_wire(e))
        result=m.append_event(e,COORD)
        need(result["status"]=="APPENDED_EVENT"
             and result["authority_effect"]=="NONE"
             and result["root_native_acceptance"] is False,
             "EXISTING_SOURCE_OWNER_RESULT_NOT_ACCEPTED")
        i,n,proof=verify(m,e)
        data={
          "schema":"BG_ROOT_R006_EXISTING_OWNER_LOCAL_COORDINATOR_PUBLISH_V1",
          "status":"PASS_R006_ONCE_IN_ORIGINAL_ROOT_LOCAL_LOG",
          "event_id":EVENT_ID,
          "event_ordinal":i,
          "events_at_readback":n,
          "event_causal_receipt_sha256":proof,
          "source_QA_sha256":QA_SHA,
          "original_writer_sha256":WRITER_SHA,
          "native_root_accepted":False,
          "protected_store_effects":0,
          "bounty_report_submitted":False,
          "authority_effect":"NONE"}
        wire=(json.dumps(data,sort_keys=True,indent=2)+"\n").encode()
        write(RECEIPT,wire)
        print(json.dumps({"status":data["status"],"ordinal":i,
             "causal_receipt_sha256":proof,
             "owner_local_effect_sha256":sha(wire)},sort_keys=True))
    else:
        need(m.stable_read(INTENT,m.MAX_EVENT_BYTES)==m.json_wire(e),
             "PUB_EVENT_INTENT_CHANGED")
        data=json.loads(RECEIPT.read_bytes(),object_pairs_hook=m.unique)
        i,n,proof=verify(m,e)
        need(i==data["event_ordinal"] and
             proof==data["event_causal_receipt_sha256"],
             "EXISTING_LOG_EVENT_COLD_VERIFY_FAILED")
        print(json.dumps({"status":"PASS_R006_EXISTING_ROOT_EVENT_CAUSAL_COLD",
               "ordinal":i,"event_count_now":n,
               "causal_receipt_sha256":proof,
               "original_effect_sha256":sha(RECEIPT.read_bytes()),
               "root_native_accepted":False},sort_keys=True))
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("HOLD_R006:"+type(e).__name__+":"+str(e)[:280],file=sys.stderr)
        raise SystemExit(2)
