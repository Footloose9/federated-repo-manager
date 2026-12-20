"""R183 existing R007 task four-stage executor with byte archives and cold receipts.

Owner-local process evidence, never Root issuer/Witness/registrar authority.
NO additional Task Scheduler job, watcher, agent, provider, or protected Root/PB write.
"""
from __future__ import annotations
import hashlib, importlib.util, json, msvcrt, os, subprocess, sys, time, uuid
from datetime import datetime,timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
RUNS=HERE/"runs"
LOCK=HERE/"R183_ACTIVE_RUN.lock"
PY=Path(r"C:\Python312\python.exe")
VERIFIER=HERE/"r183_independent_cold_verifier_r024.py"
VERIFIER_SHA="4AA1719ED4BD3DD220D1C266436CA69CB8FC5B02632E70F1364F20D524708BDC"
LAUNCHER=WORK/"ROOT_R007_LOCAL_AUTONOMY_PILOT_R001_20261105"/"R007_Run_LocalQA.cmd"
TASK="BlueprintGenesis-R007-LocalQA"
RUN_BUDGET_SECONDS=390
RESERVE_FOR_COLD=25
STAGE_LIMITS={"r160":335,"r142":40,"r176":40,"r177":40}
SCHEMA="BG_ROOT_R183_UNATTENDED_FOUR_STAGE_RAW_FINAL_V1"

# R038: exact pinned local deterministic change-trigger guard for original R183.
R038_NEED=WORK/"ROOT_R038_R007_PULSE_EVENT_DEMAND_GATE_20261111_D6M4"/"r038_r183_pulse_need_gate.py"
R038_NEED_SHA="0170FBEE92D01C8269C73D6805D498A05D82E8E65A90A1CBC8BE281338E34333"
def r038_need_source():
    src=read_bytes(R038_NEED,80000)
    need(sha(src)==R038_NEED_SHA,"R038_EXACT_NEED_SOURCE_CAS_REFUSED")
    spec=importlib.util.spec_from_file_location("r038_original_r183_selected_gate",R038_NEED)
    need(spec is not None and spec.loader is not None,"R038_GATE_LOADER_UNAVAILABLE")
    m=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=m
    spec.loader.exec_module(m)
    need(m.R183_HOME==HERE and m.R183_RUNS==RUNS and
         m.LATEST.parent==R038_NEED.parent,
         "R038_SELECTED_GATE_WRONG_CUSTODY_SCOPE")
    return m


# R041: optional finite Root-first recovery quantum, inside original R007
# task and existing R183 mutex. Independent failure never masks original QA.
R041_RECOVERY_SOURCE=WORK/"ROOT_R041_EXISTING_R007_LOCAL_RECOVERY_WORK_QUANTA_20261111_F8Q5"/"r041_root_local_recovery_quantum.py"
R041_RECOVERY_SHA="3A2CA84AA3C177705BE140C12FFC64F0E65485074BC534B63101D92FEB807BFD"
def r041_optional_bounded_quantum():
    try:
        src=read_bytes(R041_RECOVERY_SOURCE,50000)
        need(sha(src)==R041_RECOVERY_SHA,"R041_SOURCE_SHA_NOT_CURRENT")
        spec=importlib.util.spec_from_file_location(
            "r041_selected_original_r007_local_quantum",R041_RECOVERY_SOURCE)
        need(spec is not None and spec.loader is not None,
             "R041_ORIGINAL_SOURCE_NOT_IMPORTABLE")
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        need(module.HERE==R041_RECOVERY_SOURCE.parent and
             module.WORK==WORK and
             module.ALLOWED==("R160_CONFIG_PIN_DRIFT_DIAG",
                              "R177_HISTORICAL_REPO_ABSENCE_DIAG"),
             "R041_TWO_FIXED_LOCAL_WORK_SCOPES_MOVED")
        out=module.once()
        need(type(out) is dict and
             out.get("status") in (
               "PASS_R041_EXACT_ONE_SELECTED_READONLY_RECOVERY_QUANTUM",
               "PASS_R041_NO_DUE_UNCHANGED_RECOVERY_WORK")
             and out.get("root_native_accepted") is False
             and out.get("authority_effect")=="NONE"
             and out.get("new_diagnostic_executions") in (0,1),
             "R041_UNQUALIFIED_LOCAL_RECOVERY_RECEIPT")
        return {"status":out["status"],
             "kind":out.get("kind"),
             "new_diagnostic_executions":out["new_diagnostic_executions"],
             "receipt_sha256":out.get("receipt_sha256"),
             "root_native_accepted":False,"authority_effect":"NONE"}
    except Exception as e:
        # Optional evidence work is isolated. Original R038 gate and
        # original 4-stage R183 QA continue with their own strict verdict.
        return {"status":"HOLD_R041_OPTIONAL_WORK_SOURCE_OR_CUSTODY_UNQUALIFIED",
            "reason":type(e).__name__+":"+str(e)[:130],
            "new_diagnostic_executions":0,
            "root_native_accepted":False,"authority_effect":"NONE"}

