#!/usr/bin/env python3
"""Original Root M001 R087 one-shot source-only owner portfolio postflight.

Original R336 owner-HMAC SQL, R176/R177 source, existing R061 selected
content-addressed publisher+rollback, direct installed R102 L0 consumer,
single disabled R313 task and operating RAMGuard. No new Root work directory,
registrar, event, scheduler, app install, wallet effect, or protected grant.
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,subprocess,sys
WORK=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
ROOT=WORK.parent
P=WORK/"ROOT_M001_FABRICA_CASCADE_FABRIC_R061_20261116_M8D6"
R176=WORK/"ROOT_R176_AUTOMATED_LOCAL_EVIDENCE_INTAKE_20261109_D6P4"/"R176_LATEST_AUTOMATIC_INTAKE.json"
R177=WORK/"ROOT_R177_C05_R176_TYPED_WORK_CONSUMER_20261109_K5N8"/"R177_LATEST_C05_R176_TYPED_READMODEL.json"
R061=P/"r061_fabrica_current_selected_observer_v2.py"
R102=P/"r102_existing_r061_r200_hud_read_consumer.py"
PTR=P/"R061_LATEST_SELECTED_CURRENT_SOURCE_CASCADE_V2.json"
OBS=P/"OBSERVATIONS"
OLD=OBS/"R061_CURRENT_POINTER_PREIMAGE_7331B98473EFC206C59B0E7CA469160B17FF5EA043B7439B97B6A9D84255A604.json"
R336=WORK/"ROOT_M001_R336_R041_SHARED_WORKER_CHECKIN_ADVISORY_20261118_K5V9"/"r336_current_r176_r177_worker_checkin_v2.py"
R256_OLD=WORK/"ROOT_R256_CURRENT_CENSUS_HYPERGRAPH_REFRESH_20261111_K6T9"/"R256_LATEST_CENSUS_HYPERGRAPH.json"
DOC=WORK/"ROOT_M001_OWNER_GLOBAL_SOURCE_COORDINATION_R087_20261118T2336Z.md"
OUT=WORK/"ROOT_M001_OWNER_GLOBAL_SOURCE_COORDINATION_R087_20261118T2336Z.json"
PINS={
"original_R176":(R176,"62BBD3D64229B7DF55D9439661D4F1FAEC49E89D23B16198071FACC30E058B93",1200000),
"original_R177":(R177,"90D0ED8EF406BD154AAF808F6D1FD883BE840EAE68146C905F8E7E45A287414D",100000),
"original_R061_source":(R061,"32B8FF6E6471AE5C70C0C4CEA637D1B13AEBAFB516928580950D06E321F8ABAE",120000),
"original_R102_source":(R102,"B0347814B49FC414599D00DA858E7FBDC3C98DBD4128CFFBE624D3BCA3CA9902",80000),
"new_selected_R061_pointer":(PTR,"28AABC02F29DA9F9429AA80FE24D1B01CC6FFC9BCE27D9AB86B112A6102B08A7",30000),
"old_R061_pointer_preimage_escrow":(OLD,"7331B98473EFC206C59B0E7CA469160B17FF5EA043B7439B97B6A9D84255A604",30000),
"old_original_selected_R256_pointer":(R256_OLD,"4CBFDA8A710F1440BC847F6618C1DF0174990844464AC37793B523F343C86A44",16000),
"original_AGENTS":(ROOT/"AGENTS.md","C0668B68B9FE485D4E8ECC7808AE9E5B1F11F1C30F848A269A954942426FBAA4",120000),
"original_crossworker_directive":(WORK/"ROOT_HOME_FABRICA_CROSS_WORKER_UNIFICATION_R001_20261112_K9N5"/"R001_CROSS_WORKER_FABRICA_UNIFICATION_DIRECTIVE.md","1C190A084FFC4751519931C937FBFCD21ADA33C2ADCB0EE505D8147C35AB57B1",25000)}
def sha(b):return hashlib.sha256(b).hexdigest().upper()
def require(x,msg):
 if not x:raise RuntimeError(msg)
def raw(p,pin,size):
 require(p.is_file() and not p.is_symlink() and
      not getattr(p,"is_junction",lambda:False)(),
      "R087_SOURCE_NONREGULAR:"+p.name)
 s=p.stat()
 require(0<s.st_size<=size,"R087_SOURCE_OVER_BUDGET:"+p.name)
 b=p.read_bytes()
 after=p.stat()
 require(s.st_size==after.st_size==len(b) and
  s.st_mtime_ns==after.st_mtime_ns and sha(b)==pin,
  "R087_ORIGINAL_SOURCE_CAS_CHANGED:"+p.name)
 return b
def source_bytes():
 return {n:raw(p,h,cap) for n,(p,h,cap) in PINS.items()}
def jparse(b):
 return json.loads(b.decode("utf-8-sig"),
  parse_constant=lambda _:(_ for _ in ()).throw(RuntimeError("R087_NONFINITE")))
def cold_py(path,*args,seconds=70):
 x=subprocess.run([sys.executable,"-I","-B",str(path),*args],
  stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
  timeout=seconds,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 require(x.returncode==0 and not x.stderr and 0<len(x.stdout)<=30000,
  "R087_SELECTED_READONLY_SUBPROCESS_FAILED:"+path.name+
  ":"+(x.stderr or x.stdout)[-240:].decode("utf-8","replace"))
 return jparse(x.stdout)
def tasks():
 ps="""$n='RootBrain-ReconciliationPulse';$r=Get-ScheduledTask -TaskName $n -ErrorAction Stop;
