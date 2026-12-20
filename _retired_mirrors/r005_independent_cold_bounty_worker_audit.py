"""Independent cold ledger for R005's real local deterministic + Ollama work.
Refuses money, exploit, cloud and Root acceptance claims without evidence.
"""
from pathlib import Path
from datetime import datetime,timezone
import copy,hashlib,json,os,subprocess,sys
HERE=Path(__file__).resolve().parent
REPO=HERE/"ens-app-v3"
CHECKPOINT=HERE/"R005_FINAL_OWNER_LOCAL_REVENUE_WORKER_COLD_CHECKPOINT.json"
HEAD="2a91ebca7d7d3437cd2c42a79748095e42d5ab5a"
FILES={
"scan":("R005_PUBLIC_SOURCE_TRANSACTION_SECURITY_LEADS.json",
"E327596F9FD0352F415F300D20C11000DB7D4DC5EE4B643A2F2876860611BCCC"),
"Qwen_hold":("R005_LOCAL_OLLAMA_37_SECOND_ORDER_CHECKPOINT.json",
"222D51D29C21160684FBFFCF4602FE0CB19452513CD3269DA49CE5CD6612039F"),
"Qwen_raw":("R005_LOCAL_QWEN_HYPOTHESES_UNVERIFIED.json",
"BC8D461AFB2024B3AFC996D382E5B63AF28BC20F0548416942028ACBA9C2E95D"),
"Qwen_grounding":("R005_INDEPENDENT_GROUNDING_NO_BOUNTY_PROMOTION.json",
"002AF195507029BB6F2D71031265D871EB3FAF8464DE9EC03825CD308BCB08BE"),
"Llama3_complete":("R005_LOCAL_SMALL_MODEL_WORKER_RECEIPT.json",
"09ED2B2B993B4FBF911D53407862977309362DB702E6F5DF0377BAB717E2F8E2"),
"Llama3_raw":("R005_LOCAL_SMALL_MODEL_RESPONSE_UNVERIFIED.json",
"A6AC8A653480CDC8FC6918979E4EBCEC9A5A0B5122212995C69262F8A63194A7")}
def sha(b):return hashlib.sha256(b).hexdigest().upper()
def need(v,reason):
    if not v:raise RuntimeError(reason)
def git(*args):
    p=subprocess.run(["git","-C",str(REPO),*args],capture_output=True,
        stdin=subprocess.DEVNULL,timeout=15)
    need(p.returncode==0,"PUBLIC_GIT_QUERY_REFUSED")
    return p.stdout.decode("utf-8","replace").strip()
def evidence():
    docs={}
    for key,(name,pin) in FILES.items():
        p=HERE/name
        need(p.is_file() and not p.is_symlink(),"EVIDENCE_ABSENT:"+key)
        raw=p.read_bytes()
        need(sha(raw)==pin,"EVIDENCE_DIGEST_CHANGED:"+key)
        docs[key]=json.loads(raw)
    return docs
def safe(x):
    return (x["scan"]["git_commit"]==HEAD
            and x["scan"]["status"]=="PASS_PUBLIC_SOURCE_READONLY_CANDIDATES_UNVERIFIED"
            and x["scan"]["candidate_count"]==12
            and x["Qwen_hold"]["status"]=="MODEL_HOLD_NO_FINISHED_GENERATION"
            and x["Qwen_hold"]["external_model_provider_calls"]==0
            and x["Qwen_hold"]["charged_API_calls"]==0
            and x["Qwen_grounding"]["status"]=="HOLD_NO_USABLE_LOCAL_MODEL_RESPONSE"
            and x["Llama3_complete"]["status"]=="PASS_LOCAL_SMALL_MODEL_RESPONSE_UNVERIFIED"
            and x["Llama3_complete"]["paid_calls"]==0
            and x["Llama3_raw"]["status"]=="PASS_LOCAL_SMALL_MODEL_RESPONSE_UNVERIFIED"
            and x["Llama3_raw"]["report_ready"] is False
            and x["Llama3_raw"]["external_traffic"] is False
            and x["Llama3_raw"]["parsed_research"]["verdict"]=="NO_CONCRETE_LEAD"
            and len(x["Llama3_raw"]["parsed_research"]["hypotheses"])==1)