# R009 optional stale R142 consumer refresh: no new TaskScheduler job, no
# full R183 child execution on R038 no-op, no Root/PB policy or work lease.
R009_R142_SOURCE=WORK/"ROOT_R009_R183_SELECTED_R142_SKIP_REFRESH_20261111_V7M2"/"r009_existing_R142_skip_freshness_refresh_r022.py"
R009_R142_SHA="CA5FF9309A5206A9FB294EA1D3093F54C37AFBF29BDEFFCC083D7502E63D2F17"
def r009_optional_r142_skip_refresh():
    try:
        source=read_bytes(R009_R142_SOURCE,55000)
        need(sha(source)==R009_R142_SHA,"R009_R142_SOURCE_PIN_MOVED")
        spec=importlib.util.spec_from_file_location(
            "r009_selected_existing_R142_skip_refresh",R009_R142_SOURCE)
        need(spec is not None and spec.loader is not None,
             "R009_R142_LOCAL_MODULE_NOT_IMPORTABLE")
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        result=module.maybe_refresh()
        need(type(result) is dict and
             result.get("status") in (
                "PASS_R009_EXISTING_R142_CURRENT_NO_SECOND_EXECUTION",
                "PASS_R009_EXISTING_R142_LOCAL_FRESHNESS_RESTORED_WITH_SEMANTIC_HOLD")
             and result.get("root_native_accepted") is False
             and result.get("authority_effect")=="NONE"
             and result.get("new_R142_observations") in (0,1),
             "R009_R142_OPTIONAL_RESULT_NOT_SOURCE_QUALIFIED")
        return result
    except Exception as exc:
        return {"status":"HOLD_R009_R142_SOURCE_OR_OBSERVATION_UNQUALIFIED",
          "reason":type(exc).__name__+":"+str(exc)[:160],
          "new_R142_observations":0,
          "root_native_accepted":False,"authority_effect":"NONE"}


# R029: use existing R176 and R028 under original R183/R038 R007 mutex.
# Recheck BOTH skip and completed-full branch after R176 may advance; preserve
# the original R038/R160/R177 HOLD and native authority boundaries.
R029_R176_R028=WORK/"ROOT_M001_R032_SELECTED_R028_ATOMIC_SEMANTIC_OBSERVATION_V2_20261116_F7Q5"/"r032_original_selected_R007_semantic_observation_v2.py"
R029_R176_R028_SHA="6E2EA05215897D3158982C45C97DC3EC25EE590D7082DB534023CB7FDBB3B531"
def r029_optional_r176_R028_skip_refresh():
    try:
        src=read_bytes(R029_R176_R028,22000)
        need(sha(src)==R029_R176_R028_SHA,
             "R029_SELECTED_SKIP_ORIGINAL_R176_R028_SOURCE_CHANGED")
        spec=importlib.util.spec_from_file_location(
             "r029_existing_selected_R183_R176_R028_skip_hook",R029_R176_R028)
        need(spec is not None and spec.loader is not None,
             "R029_SELECTED_SKIP_ORIGINAL_HOOK_NOT_IMPORTABLE")
        m=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=m;spec.loader.exec_module(m)
        need(m.HERE==R029_R176_R028.parent and m.W==WORK,
             "R029_SELECTED_R183_SOURCE_SCOPE_MISMATCH")
        result=m.maybe_refresh()
        need(type(result) is dict
             and result.get("status")==
                 "PASS_R032_ORIGINAL_R007_R176_V2_ATOMIC_DUAL_CLOCK"
             and result.get("original_R038_hold_unmodified") is True
             and result.get("root_native_accepted") is False
             and result.get("authority_effect")=="NONE",
             "R029_SELECTED_R183_OPTIONAL_CHILD_NOT_QUALIFIED")
        return result
    except Exception as exc:
        return {"status":"HOLD_R029_ORIGINAL_R176_R028_SOURCE_REFRESH_FAILED",
          "reason":type(exc).__name__+":"+str(exc)[:160],
          "original_R038_hold_unmodified":True,
          "root_native_accepted":False,"authority_effect":"NONE"}

