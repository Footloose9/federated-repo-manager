"""Cold/independent verification and immutable R046 live-currentness checkpoint.

Read-only checks against canonical runtime; writes ONLY this new checkpoint.
No Root/Store/task/binding mutation or provider execution.
"""
from __future__ import annotations
import hashlib,json,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path

W=Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
E=Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-evidence\PB_NATIVE_HIVE_SCHEDULER_SLOT_BRIDGE_R046_20261030")
BASE=Path(r"C:\Users\iamhu\OpenClaw\project-brain-local-services")
IMM=BASE/"immutable-runtime"/"hive"/"c5e0e58653661789"
sys.path.insert(0,str(IMM))
from src.core.hive_catalog_source_guard import guard_hive_catalog_source
from src.core.ready_work_source import materialize_ready_work_source
from src.store.sqlite_store import ProjectBrainStore
RUNTIME=Path(r"C:\Users\iamhu\OpenClaw\project-brain-runtime\fresh-genesis-v1\PB_RUNTIME_EPOCH_CURRENT.json")
BINDING=BASE/"hive"/"PB_LOCAL_HIVE_CATALOG_BINDING.json"
HB=BASE/"hive"/"state"/"PB_LOCAL_HIVE_HEARTBEAT_CURRENT.json"
HSTATE=BASE/"hive"/"state"/"PB_LOCAL_HIVE_SERVICE_STATE.json"
PLAN=BASE/"hive"/"state"/"PB_LOCAL_HIVE_PLAN_CURRENT.json"
RESOURCE=BASE/"hive"/"state"/"PB_LOCAL_HIVE_RESOURCE_ADMISSION_CURRENT.json"
SUCCESS=E/"R046_LIVE_CUTOVER_AND_RESTART_VERIFIED.json"
BEFORE=E/"PRE_LIVE"/"baseline.json"
APPLY=E/"STAGED"/"R046_LIVE_SELECTED_SCHEDULER_AND_CATALOG_PRE_RESTART_RECEIPT_R002.json"
ROLLBACK=E/"R046_FIRST_ATTEMPT_CORRECT_ROLLBACK_VERIFIED_R001.json"
PRIOR=W/"ROOT_PROJECT_CHECKPOINT_PB_R045_OWNER_LOCAL_TYPED_RETURN_EXACT_CUSTODY_R001_20261030.json"
FINAL=W/"ROOT_PROJECT_CHECKPOINT_PB_R046_LIVE_SCHEDULER_HIVE_SOURCE_BRIDGE_R001_20261030.json"
def sha(p):
    err=None
    for i in range(12):
        try:return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
        except OSError as exc:
            err=exc;time.sleep(.25)
    raise err