$i=Get-ScheduledTaskInfo -TaskName $n -ErrorAction Stop;
$g=Get-ScheduledTask -TaskName 'RootBrain-RAMGuard' -ErrorAction Stop;
$j=Get-ScheduledTaskInfo -TaskName 'RootBrain-RAMGuard' -ErrorAction Stop;
[pscustomobject]@{task_state=$r.State.ToString();task_action_count=@($r.Actions).Count;
task_action=$r.Actions[0].Arguments;task_last_result=$i.LastTaskResult;
ramguard_state=$g.State.ToString();ramguard_last_result=$j.LastTaskResult}|ConvertTo-Json -Compress"""
 x=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",ps],
  stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
  timeout=45,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 require(x.returncode==0,"R087_INSTALLED_TASK_QUERY_FAILED")
 v=jparse(x.stdout)
 require(v["task_state"]=="Disabled" and v["task_last_result"]==2
   and v["task_action_count"]==1
   and "ROOT_M001_R313_SELECTED_PULSE" in v["task_action"]
   and v["ramguard_state"]=="Ready" and v["ramguard_last_result"]==0,
   "R087_SELECTED_TASK_STATE_CHANGED")
 return {k:v[k] for k in v if k!="task_action"}|{"action_is_existing_single_R313":True}
def main():
 require(sys.platform=="win32" and sys.argv[1:] in (["--inspect"],["--seal"]),
    "R087_SOURCE_ONLY_COMMAND_REQUIRED")
 before=source_bytes()
 r176=jparse(before["original_R176"])
 ptr=jparse(before["new_selected_R061_pointer"])
 require(r176["source_verified_contract_count"]==1347
  and r176["directory_count"]==2705
  and ptr["semantic_sha256"]==
    "F38713531DDA915890A23C49C74C70405F77EE8BF03EF46A0BDFEB90521FC2E1"
  and ptr["root_native_accepted"] is False
  and ptr["authority_effect"]=="NONE",
   "R087_SELECTED_R061_AND_R176_NOT_THE_SAME_GENERATION")
 snap=OBS/ptr["source_graph_name"]
 require(sha(raw(snap,ptr["source_graph_sha256"],1000000))==ptr["semantic_sha256"],
  "R087_ORIGINAL_SELECTED_GRAPH_NOT_CONTENT_ADDRESSED")
 views=ptr["derived_mermaid"]
 require(len(views)==3 and all(k in views for k in ["AS_IS","TO_BE","GAPS"]),
  "R087_ORIGINAL_R061_THREE_VIEWS_MISSING")
 for k,v in views.items():
  filename=v["path"]
  require(type(filename) is str and filename.startswith("R061_CURRENT_")
    and "/" not in filename and "\\" not in filename,
    "R087_UNSAFE_R061_MERMAID_VIEW_PATH:"+k)
  raw(OBS/filename,v["sha256"],150000)
 first=cold_py(R336,"inspect",seconds=70)
 require(first["status"]==
   "PASS_EXISTING_R176_R177_R041_CLOSED_SQL_HEAD_OWNER_HMAC_CHECKIN"
  and first["canonical_signed_SQL_sequence"]==4918
  and first["frozen_old_file_sequence"]==4909
  and first["owner_keyed_HMAC_full_audit_verified"] is True
  and first["no_original_SQL_or_old_file_change"] is True
  and first["owner_local_index_receipts"]["R176_index_sha256"]==
      PINS["original_R176"][1]
  and first["owner_local_index_receipts"]["R177_readmodel_sha256"]==
      PINS["original_R177"][1]
  and first["owner_local_index_receipts"]["verified_indexed_unadmitted_contracts"]==1347
  and first["Root_native_accepted"] is False,
   "R087_OWNER_SQL_R336_OR_SOURCE_GENERATION_NOT_VERIFIED")
 tasks_before=tasks()
 r102=cold_py(R102,"inspect",seconds=100)
 require(r102["status"]==
  "PASS_R102_SELECTED_EXISTING_R200_HUD_AND_R061_V2_CAUSAL_READONLY_BIND"
  and r102["R061_existing_selected_current_model"]["R061_review_contract_count"]==1347
  and r102["R061_existing_selected_current_model"]["selected_graph_pointer_sha256"]==
      PINS["new_selected_R061_pointer"][1]
  and r102["R061_existing_selected_current_model"]
     ["original_R176_R177_R182_source_fingerprint_aligned"] is True
  and r102["R200_existing_selected_HUD_model"]["selected_GUI_subscribed_to_R061_V2"] is False
  and r102["native_Root_hud_GUI_subscribed_or_released"] is False
  and r102["Root_native_accepted"] is False
  and r102["native_effect_performed"] is False,
   "R087_ORIGINAL_R102_READER_NOT_ACTUALLY_QUALIFIED")
 second=cold_py(R336,"inspect",seconds=70)
 require(second["owner_local_index_receipts"]==first["owner_local_index_receipts"]
   and second["canonical_signed_SQL_sequence"]==4918
   and second["frozen_old_file_sequence"]==4909,
   "R087_ORIGINAL_ROOT_OWNER_HMAC_GENERATION_MOVED")
 tasks_after=tasks()
 require(tasks_before==tasks_after,"R087_ORIGINAL_TASK_CHANGED_DURING_COLD_AUDIT")
 after=source_bytes()
 require({n:sha(b) for n,b in before.items()}==
         {n:sha(b) for n,b in after.items()},
         "R087_COLD_SOURCE_VECTOR_MOVED")
 result={"schema":"BG_ROOT_M001_R087_GLOBAL_SELECTED_R061_R102_READONLY_POSTFLIGHT_V1",
  "status":"PASS_R087_ACTUAL_SELECTED_R061_R102_SOURCE_CURRENT_L0__GUI_AND_NATIVE_HOLD",
  "observed_at_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
  "classification":"OWNER_LOCAL_SOURCE_COHERENT_READONLY_PLUS_PREVIOUS_REVERSIBLE_R061_ONCE",
  "original_source_sha256":{k:v[1] for k,v in sorted(PINS.items())},
  "R176_source_verified_unadmitted_contracts":1347,
  "R176_directory_count":2705,
  "R176_captured_at_utc":r176["captured_utc"],
  "original_R061_selected_pointer_sha256":PINS["new_selected_R061_pointer"][1],
  "previous_R061_pointer_ESCROW_sha256":PINS["old_R061_pointer_preimage_escrow"][1],
  "original_R061_current_semantic_graph_sha256":ptr["semantic_sha256"],
  "original_R061_current_mermaid_source_views":{k:v["sha256"] for k,v in sorted(views.items())},
  "original_R061_nodes":22,"original_R061_causal_edges":27,
  "actual_original_R102_l0_consumer":r102["status"],
  "actual_original_R102_source_pins_acknowledged":True,
  "actual_original_R200_gui_subscription":False,
  "original_R336_before_status":first["status"],
  "original_R336_after_status":second["status"],
  "canonical_signed_SQL_sequence":4918,"legacy_old_external_file_head":4909,
  "Root_cryptographic_native_currentness":"NOT_ESTABLISHED",
  "installed_task_before":tasks_before,"installed_task_after":tasks_after,
  "previous_R004_R256_R005_R260_source_view_now_historical_1343":True,
  "no_census_work_directory_created_for_global_report":True,
  "no_original_R061_source_modified":True,
  "no_task_enabled_or_scheduled":True,
  "root_native_accepted":False,"authority_effect":"NONE",
  "next":"ONE_SELECTED_HUD_GUI_SOURCE_SUBSCRIBER_AND_R313_SINGLE_CANARY_CHAIN_CAS_AFTER_EXACT_R247_ADMISSION"}
 b=(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
 if sys.argv[1:] == ["--seal"]:
  require(not OUT.exists(),"R087_GLOBAL_READONLY_RECEIPT_ALREADY_EXISTS")
  with OUT.open("xb") as f:f.write(b);f.flush();os.fsync(f.fileno())
  require(OUT.read_bytes()==b,"R087_IMMUTABLE_OWNER_READ_RECEIPT_POSTWRITE_MISMATCH")
 print(json.dumps({"status":result["status"],"record_sha256":sha(b),
  "R176_verified_contracts":1347,"R061_selected_pointer_source_SHA":ptr["semantic_sha256"],
  "R102_actual_reader":r102["status"],"selected_gui_ack":False,
  "Root_SQL_head":4918,"legacy_external_file":4909,
  "task_state":"Disabled","root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True))
if __name__=="__main__":
 try:main()
 except Exception as e:
  print(json.dumps({"status":"HOLD_R087_EXACT_SOURCE_GLOBAL_R061_R102_QA",
    "reason":type(e).__name__+":"+str(e)[:350],
    "root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True));sys.exit(3)