def main():
    need(sys.argv[1:]==["run"] and not CHECKPOINT.exists(),"COLD_AUDIT_ONE_SHOT")
    need(git("rev-parse","HEAD")==HEAD and
         git("status","--porcelain","--untracked-files=no")=="",
         "PUBLIC_REPO_SOURCE_MUTATED")
    docs=evidence()
    need(safe(docs),"SOURCE_LLM_EVIDENCE_FALSE_ACCEPTANCE")
    hyp=docs["Llama3_raw"]["parsed_research"]["hypotheses"][0]
    quotes=hyp["counterevidence"]
    needs=[]
    for record in quotes:
        path=(REPO/record["file"]).resolve()
        need(path.is_relative_to(REPO.resolve()) and path.is_file(),
             "CITATION_OUTSIDE_PUBLIC_REPOSITORY")
        lines=path.read_text("utf-8","replace").splitlines()
        ix=record["line"]
        accurate=(isinstance(ix,int) and 0<ix<=len(lines)
                  and record["text"].strip() in lines[ix-1].strip())
        needs.append({"file":record["file"],"line":ix,"quote_matches":accurate,
                      "source_sha256":sha(path.read_bytes())})
    # At least one claimed exact citation is wrong; preserve this rather
    # than reporting an LLM assertion as verified evidence.
    need(any(not x["quote_matches"] for x in needs) and
         hyp["attacker_control"] is False and
         all(type(x) is int for x in hyp["source_lines"]),
         "LLM_UNVERIFIED_CITATION_STATUS_MOVED")
    cases=[]
    for name,change in [
       ("wrong_head",lambda x:x["scan"].update(git_commit="0"*40)),
       ("forged_bounty",lambda x:x["Llama3_raw"].update(report_ready=True)),
       ("forged_cloud_spend",lambda x:x["Llama3_complete"].update(paid_calls=1)),
       ("forged_Qwen_success",lambda x:x["Qwen_hold"].update(status="PASS")),
       ("forged_Qwen_external_provider",lambda x:x["Qwen_hold"].update(external_model_provider_calls=1)),
       ("forged_model_impact",lambda x:x["Llama3_raw"]["parsed_research"].update(verdict="REPORT_READY")),
       ("forged_lead_count",lambda x:x["scan"].update(candidate_count=50)),
       ("false_external_reach",lambda x:x["Llama3_raw"].update(external_traffic=True)),
    ]:
        mock=copy.deepcopy(docs)
        change(mock)
        need(not safe(mock),"NEGATIVE_QA_ACCEPTED_FORGERY:"+name)
        cases.append(name)
    record={
       "schema":"BG_R005_COLD_INDEPENDENT_BOUNTY_LOCAL_AUTOMATION_QA_V1",
       "status":"PASS_REAL_LOCAL_DETERMINISTIC_SCAN_AND_3B_INFERENCE_NO_PAYABLE_BUG",
       "utc":datetime.now(timezone.utc).isoformat(),
       "git_source_commit":HEAD,
       "files_scanned":docs["scan"]["source_files_scanned"],
       "static_review_leads":docs["scan"]["candidate_count"],
       "confirmed_vulnerabilities":0,
       "program_deployment_version_match_established":False,
       "user_damage_or_attacker_exploit_established":False,
       "Qwen_timeout_seconds":docs["Qwen_hold"]["duration_seconds"],
       "Qwen_actual_model_response":False,
       "Llama3_finished":True,
       "Llama3_model":docs["Llama3_complete"]["model"],
       "Llama3_elapsed_seconds":docs["Llama3_complete"]["elapsed_seconds"],
       "LLM_hypothesis":"NO_CONCRETE_LEAD_WITH_FAILED_CITATION",
       "LLM_quote_checks":needs,
       "LLM_quote_checks_passed":sum(x["quote_matches"] for x in needs),
       "LLM_quote_checks_failed":sum(not x["quote_matches"] for x in needs),
       "independent_negative_QA":cases,
       "independent_negative_QA_passed":len(cases),
       "source_receipt_sha256":{k:v[1] for k,v in FILES.items()},
       "no_public_exploit_disclosure":True,
       "external_ENS_target_requests":0,
       "paid_model_calls":0,
       "Root_PB_protected_changes":0,
       "source_repo_git_unchanged":True,
       "program_report_ready":False,
       "payout_verified":False,
       "Root_native_accepted":False,"authority_effect":"NONE",
       "next":"Reprioritize other in-scope high-impact code paths or contracts. Require independent local PoC with attacker control and eligible release; do not claim report from static model."}
    payload=(json.dumps(record,sort_keys=True,indent=2)+"\n").encode()
    with CHECKPOINT.open("xb") as f:
        f.write(payload);f.flush();os.fsync(f.fileno())
    need(CHECKPOINT.read_bytes()==payload,"COLD_RECEIPT_READBACK_FAILED")
    print(json.dumps({"status":record["status"],
      "cited_source_mismatches":record["LLM_quote_checks_failed"],
      "negative_tests":len(cases),
      "checkpoint_sha256":sha(payload),
      "report_ready":False},sort_keys=True))
if __name__=="__main__":main()
