"""Original M001 reusable source-pinned R176 semantic + M060 shadow pulse stage.

Candidate to append under the ONE selected Root reconciliation pulse, ONLY
after its mandatory stages pass. Does not install a scheduler, mutate Root or
PB protected stores, or confer native C04/C05 Librarian/Registry acceptance.

Generations are immutable compressed packages addressed by exact R176 source
SHA. One bounded source-stable capture -> original H3M7/PB R005 semantic
compile -> original M060 disposable ACK -> cold-verified package and pointer.
"""
from __future__ import annotations
from datetime import datetime,timezone
from pathlib import Path
from hashlib import sha256
import contextlib,importlib.util,io,json,msvcrt,os,re,sys,tempfile,zipfile

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
H3M7=WORK/"ROOT_R176_SEMANTIC_LIVE_GENERATION_JOIN_R001_20261111_H3M7"
M060=WORK/"ROOT_M060_LIBRARIAN_ACK_CANDIDATE_R001_20261104"/"librarian_ack_candidate.py"
ENGINE=H3M7/"r002_persistent_source_semantic_overlay.py"
R176=WORK/"ROOT_R176_AUTOMATED_LOCAL_EVIDENCE_INTAKE_20261109_D6P4"/"R176_LATEST_AUTOMATIC_INTAKE.json"
STORAGE=HERE/"GENERATIONS"
POINTER=HERE/"R001_LATEST_SEMANTIC_SHADOW.json"
LOCK=HERE/"r001_semantic_stage.lock"
SCHEMA="BG_ORIGINAL_ROOT_R176_EXISTING_PULSE_SEMANTIC_M060_STAGE_R001"
PIN={"engine":"8D098628F6AA776D1070AE0D8B6C6B9795B6A2C26241C301D63767163531B803",
 "m060":"F6BF3F2BA32E0FECA04EE4FDA17576CDE7F7EEA8CC1F572BEF5A61631959F97D",
 "prior":"9A2886C99A4C92690E1AE93E34CB3B79662E21DB42EBCB373B875629FF2C4153"}
MAX_PACKAGES=512
MAX_STORAGE_BYTES=900*1024*1024
MAX_PACKAGE_BYTES=12*1024*1024
MAX_ARCHIVE_MEMBER_BYTES=4*1024*1024
ARCHIVE_FILES={"source.json","index.json","index_receipt.json",
               "m060_ledger.json","m060_ack.json","stage_receipt.json"}
CONSUMER="ORIGINAL_ROOT_M001_R176_SEMANTIC_R005_M060_STAGED_B9F6"
SCOPE="ROOT_R176_SEMANTIC_EXISTING_PULSE_STAGE_R001_B9F6_DISPOSABLE"
class Hold(ValueError):pass
def need(good,reason):
 if not good:raise Hold(reason)
def sha(raw):return sha256(raw).hexdigest().upper()
def utc():return datetime.now(timezone.utc).isoformat(timespec="seconds")
def canon(value):return (json.dumps(value,sort_keys=True,separators=(",",":"),
                                 ensure_ascii=True,allow_nan=False)+"\n").encode("ascii")
def strict(raw):
 def pairs(values):
  out={}
  for k,v in values:
   need(k not in out,"DUPLICATE_JSON_KEY");out[k]=v
  return out
 return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=pairs,
                    parse_constant=lambda _:(_ for _ in ()).throw(Hold("NONFINITE_JSON")))
def stable(path,cap=MAX_ARCHIVE_MEMBER_BYTES):
 need(path.is_file() and not path.is_symlink()
      and not getattr(path,"is_junction",lambda:False)(),
      "NONREGULAR_SOURCE:"+path.name)
 st=path.stat();need(st.st_nlink==1 and 0<st.st_size<=cap,
                      "SOURCE_SIZE_OR_HARDLINK:"+path.name)
 raw=path.read_bytes();end=path.stat()
 need(st.st_size==len(raw)==end.st_size and st.st_mtime_ns==end.st_mtime_ns,
      "SOURCE_MOVED_DURING_READ:"+path.name)
 return raw
def pin(path,digest):
 raw=stable(path)
 need(sha(raw)==digest,"DONOR_SOURCE_PIN_DRIFT:"+path.name)
 return raw
