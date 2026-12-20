"""R163 one-shot source-verified Root owner-local work discovery.

Indexes immediate work directories and direct ROOT_WORK.json only, without
promoting any historical item into live work, lease, grant, Root authority
or native Librarian custody. Reuses R162's frozen historical DAG as a distinct
source, not an authorization source. Does not edit the selected Root source,
existing R142/R160/R162 outputs, PB or Root protected Stores.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import importlib.util as _capacity_import, hashlib as _capacity_hash
_capacity_path=Path(__file__).resolve().parent/'r247_contract_resource.py'
_capacity_raw=_capacity_path.read_bytes()
if _capacity_hash.sha256(_capacity_raw).hexdigest().upper()!='CE71CD2C7EE90DCD8814E32A6C4AFD2B764DA6466C3BFE355E83C4B71C04000D':raise RuntimeError('CAPACITY_SOURCE_DRIFT')
_capacity_spec=_capacity_import.spec_from_file_location('r247_contract_resource_pinned',_capacity_path)
_capacity=_capacity_import.module_from_spec(_capacity_spec)
exec(compile(_capacity_raw,str(_capacity_path),'exec'),_capacity.__dict__)

WORK = Path(r"C:\Users\iamhu\Documents\ChatGPT\Root Brain\work")
HERE = Path(__file__).resolve().parent
REPO = Path(r"C:\Users\iamhu\.codex\worktrees\r005-greenfield-source-owner-adoption\ROOT_TARGET_FIRST_RECONSTRUCTION_R002_GREENFIELD_WORKTREE_20261105")
EXPECTED_HEAD = "24a3e40fab29c810dadd56f9ffd870d9217785a4"
PREFIX = "BG_R163_GLOBAL_DIRECT_ROOT_WORK_INDEX_V1"
INPUTS = {
  "R162_HISTORICAL_DAG": (
    WORK / "ROOT_R162_BACKLOG_RECONCILIATION_CANDIDATE_20261109_T7Q4" / "R162_BACKLOG_RECONCILED_V2.json",
    "00CE76F5F9013204894A0BCE8D2742C8EC448E3242420336C72BFAEB1BE930B5"),
  "R160_TESTED_SOURCE_QA": (
    WORK / "ROOT_R160_SELECTED_RELEASE_R159_20261109_K4P2" / "R160_FINAL_SELECTED_QA_AND_CONSUMER_ACCEPTANCE.json",
    "09DB00E8F7D69B681A241C25869557D060B7560A33C216DC37F276E6503BD271"),
  "R020_AUTOMATION_OBSERVATION": (
    WORK / "ROOT_GLOBAL_CONVERGENCE_SYNTHESIS_R001_20261109" / "R020_LOCAL_AUTOMATION_FINAL_CHECKPOINT.json",
    "7E4C000BD4BE3DE1CC1A1615E03D050F1BD6BE80F9579A0B5EE935C8562A37EC"),
  "R137_RELEASE_STAGE": (
    WORK / "ROOT_R137_AUTH_GATED_35TOOL_RELEASE_CANDIDATE_20261109_Q5M8" / "R137_ACTUAL_STAGING_COLD_REENTRY.json",
    "119D5488C5E910395B9CFFF72AA052BF0854C69B4A1CB2BD9260421CE804BF0C"),
  "R018_ANDROID_SECURITY": (
    WORK / "ROOT_WITNESS_CUBE_R009_20261109" / "R018_NEGATIVE_SECURITY_PASS_CHECKPOINT_20261110.md",
    "69E6C05BE87F8822AB62A94DDF2313FF449ACABC9A92B61A802850A00F3D2C7B"),
}
INDEX = HERE / "R163_SOURCE_VERIFIED_WORK_INDEX.json"
SUMMARY = HERE / "R163_OPERATIONAL_COVERAGE_SUMMARY.json"
MAX_CONTRACT_BYTES = 262144
MAX_WORK_DIRS = 3000  # historical threshold; resource budget governs current scans

def source_memory_budget():
    # Windows reports actual available/total physical bytes; no API or
    # work-directory fixed ceiling and no network telemetry.
    import ctypes
    from ctypes import wintypes
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_=[("dwLength",wintypes.DWORD),("dwMemoryLoad",wintypes.DWORD),
        ("ullTotalPhys",ctypes.c_ulonglong),
        ("ullAvailPhys",ctypes.c_ulonglong),
        ("ullTotalPageFile",ctypes.c_ulonglong),
        ("ullAvailPageFile",ctypes.c_ulonglong),
        ("ullTotalVirtual",ctypes.c_ulonglong),
        ("ullAvailVirtual",ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual",ctypes.c_ulonglong)]
    s=MEMORYSTATUSEX();s.dwLength=ctypes.sizeof(s)
    require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))!=0,
      "WORKDIR_PHYSICAL_MEMORY_SAMPLE_UNAVAILABLE")
    require(s.ullTotalPhys>0 and 0<s.ullAvailPhys<=s.ullTotalPhys,
      "WORKDIR_UNQUALIFIED_MEMORY_SAMPLE")
    return {"available_bytes":int(s.ullAvailPhys),
      "total_bytes":int(s.ullTotalPhys)}
def workdir_capacity_guard(entries,memory=None):
    require(isinstance(entries,list),"WORKDIR_LIST_NOT_VERIFIED")
    projected=sum(_capacity.path_growth(p) for p in entries)+sys.getsizeof(entries)
    obs=_capacity.memory() if memory is None else memory
    require(type(obs)==dict and all(k in obs for k in ("physical","commit","page","low")),"WORKDIR_RESOURCE_SAMPLE_INVALID")
    b=_capacity.demand_ok(projected,obs)
    return {"count":len(entries),"projected_peak_bytes":projected,"available_physical_bytes":b["available_physical_bytes"],"available_commit_bytes":b["available_commit_bytes"],"capacity_source":"LIVE_WINDOWS_PHYSICAL_COMMIT_AND_PRESSURE" if memory is None else "SUPPLIED_TEST_OBSERVATION","fixed_3000_directory_gate":False,"fixed_physical_reserve":False,"status":"PASS_RESOURCE_GROUNDED_WORKDIR_CAPACITY"}

def h(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()

def require(test: bool, code: str) -> None:
    if not test: raise RuntimeError(code)

def pairs(items):
    obj = {}
    for k, v in items:
        require(k not in obj, "DUPLICATE_JSON_PROPERTY")
        obj[k] = v
    return obj

def sha_file(path: Path, expected: str) -> bytes:
    require(path.is_file() and not path.is_symlink(), "SOURCE_NOT_REGULAR:" + path.name)
    stat0 = path.stat()
    require(0 < stat0.st_size <= 4000000, "SOURCE_TOO_LARGE:" + path.name)
    raw = path.read_bytes()
    stat1 = path.stat()
    require(stat0.st_size == stat1.st_size and stat0.st_mtime_ns == stat1.st_mtime_ns,
            "SOURCE_MUTATED_DURING_READ:" + path.name)
    require(h(raw) == expected, "PIN_MISMATCH:" + path.name)
    return raw

def head_status():
    require(REPO.is_dir(), "ROOT_SELECTED_REPO_UNAVAILABLE")
    head = subprocess.run(["git","-C",str(REPO),"rev-parse","HEAD"],
                          capture_output=True,text=True,timeout=10,check=True).stdout.strip()
    dirty = subprocess.run(["git","-C",str(REPO),"status","--porcelain"],
                           capture_output=True,text=True,timeout=15,check=True).stdout.strip()
    return head, not bool(dirty)

def directory_names(root=None):
    actual=WORK if root is None else Path(root)
    return _capacity.directory_paths(actual,exclude=HERE if actual==WORK else None)

def record_dir(folder: Path) -> dict:
    info = folder.stat()
    base = {
        "directory": folder.name,
        "directory_modified_at_utc": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat().replace("+00:00","Z"),
        "effect_authority": "NONE",
        "native_task_or_lease": False,
        "selection_status": "INDEX_ONLY_UNADMITTED",
    }
    if folder.is_symlink() or (hasattr(folder,"is_junction") and folder.is_junction()):
        return {**base,"contract_status":"DIRECTORY_REPARSE_REFUSED"}
    contract = folder / "ROOT_WORK.json"
    if not contract.exists():
        return {**base,"contract_status":"NO_DIRECT_ROOT_WORK"}
    if contract.is_symlink() or not contract.is_file():
        return {**base,"contract_status":"DIRECT_CONTRACT_NOT_REGULAR"}
    st0 = contract.stat()
    if st0.st_size == 0:
        return {**base,"contract_status":"CONTRACT_SIZE_REFUSED","contract_size":st0.st_size}
    try:
        raw = _capacity.exact_read(contract)
        _capacity.before_parse(raw)
        st1 = contract.stat()
        require(st0.st_size == st1.st_size and st0.st_mtime_ns == st1.st_mtime_ns,
                "CONTRACT_CHANGED_DURING_SCAN")
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs)
        require(isinstance(obj, dict), "CONTRACT_NOT_OBJECT")
        schema = obj.get("schema")
        require(isinstance(schema,str) and 0 < len(schema) <= 160, "CONTRACT_SCHEMA_INVALID")
        declared_id=obj.get("work_id")
        if not isinstance(declared_id,str) or not declared_id or len(declared_id)>200:
            declared_id=None
        priority=obj.get("priority")
        if not isinstance(priority,str) or len(priority)>80: priority=None
        native_claim=any(obj.get(k) is True for k in (
            "native_acceptance","native_root_accepted","root_native_accepted",
            "claims_root_native_acceptance"))
        status="SOURCE_HASH_VERIFIED_UNADMITTED"
        return {**base,"contract_status":status, "contract_sha256":h(raw),
                "contract_bytes":len(raw),"contract_schema":schema,
                "declared_work_id_untrusted":declared_id,
                "declared_priority_untrusted":priority,
                "untrusted_native_acceptance_claim_present":native_claim}
    except (_capacity.ResourceDeferred, MemoryError) as e:
        return {**base,"contract_status":"CONTRACT_RESOURCE_DEFERRED_UNADMITTED","retryable_resource_condition":True,"reason_code":str(e)[:100] or "MEMORY_ALLOCATION_FAILED"}
    except OSError as e:
        return {**base,"contract_status":"CONTRACT_READ_DEFERRED_UNADMITTED","reason_code":type(e).__name__}
    except (UnicodeError, ValueError, RuntimeError, TypeError, RecursionError) as e:
        return {**base,"contract_status":"CONTRACT_INVALID_UNADMITTED",
                "reason_code":str(e)[:100]}

def exclusive_json(path: Path, value: dict) -> str:
    require(not path.exists(), "DUPLICATE_OUTPUT_REFUSED:" + path.name)
    raw=(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode("ascii")
    with path.open("xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    require(h(path.read_bytes()) == h(raw), "OUTPUT_COLD_READBACK_DRIFT")
    return h(raw)

def main():
    require(not INDEX.exists() and not SUMMARY.exists(), "R163_ALREADY_EXISTING_OUTPUTS")
    head0, clean0 = head_status()
    require(head0==EXPECTED_HEAD and clean0, "SELECTED_SOURCE_CHANGED_OR_DIRTY")
    incoming={role:sha_file(path,pin) for role,(path,pin) in INPUTS.items()}
    historical=json.loads(incoming["R162_HISTORICAL_DAG"])
    tested=json.loads(incoming["R160_TESTED_SOURCE_QA"])
    require(len(historical["items"])==15 and historical["dependency_edges"]==32,
            "R162_POPULATION_NOT_15_AND_32")
    require(tested.get("R160_QA_passed")==636 and
            tested.get("selected_source_head") != head0,
            "R160_LATEST_TESTED_HEAD_UNEXPECTED")
    before=directory_names()
    records=[]
    for x in before:
        row=record_dir(x)
        _capacity.demand_ok(_capacity.record_growth(row))
        records.append(row)
    after=directory_names()
    require([p.name for p in before] == [p.name for p in after],
            "ROOT_WORK_DIRECTORY_POPULATION_CHURN")
    head1,clean1=head_status()
    require(head1==head0 and clean1,"SELECTED_SOURCE_CHANGED_DURING_SCAN")
    require(all(h(sha_file(path,pin))==pin for path,pin in INPUTS.values()),
            "UPSTREAM_SOURCE_CHANGED_AFTER_SCAN")
    counts=dict(sorted(collections.Counter(x["contract_status"] for x in records).items()))
    schemas=dict(sorted(collections.Counter(x.get("contract_schema") for x in records
                                if x.get("contract_schema")).items()))
    contract_records=[r for r in records if r["contract_status"]=="SOURCE_HASH_VERIFIED_UNADMITTED"]
    historical_id_set={r.get("declared_work_id_untrusted") for r in contract_records
                       if r.get("declared_work_id_untrusted")}
    duplicates={k:v for k,v in collections.Counter(
        r["declared_work_id_untrusted"] for r in contract_records
        if r["declared_work_id_untrusted"]).items() if v>1}
    observed_time=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    index={
        "schema":PREFIX,
        "captured_utc":observed_time,
        "classification":"OWNER_LOCAL_READ_ONLY_DISCOVERY_NOT_READY_WORK",
        "selected_root_source_head":head0,
        "selected_root_source_clean_at_start_and_end":True,
        "current_selected_root_source_qa":"NOT_ESTABLISHED_FOR_THIS_HEAD",
        "historical_r160_tested_head":tested["selected_source_head"],
        "historical_r160_tested_count":636,
        "historical_r162_dag_packages":len(historical["items"]),
        "historical_r162_dag_links":historical["dependency_edges"],
        "historical_r162_source_currentness":"STALE_RELATIVE_TO_SELECTED_ROOT_HEAD",
        "untrusted_claims_do_not_confer_authority":True,
        "ready_work_offers_not_read_by_scanner":True,
        "sources":{role:{"relative_path":str(path.relative_to(WORK)),
                         "sha256":pin} for role,(path,pin) in INPUTS.items()},
        "root_work_directory_count":len(records),
        "direct_root_work_count":sum(1 for r in records if r["contract_status"]!="NO_DIRECT_ROOT_WORK"),
        "verified_contract_count":len(contract_records),
        "status_counts":counts,
        "schema_counts":schemas,
        "duplicate_declared_work_ids_untrusted":duplicates,
        "historical_contract_declared_work_id_count":len(historical_id_set),
        "records":records,
        "authority_effect":"NONE",
        "root_native_accepted":False,
        "PB_native_accepted":False,
        "protected_root_or_pb_store_mutated":False,
        "no_dispatch_or_retirement":True,
    }
    index_hash=exclusive_json(INDEX,index)
    summary={
        "schema":"BG_R163_OWNER_LOCAL_GLOBAL_WORK_COVERAGE_SUMMARY_V1",
        "captured_utc":observed_time,
        "status":"PASS_SOURCE_VERIFIED_TOPLEVEL_GLOBAL_WORK_DISCOVERY",
        "full_index":"R163_SOURCE_VERIFIED_WORK_INDEX.json",
        "full_index_sha256":index_hash,
        "selected_source_head":head0,
        "selected_source_clean":True,
        "latest_r160_qa_source_current":False,
        "r160_qa_source_head":tested["selected_source_head"],
        "top_level_directories_without_self":len(records),
        "verified_direct_work_contracts":len(contract_records),
        "invalid_or_refused_contracts":sum(v for k,v in counts.items()
                                         if k not in ("NO_DIRECT_ROOT_WORK","SOURCE_HASH_VERIFIED_UNADMITTED")),
        "contract_status_counts":counts,
        "distinct_contract_schemas":len(schemas),
        "r162_historical_packages":len(historical["items"]),
        "r162_historical_links":historical["dependency_edges"],
        "r162_current_source_aligned":False,
        "next_integrable_boundary":"SOURCE_OWNER_CAN_IMPORT_HASH_PINNED_INDEX_AS_READONLY_OBSERVATION_AFTER_REPIN_CURRENT_SELECTED_ROOT_CONSUMER",
        "not_claimed":"889 directories or 75 contracts equal 889/75 native tasks or authorized work",
        "authority_effect":"NONE",
        "root_native_accepted":False,"protected_effects":False,
        "rollback":"Delete this isolated R163 directory only after preserving receipts; no selected source/Store changed.",
    }
    sum_hash=exclusive_json(SUMMARY,summary)
    print(json.dumps({"status":summary["status"],"index_sha256":index_hash,
                      "summary_sha256":sum_hash,"selected_head":head0,
                      "directory_count":len(records),
                      "verified_contracts":len(contract_records),
                      "contract_status_counts":counts,
                      "distinct_schemas":len(schemas),
                      "r162_historical_packages":15,
                      "authority_effect":"NONE"},sort_keys=True))

def observation_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")

def verify_generation_observation(scan_state, generation_raw, gen, scan_completed_utc, now, schema):
    """Bind an actual scan to unchanged generation bytes; no authority or timestamp restamp."""
    def parse_stamp(v):
        t=datetime.fromisoformat(v.replace("Z","+00:00"))
        require(t.tzinfo is not None,"OBSERVATION_UNAWARE_TIME")
        return t
    require(scan_state["captured_utc"]==scan_completed_utc,"OBSERVATION_SCAN_TIME_RESTAMP")
    observed=parse_stamp(scan_completed_utc);created=parse_stamp(gen["captured_utc"])
    require(now.tzinfo is not None and -45<=(now-observed).total_seconds()<=720 and created<=now,"OBSERVATION_STALE_OR_FUTURE")
    for v in (scan_state,gen):
        require(v["schema"]==schema and v["authority_effect"]=="NONE" and v["root_dispatch_performed"] is False and v["native_root_accepted"] is False and v["root_protected_effects"]==v["pb_protected_effects"]==0 and v["selected_root_git"]["tracked_clean"] is True,"OBSERVATION_AUTHORITY")
        records=v["contract_records"]
        require(type(records) is list and type(v["source_verified_contract_count"]) is int and len(records)==v["source_verified_contract_count"] and all(r["admission"]=="INDEX_ONLY_UNADMITTED" for r in records),"OBSERVATION_COUNT")
        pairs=[(r["folder"],r["contract_sha256"]) for r in records]
        require(pairs==sorted(pairs) and len({k.casefold() for k,d in pairs})==len(pairs),"OBSERVATION_RECORD_GRAIN")
        fp=h(observation_json({"source_head":v["selected_root_git"]["head"],"contracts":pairs,"r174_status":v["r174"]["status"],"r174_manifest_sha":v["r174"]["source_manifest_sha256"],"r142_known_r174":v["existing_R142_delivery_observer"].get("candidate_known_in_fixed_r142_sources"),"duplicates":v["duplicate_declared_ids_untrusted"]}))
        require(fp==v["fingerprint_sha256"],"OBSERVATION_FINGERPRINT")
    require(scan_state["fingerprint_sha256"]==gen["fingerprint_sha256"] and scan_state["contract_records"]==gen["contract_records"] and scan_state["selected_root_git"]==gen["selected_root_git"],"OBSERVATION_MIXED_GENERATION")
    return {"schema":"BG_ROOT_R176_FRESH_GENERATION_OBSERVATION_V1","status":"PASS_FRESH_SCAN_BOUND_TO_EXACT_GENERATION","generation_snapshot_sha256":h(generation_raw),"generation_fingerprint_sha256":gen["fingerprint_sha256"],"generation_created_utc":gen["captured_utc"],"scan_completed_utc":scan_completed_utc,"observation_utc":now.isoformat(),"contract_set_sha256":h(observation_json([(r["folder"],r["contract_sha256"]) for r in gen["contract_records"]])),"contracts":len(gen["contract_records"]),"selected_head":gen["selected_root_git"]["head"],"dispatch_evidence":"NOT_ESTABLISHED","native_root_accepted":False,"authority_effect":"NONE"}

if __name__=="__main__": main()