# R010: existing R007/R183 selected-task optional current R177 L0 source read.
# Original R160 QA remains HOLD; source-qualified R177 may PASS without false R160 success.
R010_R177_SOURCE=WORK/"ROOT_R010_R183_SELECTED_R177_LOCAL_REFRESH_R001_20261111_M7H4"/"r010_existing_R007_source_pinned_R177_hourly_refresh.py"
R010_R177_SHA="9DEEDC190C6CC4B615D1859071E4A7F2278DEE6C6C23E3CD418820CDA96CB31A"
def r010_optional_current_r177_local_source():
    try:
        code=read_bytes(R010_R177_SOURCE,60000)
        need(sha(code)==R010_R177_SHA,"R010_R177_LOCAL_SOURCE_SHA_DRIFT")
        spec=importlib.util.spec_from_file_location(
          "r010_selected_r007_optional_current_r177",R010_R177_SOURCE)
        need(spec is not None and spec.loader is not None,
             "R010_SELECTED_CURRENT_R177_SOURCE_IMPORT_REFUSED")
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        need(module.HERE==R010_R177_SOURCE.parent
          and module.WORK==WORK
          and module.READER_SHA=="15DFE67078DD9A569D4AEEA42D4FC500AFD7E7D70D944025B645DC4BD6A323AF"
          and module.HELPER_SHA=="97519DD019088DC52C2E06350C16F87045E01B0A84C30A81FF2D4CDB2DE1CF2D",
          "R010_ORIGINAL_WORKSPACE_SOURCE_SCOPE_CHANGED")
        result=module.maybe_refresh()
        need(type(result) is dict and
          result.get("status") in (
           "PASS_R010_R177_CURRENT_NO_SECOND_EXECUTION",
           "PASS_R010_EXISTING_R007_R177_SOURCE_LOCAL_REFRESH_AUTOMATED")
          and type(result.get("new_R177_read_observations")) is int
          and result["new_R177_read_observations"] in (0,1)
          and result.get("original_R038_hold_unmodified") is True
          and result.get("root_native_accepted") is False
          and result.get("authority_effect")=="NONE",
          "R010_R177_CHILD_NOT_SOURCE_ONLY_QUALIFIED")
        return result
    except Exception as exc:
        return {"status":"HOLD_R010_SELECTED_CURRENT_R177_OPTIONAL_SOURCE",
          "reason":type(exc).__name__+":"+str(exc)[:160],
          "new_R177_read_observations":0,
          "original_R038_hold_unmodified":True,
          "root_native_accepted":False,"authority_effect":"NONE"}

# Current Work Index / C05 directory / existing R182 review receipt.
# Call only inside the incumbent R183 selected event process and mutex.
# Extra source evidence never changes R160/R177/R038 QA verdicts or Root authority.
R012_REVIEW_SOURCE=WORK/"ROOT_M001_R183_EVENT_CAUSAL_REVIEW_HOOK_R001_20261115_B7Q4"/"r001_current_index_directory_review_reentrant_hook.py"
R012_REVIEW_SHA="8076242CA6151458FDAFA0F6B80FDE90219893971766B2D308B33ABEE187AB29"
def r012_optional_current_source_review_reentry():
    try:
        require_source=read_bytes(R012_REVIEW_SOURCE,35000)
        need(sha(require_source)==R012_REVIEW_SHA,
             "R012_SELECTED_CURRENT_REVIEW_SOURCE_SHA_DRIFT")
        need(R012_REVIEW_SOURCE.parent.is_dir()
             and not R012_REVIEW_SOURCE.parent.is_symlink()
             and not R012_REVIEW_SOURCE.parent.is_junction(),
             "R012_REVIEW_OWNER_LOCAL_SCOPE_NOT_QUALIFIED")
        proc=subprocess.Popen(
            [str(PY),"-I","-B",str(R012_REVIEW_SOURCE),"run"],
            cwd=str(R012_REVIEW_SOURCE.parent),env=env(),
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            out,err=proc.communicate(timeout=48)
        except subprocess.TimeoutExpired as exc:
            safe_kill_tree(proc.pid)
            try:proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:proc.kill()
            raise Refused("R012_OPTIONAL_CURRENT_REVIEW_CHILD_TIMEOUT") from exc
        need(proc.returncode==0 and out and not err and len(out)<6000,
             "R012_OPTIONAL_REVIEW_CHILD_NONZERO_OR_STDERR")
        obj=json_obj(out.splitlines()[-1])
        need(obj.get("status")=="PASS_EXISTING_R183_OPTIONAL_REAL_EVENT_REVIEW_LOCAL_ONLY"
             and obj.get("authority_effect")=="NONE"
             and obj.get("root_native_accepted") is False
             and obj.get("worker_ack") is False
             and obj.get("external_workers")=="HOLD"
             and type(obj.get("local_event_count")) is int
             and type(obj.get("local_review_receipt_count")) is int
             and obj["local_event_count"]==obj["local_review_receipt_count"]
             and type(obj.get("new_receipts")) is int
             and 0<=obj["new_receipts"]<=obj["local_event_count"],
             "R012_CHILD_REVIEW_EVENT_CAUSAL_COUNTS_OR_AUTHORITY_INVALID")
        path=Path(obj.get("local_receipt_path",""))
        need(path.parent==R012_REVIEW_SOURCE.parent/"RUNS"
             and path.name.startswith("R183_LOCAL_REVIEW_")
             and sha(read_bytes(path,20000))==obj.get("local_receipt_sha256")
             and sha(read_bytes(R012_REVIEW_SOURCE,35000))==R012_REVIEW_SHA,
             "R012_REVIEW_RECEIPT_OR_SELECTED_SOURCE_CAS_DRIFT")
        return obj
    except Exception as exc:
        return {"status":"HOLD_EXISTING_R183_OPTIONAL_CURRENT_CAUSAL_REVIEW",
            "reason":type(exc).__name__+":"+str(exc)[:200],
            "root_native_accepted":False,"worker_ack":False,
            "external_workers":"HOLD","authority_effect":"NONE"}

class Refused(RuntimeError):pass
def need(p,code):
 if not p:raise Refused(code)
def now():return datetime.now(timezone.utc).isoformat()
def sha(raw):return hashlib.sha256(raw).hexdigest().upper()
def read_bytes(path:Path,maxbytes=250000):
 need(path.is_file() and not path.is_symlink() and not path.is_junction(),"SOURCE_MISSING_REPARSE:"+path.name)
 a=path.stat()
 need(a.st_nlink==1 and 0<a.st_size<=maxbytes,"SOURCE_SIZE_HARDLINK:"+path.name)
 b=path.read_bytes()
 need(len(b)==a.st_size and path.stat().st_mtime_ns==a.st_mtime_ns,"SOURCE_RACED:"+path.name)
 return b
def strict_pairs(pairs):
 v={}
 for k,value in pairs:
  need(k not in v,"JSON_DUPLICATE_KEY:"+k);v[k]=value
 return v
def json_obj(raw:bytes):
 obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=strict_pairs)
 need(isinstance(obj,dict),"JSON_OBJECT_REQUIRED")
 return obj