def module(path,name):
 sp=importlib.util.spec_from_file_location(name,path)
 need(sp and sp.loader,"SOURCE_PYTHON_MODULE_UNAVAILABLE")
 m=importlib.util.module_from_spec(sp);sys.modules[name]=m;sp.loader.exec_module(m)
 return m
def donors():
 pin(ENGINE,PIN["engine"]);pin(M060,PIN["m060"])
 h=module(ENGINE,"m001_existing_H3M7_semantic_stage_b9f6")
 m=module(M060,"m001_existing_original_M060_semantic_stage_b9f6")
 donor,old=h.load_original()
 need(sha(stable(h.OLD))==PIN["prior"]
      and old["root_native_accepted"] is False,"ORIGINAL_SEMANTIC_SOURCE_CHANGED")
 return h,m,donor,old
def source_validate(raw,expected=None):
 need(len(raw)<=2097152 and len(raw)>0,"R176_SOURCE_SIZE_INVALID")
 digest=sha(raw)
 if expected is not None:need(digest==expected,"R176_SOURCE_EXACT_SHA_CHANGED")
 j=strict(raw)
 need(j["schema"]=="BG_ROOT_R176_AUTOMATED_READONLY_EVIDENCE_INTAKE_V1"
      and j["status"]=="PASS_AUTOMATIC_READONLY_DISCOVERY_AND_ALLOWLISTED_TEST_VERIFICATION"
      and j["native_root_accepted"] is False
      and j["root_dispatch_performed"] is False
      and j["authority_effect"]=="NONE","R176_SOURCE_AUTHORITY_OR_SCHEMA_FALSE")
 rows=j["contract_records"]
 need(type(rows) is list and len(rows)==j["source_verified_contract_count"]
      and 0<len(rows)<=4096,"R176_SOURCE_COUNT_CONFLICT")
 seen=set()
 for x in rows:
  name=x["folder"]
  need(type(name) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,179}",name)
       and name not in seen and x["admission"]=="INDEX_ONLY_UNADMITTED"
       and type(x["contract_sha256"]) is str
       and re.fullmatch(r"[A-Fa-f0-9]{64}",x["contract_sha256"]),
       "R176_SOURCE_ROW_INVALID")
  seen.add(name)
 return j,digest
def build(raw,h,donor,old):
 j,digest=source_validate(raw)
 # Original H3M7 read_r176() expects a named source preimage; validate
 # selected source object and all effect restrictions in one original method.
 with tempfile.TemporaryDirectory(dir=HERE,prefix="r176_validated_") as tmp:
  path=Path(tmp)/"exact_r176.json";path.write_bytes(raw)
  checked=h.read_r176(digest,source_path=path)
  compiled,counts=h.derive(checked,donor,old,digest)
 out=h.canon(compiled)
 need(donor.verify_candidate(compiled),"ORIGINAL_LIBRARIAN_INDEX_INVALID")
 need(compiled["root_native_accepted"] is False
      and compiled["native_librarian_ack"]=="NOT_ESTABLISHED"
      and compiled["owner_codebook_adopted"] is False
      and compiled["semantic_index"]["authoritative_registry"] is False,
      "DERIVED_SEMANTIC_NATIVE_OVERCLAIM")
 orig={x["object_ref"]:set(x["concept_refs"]) for x in
      old["semantic_index"]["object_bindings"]}
 nxt={x["object_ref"]:set(x["concept_refs"]) for x in
      compiled["semantic_index"]["object_bindings"]}
 need(len(orig)==340 and set(orig).issubset(nxt)
      and all(values.issubset(nxt[key]) for key,values in orig.items()),
      "ORIGINAL_340_OBJECTS_OR_CLASSIFICATIONS_LOST")
 need(counts["r176_record_count"]==len(j["contract_records"])
      and counts["union_object_count"]==len(nxt)
      and counts["total_concept_count"]==len(compiled["semantic_index"]["concepts"])
      and counts["original_owner_numeric_codes_assigned"]==0,
      "SEMANTIC_COUNTS_OR_CODEBOOK_UNQUALIFIED")
 need(all(not x["classification_coordinates"] for x in
      compiled["semantic_index"]["concepts"]), "NUMERIC_CODEBOOK_INVENTED")
 rec={"schema":"BG_ROOT_H3M7_REUSED_R176_SEMANTIC_PULSE_R001",
      "status":"PASS_SOURCE_GENERATION_SEMANTIC_READ_MODEL",
      "source_sha256":digest,"index_sha256":sha(out),
      "source_capture_utc":j["captured_utc"],
      "selected_main_ref":compiled["source_main_ref"],
      "index_ref":compiled["index_ref"],
      "counts":counts,"original_340_identities_and_facets_preserved":True,
      "original_numeric_dewey_codebook_adopted":False,
      "source_global_complete":False,
      "source_live_currentness_at_future_time":False,
      "native_librarian_ack":False,"root_native_accepted":False,
      "authority_effect":"NONE"}
 return j,compiled,out,rec