def load(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
assert not FINAL.exists()
pins={
  PRIOR:"82733CE00A5116C6D211B9B542703BD8493E013FE3D0BEC2D402535FD5D5AE74",
  BEFORE:"719B9B77045F18EA1B89436D99EF041B57D414ADAD103B245261668F05D3C3D6",
  SUCCESS:"EDF5F521FA96A68D19F081927DABB553E509E3613035CFC4DB8F23E00B1FF95A",
  APPLY:"CEEE9B78B17C65529AEDF5C72A2D8A1F91E531476CF37B35E146D8AD463D632F",
  ROLLBACK:"5448A0A7A63DD3092511627F2FB7CAB99C34878532B32540472B245332C3DCC0",
  RUNTIME:"882CD80E717981AEC2FC1194EABC4B82BB46C35E06AEB15CEB9AEED1A9CF146F",
  BINDING:"5ED643062019EC73BC3AC9E63097762C72559E751C21AD06448D368054B03466",
  IMM/"PB_IMMUTABLE_SERVICE_DEPLOYMENT.json":"963DFD2B53E3F591A2034CBB418F10E0C66DA3C4581C71A8C6129722610E3799",
}
for path,h in pins.items():
    assert sha(path)==h,f"PIN_CHANGED:{path}"
m=load(RUNTIME);b=load(BINDING);c=load(Path(b["catalog_path"]))
source=load(Path(b["currentness_observation_path"]))
h1=load(HB);state=load(HSTATE);plan=load(PLAN);resources=load(RESOURCE)
success=load(SUCCESS);apply=load(APPLY);baseline=load(BEFORE)
store=Path(m["brain_store"]["path"])
store_hash=sha(store)
assert store_hash==baseline["store_sha256"]==m["brain_store"]["sha256"].upper()
assert m["runtime_epoch_id"]=="PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024"
assert m["canonical_main_ref"]==baseline["canonical_main_ref"]
assert sha(m["scheduler_binding"]["path"])=="C5E976EFC91C218EF88584CF333B40D5D48618283ECF6503D21B8FFBBB28DB9C"
assert m["scheduler_binding"]["source_version_ref"]=="PB_CURRENT_SCHEDULER_OBSERVATION:374ed9026dc1ac008ed0aec3b161566bbc5deda41d8210ad3d4e12f0b7e70da7"
assert sha(b["catalog_path"])=="F3DD143E201D19BE0DA1ABEEA06B01686224D2633CAB88BEB37174E4A4F4B0B4"
assert sha(b["currentness_observation_path"])=="08DD71A05E6BF979293104CE28BF224E5DBBF0EC367CC20C58AACFC255C11A7D"
guard=guard_hive_catalog_source(
 runtime_manifest=m,catalog=c,binding=b,source_observation=source
)
assert guard["status"]=="PASS" and guard["scheduler_ready_source_reconciled"] is True,guard
ready_source=materialize_ready_work_source(
 frontier_projection=source["frontier_projection"],
 dependency_projection=source["dependency_projection"],
 schedule_results=source["schedule_results"],
 task_records=source["task_records"],lease_records=source["lease_records"],
 task_claim_state=source["claim_state"],
 authority_decisions=source["authority_decisions"],
 source_refs=source["source_refs"],
)
assert ready_source["status"]=="PASS" and len(ready_source["work_records"])==2
rows=[x for x in c["work_records"] if x.get("readiness")=="READY" and x.get("authority_state")=="ALLOW"]
assert len(rows)==2
assert len(c["work_records"])==4
assert plan["status"]=="PASS" and plan["capsule_count"]==1
assert len(plan["capsules"])==1
assert plan["capsules"][0]["work_id"] in {x["work_id"] for x in rows}
assert plan["capsules"][0]["worker_id"].startswith("PB_WORKER:HIVE:PB_HIVE:OWNER_DOGFOOD:R001:SELF_MODEL_RETRIEVE_1")
assert not plan["capsules"][0].get("execution_performed")
assert h1["plan_status"]=="PASS" and h1["capsule_count"]==1
assert int(h1["cycle_sequence"])>int(success["current_hive_cycle"])
assert h1["resource_observation_status"]=="PASS"
assert h1["resource_admission_status"]=="PLANNING_ONLY_NO_PROVIDER_EXECUTION"
assert h1["provider_calls_performed"] is False
assert state["status"]=="ACTIVE" and state["resource_admission_status"]=="PLANNING_ONLY_NO_PROVIDER_EXECUTION"
assert resources["host_before"]["status"]=="PASS"
assert resources["admission"]["status"]=="PLANNING_ONLY_NO_PROVIDER_EXECUTION"
assert resources["provider_calls_performed"] is False
age=(datetime.now(timezone.utc)-datetime.fromtimestamp(HB.stat().st_mtime,timezone.utc)).total_seconds()
assert 0<=age<90,age
task_script=r"""
$t=Get-ScheduledTask -TaskName 'Project Brain Local Hive'
$new=@(Get-CimInstance Win32_Process|Where-Object{$_.Name -match 'pythonw?\.exe' -and $_.CommandLine -match 'activation-spec-hive-epoch024-r044'})
$old=@(Get-CimInstance Win32_Process|Where-Object{$_.Name -match 'pythonw?\.exe' -and $_.CommandLine -match 'activation-spec-hive-epoch024-r001'})
[ordered]@{status=[string]$t.State;enabled=$t.Settings.Enabled;
 current_action=($t.Actions[0].Arguments -match 'activation-spec-hive-epoch024-r044');
 action_count=@($t.Actions).Count;new_processes=$new.Count;old_processes=$old.Count;
 pid=$(if($new.Count -eq 1){[int]$new[0].ProcessId}else{0})}|ConvertTo-Json -Compress
"""
observed=subprocess.run(
 ["powershell.exe","-NoProfile","-NonInteractive","-Command",task_script],
 text=True,capture_output=True,timeout=15,
)
assert observed.returncode==0,observed.stderr
task=json.loads(observed.stdout)
assert task["status"]=="Running" and task["enabled"] is True
assert task["current_action"] is True and task["action_count"]==1
assert task["new_processes"]==1 and task["old_processes"]==0
assert task["pid"]==success["post_hive_pid"]
store_obj=ProjectBrainStore(store)
lease_rows=store_obj.list_objects(object_types=["LEASE"])
assert not any(x.get("lease_status")=="ACTIVE" for x in lease_rows)
assert sha(store)==store_hash
receipt={
 "schema":"BG_PB_R046_LIVE_SCHEDULER_HIVE_SOURCE_BRIDGE_R001",
 "status":"LIVE_CANONICAL_SELECTED_SCHEDULER_TO_READY_CATALOG_TO_HIVE_CAPSULE_VERIFIED",
 "cold_verified_at_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
 "root_status":"LOCAL_GENESIS_RECORDED_BOUNDED",
 "root_authority":"READ_ONLY_NONE",
 "root_cryptographic_currentness":"NOT_ESTABLISHED",
 "predecessor_r045_sha256":sha(PRIOR),
 "rollback_base_sha256":sha(BEFORE),
 "first_attempt_rollback_receipt_sha256":sha(ROLLBACK),
 "native_pre_restart_receipt_sha256":sha(APPLY),
 "live_restart_receipt_sha256":sha(SUCCESS),
 "pb_epoch":m["runtime_epoch_id"],
 "canonical_main_ref":m["canonical_main_ref"],
 "current_runtime_sha256":sha(RUNTIME),
 "current_binding_sha256":sha(BINDING),
 "current_catalog_sha256":sha(b["catalog_path"]),
 "current_source_observation_sha256":sha(b["currentness_observation_path"]),
 "scheduler_observation_ref":m["scheduler_binding"]["source_version_ref"],
 "schedule_results_sha256":sha(m["scheduler_binding"]["path"]),
 "current_source_guard":"PASS",
 "native_scheduler_source_reconciled":True,
 "scheduler_ready_records":len(ready_source["work_records"]),
 "catalog_ready_record_count":len(rows),
 "catalog_total_record_count":len(c["work_records"]),
 "hive_single_instance":task,
 "hive_current_cycle":h1["cycle_sequence"],
 "hive_plan_id":plan["plan_id"],
 "hive_capsule_count":plan["capsule_count"],
 "hive_capsule_work_ids":[x["work_id"] for x in plan["capsules"]],
 "resource_observation_status":h1["resource_observation_status"],
 "resource_admission_status":h1["resource_admission_status"],
 "host_available_physical_mib":h1.get("host_available_physical_mib"),
 "host_system_commit_headroom_mib":h1.get("host_system_commit_headroom_mib"),
 "provider_auto_execute":False,
 "provider_calls_performed":False,
 "store_sha256":store_hash,
 "protected_store_unchanged":True,
 "active_work_item_leases":0,
 "live_execution_authority_created":False,
 "new_genesis_created":False,
 "human_gate_created":False,
 "real_positive_worker_return_performed":False,
 "next":"REAL_WORKER_EXECUTION_CUSTODY_AND_PRIVACY_APPROVED_PROVIDER_ACTIVATION_FOR_EXACT_ELIGIBLE_CAPSULE",
}
FINAL.write_bytes((json.dumps(receipt,indent=2,sort_keys=True)+"\n").encode("utf-8"))
assert load(FINAL)==receipt
print(json.dumps({
 "checkpoint_path":str(FINAL),"checkpoint_sha256":sha(FINAL),
 "status":receipt["status"],"hive_pid":task["pid"],
 "hive_cycle":h1["cycle_sequence"],
 "catalog_ready":len(rows),"hive_capsules":plan["capsule_count"],
 "source_guard":guard["status"],"protected_store_sha256":store_hash,
 "host_available_mib":h1.get("host_available_physical_mib")
},sort_keys=True))