def atomic_json(path:Path,obj:dict):
 need(path.parent.is_dir() and path.parent.parent==RUNS
      and not path.parent.is_symlink() and not path.parent.is_junction()
      and not path.is_symlink() and not path.is_junction(),"JOURNAL_SCOPE_REFUSED")
 raw=(json.dumps(obj,indent=2,sort_keys=True,ensure_ascii=True)+"\n").encode("ascii")
 need(len(raw)<=250000,"JOURNAL_BYTES_UNBOUNDED")
 tmp=path.parent/("R183_PENDING_"+uuid.uuid4().hex+".tmp")
 with tmp.open("xb") as f:
  f.write(raw);f.flush();os.fsync(f.fileno())
 try:os.replace(tmp,path)
 finally:
  if tmp.exists():tmp.unlink()
 need(read_bytes(path,250000)==raw,"JOURNAL_COLD_READ_MISMATCH")
 return sha(raw)
def verifier_module():
 data=read_bytes(VERIFIER,55000)
 need(sha(data)==VERIFIER_SHA,"INDEPENDENT_COLD_VERIFIER_SOURCE_DRIFT")
 spec=importlib.util.spec_from_file_location("r183_qualified_cold_source",VERIFIER)
 need(spec is not None and spec.loader is not None,"VERIFIER_IMPORT_UNAVAILABLE")
 mod=importlib.util.module_from_spec(spec)
 spec.loader.exec_module(mod)
 return mod
def sources(mod):
 got={}
 required={k:(relative,pin) for k,relative,pin,_ in mod.STAGES}
 required.update(mod.DEPENDENCIES)
 for k,(relative,pin) in required.items():
  observed=sha(read_bytes(WORK/relative,250000))
  need(observed==pin,"EXISTING_STAGE_SOURCE_DRIFT:"+k)
  got[k]=observed
 need(len(got)==9,"UNEXPECTED_SOURCE_PIN_SET")
 return got