def descriptor(index,source_digest,m):
 return {"schema":m.SCHEMA,
 "artifact_id":sha(index),"artifact_sha256":sha(index),
 "producer":"ORIGINAL_M001_H3M7_PBR005_SEMANTIC_EXISTING_PULSE_B9F6",
 "consumer":CONSUMER,"delivery_state":"DELIVERED_VERIFIED",
 "generation":strict(index)["index_ref"],
 "main_ref":strict(index)["source_main_ref"],
 "collision_scope":SCOPE,
 "source_ref":"IMMUTABLE_R176_GENERATION_SHA256:"+source_digest,
 "source_sha256":source_digest,
 "authority_effect":"NONE","root_native_accepted":False}
def make_ack(index,source_digest,m):
 desc=descriptor(index,source_digest,m)
 with tempfile.TemporaryDirectory(dir=HERE,prefix="m060_ledger_") as tmp:
  ledger=Path(tmp)/"ledger.json"
  target=m.LibrarianAckCandidate(ledger,consumer=CONSUMER,
     generation=desc["generation"],main_ref=desc["main_ref"],collision_scope=SCOPE)
  first=target.acknowledge(desc,index)
  need(first["status"]=="ACK_ACCEPTED_NONCANONICAL"
       and first["root_native_accepted"] is False
       and first["canonical_librarian_mutation"] is False
       and first["pb_store_mutation"] is False,
       "ORIGINAL_M060_SHADOW_ACK_REJECTED")
  replay=target.acknowledge(desc,index)
  need(replay["status"]=="ALREADY_ACKNOWLEDGED" and replay["replayed"] is True
       and replay["ack_id"]==first["ack_id"],"M060_REPLAY_NOT_IDEMPOTENT")
  led=stable(ledger)
  record=strict(led)
  need(record["schema"]==m.ACK_SCHEMA
       and set(record["acks"])=={sha(index)}
       and record["acks"][sha(index)]["ack_id"]==first["ack_id"],
       "M060_EXACT_ONE_ACK_MISMATCH")
  receipt={"schema":"BG_ORIGINAL_M001_R176_SEMANTIC_M060_SHADOW_R001",
           "status":"PASS_EXISTING_M060_DISPOSABLE_SEMANTIC_ACK",
           "source_sha256":source_digest,"index_sha256":sha(index),
           "ack_id":first["ack_id"],"ledger_sha256":sha(led),
           "original_M060_source_sha256":PIN["m060"],
           "idempotent_replay":True,
           "native_librarian_ack":False,"root_native_accepted":False,
           "authority_effect":"NONE"}
  return led,canon(receipt),desc
def package_read(path,expected_digest=None):
 b=stable(path,MAX_PACKAGE_BYTES)
 if expected_digest:need(sha(b)==expected_digest,"PACKAGE_CONTENT_SHA_CHANGED")
 with zipfile.ZipFile(io.BytesIO(b),"r") as z:
  names=z.namelist()
  need(len(names)==len(ARCHIVE_FILES)
       and len(set(names))==len(names) and set(names)==ARCHIVE_FILES,
       "UNEXPECTED_PACKAGE_MEMBERS")
  need(all(0<x.file_size<=MAX_ARCHIVE_MEMBER_BYTES
       for x in z.infolist()),"ZIP_MEMBER_SIZE_LIMIT")
  need(z.testzip() is None,"PACKAGE_CRC_BROKEN")
  payload={name:z.read(name) for name in sorted(ARCHIVE_FILES)}
 return payload,sha(b)
