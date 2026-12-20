#!/usr/bin/env python3
"""One-shot owner-local cold acceptance: existing R103 graphical source test.

No new Root work directory, Root/PB protected write, scheduled task, issuer,
app/Hub modification, process stop, new watcher or authenticated release.
Run only when the original source vector is exactly the observed preimage.
"""
from pathlib import Path
import hashlib,json,os,subprocess,sys
from datetime import datetime,timezone
WORK=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
HERE=WORK
ROOT=WORK.parent
R103=WORK/"ROOT_M001_R103_ONEHUB_FABRICA_R061_R200_GRAPHICAL_SOURCE_CANDIDATE_20261117_K8N4"/"r103_onehub_fabrica_original_source_gui_cold_qa.py"
R061=WORK/"ROOT_M001_FABRICA_CASCADE_FABRIC_R061_20261116_M8D6"/"R061_LATEST_SELECTED_CURRENT_SOURCE_CASCADE_V2.json"
R176=WORK/"ROOT_R176_AUTOMATED_LOCAL_EVIDENCE_INTAKE_20261109_D6P4"/"R176_LATEST_AUTOMATIC_INTAKE.json"
R177=WORK/"ROOT_R177_C05_R176_TYPED_WORK_CONSUMER_20261109_K5N8"/"R177_LATEST_C05_R176_TYPED_READMODEL.json"
R336=WORK/"ROOT_M001_R336_R041_SHARED_WORKER_CHECKIN_ADVISORY_20261118_K5V9"/"r336_current_r176_r177_worker_checkin_v2.py"
SELECTED=Path(r"C:\Users\iamhu\AppData\Local\BlueprintGenesisRootBrain\Hub")
OUT=WORK/"ROOT_M001_R088_ORIGINAL_R103_REAL_1348_GUI_L0_SOURCE_COLD_ACCEPTANCE.json"
PINS={
"original_R103_graphical_QA":(R103,"60F85F70D191E0470F00D7BA5A29A336F00D2DD78D61AC9F86AE7AC4B8978BDF",20000),
"original_R176_index":(R176,"6777B3EC58038CCEEFD0679C43A420AA408936A8C73F283FE58BEEA7E590394D",1200000),
"original_R177_readmodel":(R177,"84E404AE2B6BF16D7DA6E130B1C0BAB46EA9047B7617E7BFAC20285DD7767458",100000),
"selected_R061_pointer":(R061,"07DEDA282CBFDC9C0E320E8ED98FEB8557E0F9F5A91C37A4B988903AB1EB0DC8",30000),
"selected_Hub_GUI":(SELECTED/"r186_root_hub.py","580F330AC6F46B35EF383C9512DC1EFF148C49525F5841AC15A3FAEE39CF8031",160000),
"selected_Hub_Home":(SELECTED/"root_home_l0_bridge.py","C83C28A1636DCD4208B46F6A8D5360DD1D5BF27537089D1F40C709D95985C23B",160000),
"selected_Hub_Console":(SELECTED/"root_commander_l0_operations_console.py","51BBB2C8CF48A4280164602EFE6081EBFE556262EB035F94370AC4598D008A83",160000),
"selected_Hub_launcher":(SELECTED/"START_ROOT_BRAIN.ps1","4DDEE8EC92A8FBFD3116B47435119EFC8CB063A973081CE044D2F5AB65E90DC8",160000),
"original_AGENTS":(ROOT/"AGENTS.md","C0668B68B9FE485D4E8ECC7808AE9E5B1F11F1C30F848A269A954942426FBAA4",100000)}
def sha(b):return hashlib.sha256(b).hexdigest().upper()
def need(x,reason):
 if not x:raise RuntimeError(reason)
def bounded_read(path,pin,limit):
 need(path.is_file() and not path.is_symlink() and
  not getattr(path,"is_junction",lambda:False)(),
  "R088_BAD_SOURCE_PATH:"+path.name)
 st=path.stat()
 need(0<st.st_size<=limit,"R088_UNBOUNDED_SOURCE:"+path.name)
 data=path.read_bytes();a=path.stat()
 need(len(data)==st.st_size==a.st_size and st.st_mtime_ns==a.st_mtime_ns
      and sha(data)==pin,"R088_SOURCE_CAS_CHANGED:"+path.name)
 return data