def task_observe():
 ps=(
  '$ErrorActionPreference="Stop";'
  '$t=Get-ScheduledTask -TaskName "BlueprintGenesis-R007-LocalQA";'
  '$q=Get-ScheduledTaskInfo -TaskName "BlueprintGenesis-R007-LocalQA";'
  '$a=@($t.Actions);if($a.Count -ne 1){throw "NOT_ONE_ACTION"};'
  '[ordered]@{state=[string]$t.State;execute=$a[0].Execute;arguments=$a[0].Arguments;'
  'workdir=$a[0].WorkingDirectory;last_run=$q.LastRunTime.ToUniversalTime().ToString("o");'
  'next_run=$(if($null -ne $q.NextRunTime){$q.NextRunTime.ToUniversalTime().ToString("o")}else{"EVENT_DRIVEN_NO_NEXT_TIME"});'
  'task_result=$q.LastTaskResult;limit=[string]$t.Settings.ExecutionTimeLimit}|ConvertTo-Json -Compress'
 )
 p=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",ps],
                  capture_output=True,stdin=subprocess.DEVNULL,timeout=20)
 need(p.returncode==0 and p.stdout.strip(),"TASK_READ_FAILED")
 o=json_obj(p.stdout.strip())
 # Operating under this original task action. An independent Windows
 # scheduler-created-process identity is NOT thereby cryptographically proved.
 need(o.get("state")=="Running" and o.get("execute","").lower()==r"C:\Windows\System32\cmd.exe".lower()
      and "ROOT_R007_LOCAL_AUTONOMY_PILOT_R001_20261105" in o.get("arguments","")
      and "R007_Run_LocalQA.cmd" in o.get("arguments","")
      and o.get("limit")=="PT7M","EXISTING_R007_TASK_IDENTITY_OR_STATE_CHANGED")
 launch=read_bytes(LAUNCHER,10000).decode("ascii")
 lines=launch.replace("\r\n","\n").splitlines()
 need(len(lines)==4 and lines[0]=="@echo off"
      and lines[1]=="REM R183 existing R007 single task action: full process evidence, no new scheduler."
      and lines[2]=='"C:\\Python312\\python.exe" -I -B "'+str(HERE/"r183_unattended_stage_runner_r024.py")+'" run'
      and lines[3]=="exit /b %errorlevel%", "R007_INSTALLED_LAUNCHER_CONTRACT_DRIFT")
 return o
def env():
 allow={"SYSTEMROOT","WINDIR","COMSPEC","PATH","USERPROFILE","LOCALAPPDATA",
        "APPDATA","TEMP","TMP","PROGRAMDATA","HOMEDRIVE","HOMEPATH","PUBLIC"}
 o={k:v for k,v in os.environ.items() if k.upper() in allow}
 o.update({"PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1",
           "GIT_TERMINAL_PROMPT":"0","PYTEST_ADDOPTS":"-p no:cacheprovider"})
 return o
def filesafe_run_directory(rid):
 need(RUNS.parent==HERE and not RUNS.is_symlink() and not RUNS.is_junction(),
      "RUN_ROOT_REPARSE")
 RUNS.mkdir(exist_ok=True)
 directory=RUNS/("R183_RUN_"+rid)
 directory.mkdir(exist_ok=False)
 need(not directory.is_symlink() and not directory.is_junction(),"NEW_RUN_REPARSE")
 return directory
def stage_journal(directory,body):
 return atomic_json(directory/"R183_JOURNAL.json",body)
def typed_out(raw):
 lines=[a for a in raw.splitlines() if a.strip().startswith(b"{")]
 need(lines,"CHILD_TYPED_OUTPUT_MISSING")
 return json_obj(lines[-1])
def archive_meta(path):
 need(path.is_file() and not path.is_symlink() and not path.is_junction(),"ARCHIVE_REPARSE_OR_MISSING")
 first=path.stat()
 need(first.st_nlink==1 and 0<=first.st_size<=2000000,"ARCHIVE_SIZE_OR_LINK")
 data=path.read_bytes()
 need(len(data)==first.st_size and path.stat().st_mtime_ns==first.st_mtime_ns,"ARCHIVE_RACED")
 return {"filename":path.name,"sha256":sha(data),"size":len(data)}
def safe_kill_tree(pid):
 # Exact previously spawned child PID only. taskkill /T avoids orphaned
 # pytest subprocesses in common timeout cases; no claim against parent loss.
 try:
  proc=subprocess.run(["taskkill.exe","/PID",str(pid),"/T","/F"],stdin=subprocess.DEVNULL,
     capture_output=True,timeout=12)
  return proc.returncode==0
 except (OSError,subprocess.SubprocessError):return False