def _verify_package_current(path,expected_source,h=None,m=None,donor=None,old=None):
 if h is None:h,m,donor,old=donors()
 payload,pkgsha=package_read(path)
 j,source_digest=source_validate(payload["source.json"],expected_source)
 _,index,out,model=build(payload["source.json"],h,donor,old)
 need(out==payload["index.json"],"SEMANTIC_ARTIFACT_REDERIVATION_DRIFT")
 need(canon(model)==payload["index_receipt.json"],"SEMANTIC_MODEL_RECEIPT_DRIFT")
 extra=strict(payload["stage_receipt.json"])
 ack=strict(payload["m060_ack.json"])
 need(extra["schema"]==SCHEMA and extra["status"]=="PASS_ORIGINAL_M001_SEMANTIC_M060_GENERATION"
       and extra["source_sha256"]==source_digest and extra["artifact_sha256"]==sha(out)
       and extra["source_contracts"]==len(j["contract_records"])
       and extra["semantic_objects"]==model["counts"]["union_object_count"]
       and extra["semantic_concepts"]==model["counts"]["total_concept_count"]
       and extra["m060_ledger_sha256"]==sha(payload["m060_ledger.json"])
       and extra["m060_receipt_sha256"]==sha(payload["m060_ack.json"])
       and extra["original_H3M7_source_sha256"]==PIN["engine"]
       and extra["original_M060_source_sha256"]==PIN["m060"]
       and extra["native_librarian_ack"] is False
       and extra["root_native_accepted"] is False,
       "ARCHIVED_GENERATION_RECEIPT_DRIFT")
 need(ack["source_sha256"]==source_digest
      and ack["index_sha256"]==sha(out)
      and ack["ledger_sha256"]==sha(payload["m060_ledger.json"])
      and ack["native_librarian_ack"] is False,"ARCHIVED_M060_ACK_DRIFT")
 desc=descriptor(out,source_digest,m)
 with tempfile.TemporaryDirectory(dir=HERE,prefix="m060_verify_") as tmp:
  ledger=Path(tmp)/"ledger.json";ledger.write_bytes(payload["m060_ledger.json"])
  receiver=m.LibrarianAckCandidate(ledger,consumer=CONSUMER,
    generation=desc["generation"],main_ref=desc["main_ref"],collision_scope=SCOPE)
  again=receiver.acknowledge(desc,out)
  need(again["status"]=="ALREADY_ACKNOWLEDGED" and again["replayed"] is True
       and again["ack_id"]==ack["ack_id"]
       and sha(ledger.read_bytes())==sha(payload["m060_ledger.json"]),
       "ARCHIVED_M060_COLD_REPLAY_DRIFT")
 return {"status":"PASS_ORIGINAL_R176_SEMANTIC_M060_COLD_VERIFIED_ARCHIVE",
   "source_sha256":source_digest,"index_sha256":sha(out),
   "archive_sha256":pkgsha,"source_contracts":len(j["contract_records"]),
   "semantic_objects":model["counts"]["union_object_count"],
   "semantic_concepts":model["counts"]["total_concept_count"],
   "m060_ack_id":ack["ack_id"],
   "native_librarian_ack":False,"root_native_accepted":False,
   "authority_effect":"NONE"}
def verify_package(path,expected_source,h=None,m=None,donor=None,old=None):
 # The prior exact verifier remains authoritative for its own history.
 # The receipt identifies a supported engine; it cannot choose arbitrary code.
 payload,pkgsha=package_read(path)
 receipt=strict(payload["stage_receipt.json"])
 version=receipt["original_H3M7_source_sha256"]
 if version=="29235CF1C831DD5FA58D3C8B025F725CFD0025F8CA9F71C8ED755AB36919156A":
  hist_stage=HERE/"r001_existing_pulse_semantic_m060_stage_R001_history.py"
  hist_engine=H3M7/"r002_persistent_source_semantic_overlay_R002_history.py"
  pin(hist_stage,"C18F7304FB75AEF670398197C281336BCE4C8F9FD3395F6242CD0EECEB115C1E")
  pin(hist_engine,"29235CF1C831DD5FA58D3C8B025F725CFD0025F8CA9F71C8ED755AB36919156A")
  previous=module(hist_stage,"r042_exact_historical_stage")
  engine=module(hist_engine,"r042_exact_historical_engine")
  pin(M060,PIN["m060"])
  ack_module=module(M060,"r042_historical_m060")
  original_donor,original_index=engine.load_original()
  need(sha(stable(engine.OLD))==PIN["prior"],"HISTORICAL_PRIOR_INDEX_DRIFT")
  result=previous.verify_package(path,expected_source,engine,ack_module,original_donor,original_index)
 elif version==PIN["engine"]:
  result=_verify_package_current(path,expected_source,h,m,donor,old)
 else:
  raise Hold("UNSUPPORTED_SEMANTIC_ENGINE_GENERATION")
 need(result["archive_sha256"]==pkgsha,"PACKAGE_CHANGED_DURING_VERSIONED_VERIFICATION")
 return result