def vector():
 return {k:sha(bounded_read(p,h,limit)) for k,(p,h,limit) in PINS.items()}
def run_py(p,*args,timeout):
 v=subprocess.run([sys.executable,"-I","-B",str(p),*args],
  stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
  timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 need(v.returncode==0 and not v.stderr and 0<len(v.stdout)<40000,
  "R088_ORIGINAL_COLD_RUN_HOLD:"+p.name+":"+
  (v.stderr or v.stdout)[-400:].decode("utf-8","replace"))
 return json.loads(v.stdout.decode("utf-8")),sha(v.stdout)
def root_check():
 q,_=run_py(R336,"inspect",timeout=65)
 need(q["status"]=="PASS_EXISTING_R176_R177_R041_CLOSED_SQL_HEAD_OWNER_HMAC_CHECKIN"
  and q["canonical_signed_SQL_sequence"]==4918
  and q["frozen_old_file_sequence"]==4909
  and q["owner_keyed_HMAC_full_audit_verified"] is True
  and q["owner_local_index_receipts"]["R176_index_sha256"]==PINS["original_R176_index"][1]
  and q["owner_local_index_receipts"]["R177_readmodel_sha256"]==PINS["original_R177_readmodel"][1]
  and q["owner_local_index_receipts"]["verified_indexed_unadmitted_contracts"]==1348
  and q["no_original_SQL_or_old_file_change"] is True
  and q["Root_native_accepted"] is False,
  "R088_ROOT_OWNER_HMAC_SOURCE_GENERATION_DISAGREES")
 return {"owner_signed_SQL":4918,"old_external_file":4909,
  "R176_verified_unadmitted_contracts":1348}
def task():
 ps=("$t=Get-ScheduledTask -TaskName 'RootBrain-ReconciliationPulse' -ErrorAction Stop;"
     "$i=Get-ScheduledTaskInfo -TaskName 'RootBrain-ReconciliationPulse' -ErrorAction Stop;"
     "[pscustomobject]@{state=$t.State.ToString();action_count=@($t.Actions).Count;"
     "action=$t.Actions[0].Arguments;last_result=$i.LastTaskResult}|ConvertTo-Json -Compress")
 v=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",ps],
  stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,
  timeout=30,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 need(v.returncode==0,"R088_ORIGINAL_PULSE_TASK_QUERY_FAILED")
 d=json.loads(v.stdout.decode("utf-8-sig"))
 need(d["state"]=="Disabled" and d["last_result"]==2 and
  d["action_count"]==1 and "ROOT_M001_R313_SELECTED_PULSE" in d["action"],
  "R088_ORIGINAL_SINGLE_PULSE_STATE_CHANGED")
 return {"state":"Disabled","last_result":2,"one_original_R313_action":True}
def main():
 need(sys.platform=="win32" and sys.argv[1:]==["seal"] and not OUT.exists(),
  "R088_CREATE_ONCE_OWNER_LOCAL_WINDOWS_ONLY")
 first=vector()
 q=json.loads(bounded_read(R176,PINS["original_R176_index"][1],1200000))
 ptr=json.loads(bounded_read(R061,PINS["selected_R061_pointer"][1],30000))
 need(q["source_verified_contract_count"]==1348 and
  ptr["semantic_sha256"]=="C41EB869D2DFF3CB109A2880249824BE831141939D93267966E52A69F25C235E" and
  ptr["root_native_accepted"] is False,
  "R088_ORIGINAL_1348_SOURCE_R061_POINTER_NOT_COHERENT")
 root_before=root_check()
 t_before=task()
 source,source_stdout=run_py(R103,"source",timeout=80)
 need(source["status"]=="PASS_R103_ORIGINAL_38_PIN_SELECTED_SOURCE_COHORT_AND_HOME_CONTRACT_COLD"
  and source["pinned_launcher_members"]==38
  and source["original_GUI_source_unchanged"] is True,
  "R088_ORIGINAL_38_PIN_GUI_QA_REFUSED")
 gui,gui_stdout=run_py(R103,"gui",timeout=160)
 need(gui["status"]=="PASS_R103_ACTUAL_HIDDEN_TK_FABRICA_R061_R200_OPERATOR_RENDER_AND_SEVEN_ADVERSARIAL_REFUSALS"
  and gui["source_pin_count"]==38
  and gui["current_selected_original_root_gui_untouched"] is True
  and gui["native_root_accepted"] is False
  and gui["live_root_native_adoption"] is False
  and gui["authority_effect"]=="NONE"
  and gui["hidden_tk"]["one_parent_Tk_root_only"] is True
  and gui["hidden_tk"]["original_four_actions_preserved"] is True
  and gui["hidden_tk"]["fifth_status_action_present"] is True
  and gui["hidden_tk"]["new_scheduler_or_root_service"] is False
  and gui["hidden_tk"]["renderer_text_length"]<7500
  and len(gui["negative_cases_refused"])==7,
  "R088_ACTUAL_STAGED_GUI_REAL_SOURCE_OR_ADVERSARIAL_QA_HOLD")
 need(set(gui["negative_cases_refused"])=={
  "wrong_selected_r061_source_pin","forged_native_root_admission",
  "forged_cryptographic_currentness","forged_hud_gui_subscription",
  "forged_review_alignment","forged_hud_receipt_count",
  "forged_effect_side_execution"},
  "R088_NEGATIVE_CASES_SILENTLY_REPLACED")
 after=vector()
 root_after=root_check();t_after=task()
 need(first==after and root_before==root_after and t_before==t_after,
  "R088_SELECTED_SOURCE_OR_M001_R041_OR_TASK_MOVED_DURING_GUI_TEST")
 receipt={
  "schema":"BG_ROOT_M001_R088_EXISTING_R103_REAL_SOURCE_HIDDEN_TK_L0_GUI_ACCEPTANCE_V1",
  "status":"PASS_R088_ACTUAL_1348_SOURCE_R103_HIDDEN_TK_BUTTON_AND_SEVEN_NEGATIVES__SELECTED_GUI_HOLD",
  "captured_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
  "classification":"OWNER_LOCAL_SOURCE_ONLY_L0_COLD_QA_NOT_GUI_RELEASE_NOT_NATIVE_WORK",
  "selected_source_sha256":first,
  "original_owner_HMAC_before":root_before,
  "original_owner_HMAC_after":root_after,
  "installed_single_R313_task_before":t_before,
  "installed_single_R313_task_after":t_after,
  "original_R103_source_cohort_status":source["status"],
  "original_R103_source_stdout_sha256":source_stdout,
  "original_R103_real_tk_status":gui["status"],
  "original_R103_real_gui_stdout_sha256":gui_stdout,
  "real_read_render_text_sha256":gui["real_selected_R061_R200_text_sha256"],
  "real_hidden_tk_render_text_sha256":gui["hidden_tk"]["renderer_text_sha256"],
  "fifth_action_functional":True,
  "preexisting_four_actions_preserved":True,
  "original_selected_Hub_GUI_still_unmodified":True,
  "actual_selected_Hub_GUI_subscribed_to_R061":False,
  "seven_real_source_and_forged_authority_refusals":gui["negative_cases_refused"],
  "root_native_currentness":"NOT_ESTABLISHED",
  "root_protected_authority":"NONE",
  "root_native_accepted":False,"authority_effect":"NONE",
  "new_scheduler_or_Hub_created":False,
  "next_gate":"CURRENT_SELECTED_38_PIN_SINGLE_GUI_OWNER_CUSTODY_R247_CAS_ACL_CRASH_ROLLBACK_ONE_RESTART_AND_INDEPENDENT_INSTALLED_FIFTH_BUTTON_ACK"}
 b=(json.dumps(receipt,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
 with OUT.open("xb") as f:f.write(b);f.flush();os.fsync(f.fileno())
 need(OUT.read_bytes()==b,"R088_FINAL_RECEIPT_BYTES_NOT_COLD_READ")
 print(json.dumps({"status":receipt["status"],"receipt_sha256":sha(b),
 "R176_source_verified":1348,"real_R103_hidden_Tk":True,
 "real_cold_source_QA":True,"7_adversarial_refusals":len(gui["negative_cases_refused"]),
 "selected_Hub_GUI_modified":False,"Root_signed_SQL_head":4918,
 "Root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True))
if __name__=="__main__":
 try:main()
 except Exception as e:
  print(json.dumps({"status":"HOLD_R088_ORIGINAL_R103_REAL_SOURCE_GUI_ONCE_ONLY",
   "reason":type(e).__name__+":"+str(e)[:400],
   "root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True))
  sys.exit(3)