def run_stage(directory,body,stage,deadline,mod):
 name,relative,pin,mode=stage
 need(sources(mod)==body["source_pins"],"SOURCE_CHANGED_BEFORE_STAGE")
 target=WORK/relative
 cap=min(STAGE_LIMITS[name],int(deadline-time.monotonic()-RESERVE_FOR_COLD))
 need(cap>=10,"R007_STAGE_GLOBAL_DEADLINE_TOO_CLOSE")
 stdout=directory/(name+".stdout.bin")
 stderr=directory/(name+".stderr.bin")
 started=now()
 body["stage_pending"]={"name":name,"state":"STARTING","started_utc":started,
                        "entry_sha256":pin,"timeout_limit_seconds":cap}
 body["status"]="HOLD_IN_PROGRESS"
 stage_journal(directory,body)
 command=[str(PY),"-I","-B",str(target),mode]
 rc=125;state="PROCESS_ERROR";reason="";pid=None
 with stdout.open("xb") as out,stderr.open("xb") as err:
  try:
   proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
      cwd=str(LAUNCHER.parent),env=env(),creationflags=subprocess.CREATE_NO_WINDOW)
   pid=proc.pid
   body["stage_pending"]["pid"]=pid
   body["stage_pending"]["state"]="STARTED"
   stage_journal(directory,body)
   try:
    rc=proc.wait(timeout=cap);state="FINISHED"
   except subprocess.TimeoutExpired:
    reason="TIMED_OUT_KILL_TREE_"+str(safe_kill_tree(proc.pid))
    try:proc.wait(timeout=7)
    except subprocess.TimeoutExpired:proc.kill()
    rc=124;state="TIMEOUT"
  except OSError as exc:
   reason="PROCESS_LAUNCH_ERROR:"+type(exc).__name__
  finally:
   out.flush();os.fsync(out.fileno())
   err.flush();os.fsync(err.fileno())
 output=archive_meta(stdout);error=archive_meta(stderr)
 parsed=None
 try:parsed=typed_out(read_bytes(stdout,2000000))
 except (Refused,ValueError,UnicodeError):parsed=None
 status=parsed.get("status") if type(parsed) is dict else "NO_TYPED_STATUS"
 if rc==0:
  need(type(parsed) is dict and parsed.get("authority_effect")=="NONE"
       and parsed.get("root_native_accepted") in (None,False)
       and parsed.get("Root_native_accepted") in (None,False)
       and parsed.get("native_Root_acceptance") in (None,False)
       and mod.acceptable(name,status),"ZERO_EXIT_WITHOUT_SOURCE_BOUND_SAFE_TYPED_RESULT:"+name)
 try:
  need(sources(mod)==body["source_pins"],"SOURCE_CHANGED_DURING_STAGE")
 except Refused:
  state="SOURCE_DRIFT";reason="SOURCE_CHANGED_DURING_STAGE"
 entry={"stage":name,"source_sha256":pin,
        "argv":[str(target),mode],"started_utc":started,"ended_utc":now(),
        "pid":pid,"exit_code":rc,"state":state,
        "timeout_limit_seconds":cap,"typed_status":status,
        "authority_effect":parsed.get("authority_effect") if parsed else "NOT_ESTABLISHED",
        "stdout":output,"stderr":error,
        "process_error":reason if reason else ("NONZERO_EXIT" if rc else "")}
 body["stage_records"].append(entry)
 body["stage_pending"]=None
 body["status"]=mod.classify(body["stage_records"])
 stage_journal(directory,body)
 return entry
def qa_custody(r160_record):
 root=WORK/"ROOT_R160_SELECTED_RELEASE_R159_20261109_K4P2"
 last=json_obj(read_bytes(root/"R160_LATEST_CURRENT_SOURCE_QA.json",25000))
 need(last.get("status")=="PASS_CURRENT_SELECTED_HEAD_FULL_QA_REEXECUTED"
     and last.get("authority_effect")=="NONE","R160_FRESH_QA_POINTER_NOT_PASS")
 path=Path(last["receipt_path"])
 need(path.parent==root/"qa_receipts","R160_QA_RECEIPT_LOCATION_WRONG")
 raw=read_bytes(path,35000)
 need(sha(raw)==last["receipt_sha256"],"R160_QA_RECEIPT_POINTER_SHA_DRIFT")
 qa=json_obj(raw)
 need(qa.get("status")==last["status"] and qa.get("test_exit")==0
      and qa.get("counts",{}).get("passed")==636
      and qa.get("log_sha256")==last["log_sha256"]
      and qa.get("authority_effect")=="NONE","R160_QA_RECEIPT_NOT_FRESH_PASS")
 st=datetime.fromisoformat(qa["test_started_at_utc"].replace("Z","+00:00"))
 en=datetime.fromisoformat(qa["test_ended_at_utc"].replace("Z","+00:00"))
 rs=datetime.fromisoformat(r160_record["started_utc"].replace("Z","+00:00"))
 re=datetime.fromisoformat(r160_record["ended_utc"].replace("Z","+00:00"))
 need(rs<=st<=en<=re,"R160_QA_RECEIPT_NOT_FROM_SHARED_RUN")
 log=Path(qa["log_path"])
 need(log.parent==root/"qa_logs" and sha(read_bytes(log,1000000))==qa["log_sha256"],
      "R160_QA_FULL_LOG_MISSING_OR_DRIFT")
 return {"path":str(path),"sha256":sha(raw),"log_sha256":qa["log_sha256"]}