def pointer_read():
 if not POINTER.exists():return None
 return strict(stable(POINTER,3000))
def update_pointer(summary):
 previous=pointer_read()
 if previous is not None and (previous.get("source_sha256")==summary["source_sha256"]
     and previous.get("archive_sha256")==summary["archive_sha256"]
     and previous.get("artifact_sha256")==summary["index_sha256"]
     and previous.get("root_native_accepted") is False
     and previous.get("native_librarian_ack") is False):
  return "IDEMPOTENT_POINTER_UNCHANGED"
 content=canon({"schema":"BG_ORIGINAL_ROOT_M001_R176_SEMANTIC_SHADOW_CURRENT_POINTER_R001",
   "status":"CANDIDATE_LATEST_SOURCE_AT_OBSERVATION_ONLY",
   "artifact_sha256":summary["index_sha256"],
   "source_sha256":summary["source_sha256"],
   "archive_sha256":summary["archive_sha256"],
   "source_contracts":summary["source_contracts"],
   "semantic_objects":summary["semantic_objects"],
   "semantic_concepts":summary["semantic_concepts"],
   "observed_at_utc":utc(),
   "source_cryptographic_currentness":"NOT_ESTABLISHED",
   "native_librarian_ack":False,"root_native_accepted":False,
   "authority_effect":"NONE"})
 # Atomic replace of exactly this workspace's candidate pointer under lock.
 fd,name=tempfile.mkstemp(prefix="latest_",suffix=".tmp",dir=HERE)
 try:
  with os.fdopen(fd,"wb") as f:f.write(content);f.flush();os.fsync(f.fileno())
  os.replace(name,POINTER)
 except:
  if Path(name).exists():Path(name).unlink()
  raise
 need(stable(POINTER,3000)==content,"CANDIDATE_POINTER_COLD_READBACK")
def lock_enter():
 with LOCK.open("a+b") as f:
  if f.seek(0,os.SEEK_END)==0:
   f.write(b"0");f.flush();os.fsync(f.fileno())
  f.seek(0)
  try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise Hold("SEMANTIC_STAGE_ALREADY_IN_PROGRESS")
  try:yield
  finally:
   f.seek(0)
   try:msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
   except OSError:pass
lock_enter=contextlib.contextmanager(lock_enter)
def prepare(source_raw,h,m,donor,old):
 j,compiled,index,model=build(source_raw,h,donor,old)
 ledger,ack,desc=make_ack(index,sha(source_raw),m)
 stage={"schema":SCHEMA,
   "status":"PASS_ORIGINAL_M001_SEMANTIC_M060_GENERATION",
   "source_sha256":sha(source_raw),
   "source_contracts":len(j["contract_records"]),
   "artifact_sha256":sha(index),
   "semantic_objects":model["counts"]["union_object_count"],
   "semantic_concepts":model["counts"]["total_concept_count"],
   "m060_ack_id":strict(ack)["ack_id"],
   "m060_ledger_sha256":sha(ledger),
   "m060_receipt_sha256":sha(ack),
   "original_H3M7_source_sha256":PIN["engine"],
   "original_M060_source_sha256":PIN["m060"],
   "native_librarian_ack":False,
   "source_global_complete":False,
   "root_native_accepted":False,"authority_effect":"NONE"}
 return {"source.json":source_raw,"index.json":index,
  "index_receipt.json":canon(model),
  "m060_ledger.json":ledger,"m060_ack.json":ack,
  "stage_receipt.json":canon(stage)}
def store_once(source_override=None,expected_sha=None):
 need(HERE.name=="ROOT_R176_SEMANTIC_EXISTING_PULSE_STAGE_R001_20261111_B9F6",
  "WRONG_WORKSPACE")
 h,m,donor,old=donors()
 with lock_enter():
  need(STORAGE.is_dir() and not STORAGE.is_symlink(),"IMMUTABLE_GENERATION_DIR_REQUIRED")
  raw=stable(source_override or R176,2097152)
  s,digest=source_validate(raw,expected_sha)
  dest=STORAGE/(digest+".zip")
  if dest.exists():
   summary=verify_package(dest,digest,h,m,donor,old)
   # Mark CURRENT only if source still exact same SHA; do not mislabel
   # a historical generation when original selected source moved.
   need(source_override is not None or sha(stable(R176,2097152))==digest,
    "R176_SELECTED_SOURCE_MOVED_DURING_IDEMPOTENT_ACK")
   if source_override is None:update_pointer(summary)
   return {**summary,"disposition":"IDEMPOTENT_EXISTING_GENERATION",
       "native_librarian_ack":False}
  packages=[p for p in STORAGE.iterdir() if p.suffix==".zip" and p.is_file()]
  need(len(packages)<MAX_PACKAGES,"SEMANTIC_ARCHIVE_COUNT_QUOTA_HOLD")
  need(sum(p.stat().st_size for p in packages)<MAX_STORAGE_BYTES,
       "SEMANTIC_ARCHIVE_DISK_QUOTA_HOLD")
  parts=prepare(raw,h,m,donor,old)
  fd,tmp=tempfile.mkstemp(prefix=digest[:16]+"_",suffix=".partial",dir=STORAGE)
  os.close(fd)
  try:
   with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED,compresslevel=8) as z:
    for name in sorted(ARCHIVE_FILES):z.writestr(name,parts[name])
   with open(tmp,"r+b") as f:f.flush();os.fsync(f.fileno())
   # Must re-read original R176 just before any immutable publication.
   if source_override is None:
    need(sha(stable(R176,2097152))==digest,"R176_SELECTED_SOURCE_MOVED_BEFORE_COMMIT")
   else:
    need(sha(stable(source_override,2097152))==digest,"R176_OVERRIDE_MOVED_BEFORE_COMMIT")
   need(not dest.exists(),"IMMUTABLE_SOURCE_GENERATION_COLLISION")
   os.rename(tmp,dest)
   summary=verify_package(dest,digest,h,m,donor,old)
   if source_override is None:update_pointer(summary)
   return {**summary,"disposition":"CREATED_VERSIONED_IMMUTABLE_GENERATION",
           "native_librarian_ack":False}
  finally:
   if Path(tmp).exists():Path(tmp).unlink()
def verify_latest():
 h,m,donor,old=donors()
 x=pointer_read()
 need(x is not None and x["root_native_accepted"] is False
      and x["native_librarian_ack"] is False
      and x["authority_effect"]=="NONE", "NO_QUALIFIED_CANDIDATE_POINTER")
 src=x["source_sha256"]
 need(re.fullmatch("[A-F0-9]{64}",src) is not None,"POINTER_SOURCE_SHA_INVALID")
 dest=STORAGE/(src+".zip")
 summary=verify_package(dest,src,h,m,donor,old)
 need(summary["archive_sha256"]==x["archive_sha256"]
      and summary["index_sha256"]==x["artifact_sha256"]
      and summary["source_contracts"]==x["source_contracts"],
      "POINTER_ARCHIVE_SOURCE_DRIFT")
 summary["live_source_comparison"]=(
   "EXACT_CURRENT_SOURCE" if sha(stable(R176,2097152))==src
    else "NEWER_OR_DIFFERENT_R176_GENERATION")
 return summary
def main():
 need(sys.argv[1:] in (["inspect"],["once"],["verify"]),"ONLY_INSPECT_ONCE_VERIFY")
 mode=sys.argv[1]
 if mode=="inspect":
  h,m,donor,old=donors()
  raw=stable(R176,2097152);j,d=source_validate(raw)
  return {"status":"PASS_EXISTING_R176_SEMANTIC_PULSE_STAGE_PREFLIGHT",
      "observed_R176_sha256":d,"source_contracts":len(j["contract_records"]),
      "source_same_at_finish":sha(stable(R176,2097152))==d,
      "archive_count":len(list(STORAGE.glob("*.zip"))) if STORAGE.is_dir() else 0,
      "native_librarian_ack":False,"authority_effect":"NONE"}
 if mode=="once":return store_once()
 return verify_latest()
if __name__=="__main__":
 try:print(json.dumps(main(),sort_keys=True))
 except Exception as e:
  print(json.dumps({"status":"HOLD_ORIGINAL_R176_SEMANTIC_M060_STAGE",
    "reason":type(e).__name__+":"+str(e)[:240],
    "root_native_accepted":False,"authority_effect":"NONE"},sort_keys=True),file=sys.stderr)
  raise SystemExit(2)