def perform():
 need(sys.platform=="win32" and sys.argv[1:]==["run"],"R183_INSTALLED_R007_TASK_RUN_ONLY")
 need(not LOCK.is_symlink() and not LOCK.is_junction(),"TASK_MUTEX_REPARSE")
 mod=verifier_module()
 with LOCK.open("a+b") as lock:
  lock.seek(0)
  try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
  except OSError as exc:raise Refused("CONCURRENT_R183_TASK_EXECUTION") from exc
  try:
   started_at=now();deadline=time.monotonic()+RUN_BUDGET_SECONDS
   task=task_observe()
   gate=r038_need_source()
   try:gate_snapshot,gate_decision=gate.decide(mod)
   except Exception as ex:
    raise Refused("R038_PRE_STAGE_SOURCE_NEED_REFUSED:"+type(ex).__name__) from ex
   r041_optional=r041_optional_bounded_quantum()
   if gate_decision["run"] is False:
    r142_optional=r009_optional_r142_skip_refresh()
    r029_optional=r029_optional_r176_R028_skip_refresh()
    r177_local_optional=r010_optional_current_r177_local_source()
    r182_current_review_optional=r012_optional_current_source_review_reentry()
    print(json.dumps({"schema":"BG_ORIGINAL_ROOT_M001_R038_R007_PULSE_NEED_SKIP_V1",
       "R041_optional_owner_local_recovery":r041_optional,
       "R142_optional_freshness":r142_optional,
       "R176_R028_optional_freshness":r029_optional,
       "R177_source_local_optional":r177_local_optional,
       "R182_current_event_review_optional":r182_current_review_optional,
       "status":gate_decision["status"],
       "reason":gate_decision["reason"],
       "previous_known_R160_R177_HOLD_preserved":gate_decision.get("prior_hold_preserved",False),
       "original_R183_four_stages_started":False,
       "native_root_accepted":False,"authority_effect":"NONE"},sort_keys=True),flush=True)
    sys.exit(2 if gate_decision["status"].startswith("HOLD_") else 0)
   pins=sources(mod)
   runid=uuid.uuid4().hex
   directory=filesafe_run_directory(runid)
   body={"schema":"BG_ROOT_R183_STAGE_JOURNAL_V1",
         "run_id":runid,"status":"HOLD_STARTING", "started_at_utc":started_at,
         "task_observation":task,"source_pins":pins,"stage_pending":None,
         "stage_records":[],"r160_executed_this_run":True,
         "native_root_accepted":False,"authority_effect":"NONE"}
   stage_journal(directory,body)
   for stage in mod.STAGES:
    try:entry=run_stage(directory,body,stage,deadline,mod)
    except (Refused,OSError,ValueError) as ex:
     body["status"]="HOLD_STAGE_EXCEPTION"
     body["stage_exception"]=str(ex)[:250]
     stage_journal(directory,body)
     raise
    if entry["state"] not in ("FINISHED",) or time.monotonic()>deadline-RESERVE_FOR_COLD:
     body["status"]="HOLD_PROCESS_TIMEOUT_OR_SOURCE_DRIFT"
     stage_journal(directory,body)
     break
   body["status"]=mod.classify(body["stage_records"])
   stage_journal(directory,body)
   need(len(body["stage_records"])==4,"FOUR_STAGE_EXECUTION_INCOMPLETE")
   failed=[x["stage"] for x in body["stage_records"] if x["exit_code"]!=0]
   if failed:
    need(failed in (["r160","r177"],["r160"])
         and body["stage_records"][0]["typed_status"]=="R160_REFUSED"
         and body["stage_records"][3]["typed_status"]==("REFUSED_R177" if "r177" in failed else "PASS_R182_SOURCE_EVENT_RECEIVED_REVIEW_ONLY"),
         "R287_UNKNOWN_PROCESS_FAILURE_NOT_QUALIFIED_FOR_COLD_HOLD")
    qa={"status":"HOLD_R160_NO_QUALIFIED_QA_CUSTODY",
        "reason":"R160_REFUSED_SOURCE_PIN_OR_SELECTED_HEAD",
        "test_exit":None,"pass_claim":False,"authority_effect":"NONE"}
   else:
    qa=qa_custody(body["stage_records"][0])
   r182_current_review_optional=r012_optional_current_source_review_reentry()
   need(sources(mod)==pins,"FINAL_SOURCE_PIN_DRIFT")
   raw={"schema":SCHEMA,"run_id":runid,"classification":"OWNER_LOCAL_NOT_NATIVE_ROOT",
        "started_at_utc":started_at,"finished_at_utc":now(),
        "task_action_observed_running":task["state"]=="Running",
        "task_observation":task,"source_pins":pins,
        "stage_records":body["stage_records"],"stage_summary":body["status"],
        "r160_executed_this_run":True,"r160_qa_receipt":qa,
        "R182_current_event_review_optional":r182_current_review_optional,
        "journal_sha256":sha(read_bytes(directory/"R183_JOURNAL.json")),
        "Root_native_currentness":"NOT_ESTABLISHED",
        "native_root_accepted":False,"authority_effect":"NONE"}
   rawpath=directory/"R183_RAW_FINAL.json"
   need(not rawpath.exists(),"FINAL_RAW_ALREADY_EXISTS")
   with rawpath.open("xb") as f:
    rawbytes=(json.dumps(raw,indent=2,sort_keys=True)+"\n").encode()
    f.write(rawbytes);f.flush();os.fsync(f.fileno())
   need(sha(read_bytes(rawpath))==sha(rawbytes),"RAW_FINAL_COLD_PERSISTENCE_FAILURE")
   cold=subprocess.run([str(PY),"-I","-B",str(VERIFIER),"verify",runid],
       stdin=subprocess.DEVNULL,capture_output=True,env=env(),timeout=18)
   need(cold.returncode==0 and cold.stdout,"INDEPENDENT_COLD_PROCESS_REFUSED")
   cold_meta=json_obj(cold.stdout.splitlines()[-1])
   receipt=directory/"R183_COLD_VERIFIED.json"
   expected=sha(read_bytes(receipt,250000))
   need(expected==cold_meta.get("cold_receipt_sha256")
     and cold_meta.get("authority_effect")=="NONE"
     and cold_meta.get("run_id")==runid
     and cold_meta.get("status") in
       ("PASS_R183_INDEPENDENT_COLD_BYTES_AND_SOURCES_WITH_R142_HOLD",
        "PASS_OWNER_LOCAL_SUBPROCESS_EXECUTION_NOT_ROOT_NATIVE",
        "HOLD_R287_COLD_VERIFIED_R160_R177_SOURCE_FAILURES",
         "HOLD_R183_COLD_VERIFIED_R160_SOURCE_QUALITY_ONLY"),
     "COLD_SOURCE_RECEIPT_NOT_VERIFIED")
   try:
    need_record=gate.commit(mod,raw,json_obj(read_bytes(receipt,250000)),gate_snapshot)
   except Exception as ex:
    raise Refused("R038_ORIGINAL_COLD_POSTRUN_GATE_COMMIT_REFUSED:"+type(ex).__name__) from ex
   # R034: full-stage R176 can generate an event even when R038 chose run=True.
   # Reverify through the EXISTING R032 dual-clock source under the SAME R183
   # mutex AFTER the original independent cold receipt and R038 gate commit.
   # Never downgrade a R160/R142/R177 HOLD or manufacture a Root grant.
   if deadline-time.monotonic()>=60:
    r032_fullpath_optional=r029_optional_r176_R028_skip_refresh()
   else:
    r032_fullpath_optional={"status":"HOLD_R032_FULL_STAGE_NO_TIME_FOR_VERIFIED_SCAN",
      "root_native_accepted":False,"authority_effect":"NONE"}
   print(json.dumps({"status":cold_meta["status"],
        "R176_R028_full_stage_optional":r032_fullpath_optional,
        "R038_need_receipt_sha256":need_record["receipt_sha256"],
        "run_id":runid,"raw_final_sha256":sha(rawbytes),
        "cold_receipt_sha256":expected,
        "stage_exit_codes":[r["exit_code"] for r in body["stage_records"]],
        "r142_semantic_status":body["stage_records"][1]["typed_status"],
        "Root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True))
   # A typed, cold-verified failure is durable useful source telemetry,
   # but NEVER a successful Task Scheduler exit or native Root grant.
   if failed:
    need(cold_meta["status"]==("HOLD_R287_COLD_VERIFIED_R160_R177_SOURCE_FAILURES" if "r177" in failed else "HOLD_R183_COLD_VERIFIED_R160_SOURCE_QUALITY_ONLY"),
         "FAILURE_SOURCE_QA_REFUSED_NOT_PASSED")
    sys.exit(2)
   need(all(r["state"]=="FINISHED" and r["exit_code"]==0
       for r in body["stage_records"]),"DOWNSTREAM_NONZERO_CANNOT_BE_MASKED")
  finally:
   lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
def main():
 try:perform()
 except (Refused,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
  print(json.dumps({"status":"REFUSED_R183_FOUR_STAGE_RUN",
        "reason":str(exc)[:250],"authority_effect":"NONE"},sort_keys=True))
  sys.exit(2)
if __name__=="__main__":main()
