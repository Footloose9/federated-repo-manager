"""Original Root M001: exact-generation R176 -> existing Librarian read model.
Owner-local, immutable generation snapshots only. No native effects or scheduler.
"""
from __future__ import annotations
from hashlib import sha256
from importlib import util
from pathlib import Path
import json
import os
import re
import sys

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
OLD_DIR=HERE  # sealed byte-identical recovery preimages; no peer workspace dependency
OLD=OLD_DIR/"R001_ROOT_CENSUS_SEMANTIC_INDEX.json"
OLD_SHA="9A2886C99A4C92690E1AE93E34CB3B79662E21DB42EBCB373B875629FF2C4153"
MODULE=OLD_DIR/"root_semantic_librarian_r001.py"
MODULE_SHA="B2554A41684BE685B915042304FD91380EC82B3845B4172A66D5B9C76B91EB11"
R176=WORK/"ROOT_R176_AUTOMATED_LOCAL_EVIDENCE_INTAKE_20261109_D6P4"/"R176_LATEST_AUTOMATIC_INTAKE.json"
SCOPE="ROOT_PRIVATE"
HEX=re.compile(r"^[0-9A-F]{64}$")
SIMPLE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,179}$")
NO_EFFECT={"root_native_accepted":False,"authority_effect":"NONE",
           "native_librarian_ack":"NOT_ESTABLISHED","root_crypto_currentness":"NOT_ESTABLISHED",
           "pb_runtime_mutated":False,"root_protected_state_mutated":False}
SCHEMA="BG_ROOT_R176_OFFLINE_RECOVERABLE_SEMANTIC_OVERLAY_R002"

def canon(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()

def digest(data):
    return sha256(data).hexdigest().upper()

def required(test,reason):
    if not test:
        raise ValueError(reason)

def pinned_bytes(path,sha):
    required(isinstance(sha,str) and HEX.fullmatch(sha),"PIN_INVALID")
    required(path.is_file() and not path.is_symlink(),"SOURCE_NOT_REGULAR_FILE")
    b=path.read_bytes()
    required(digest(b)==sha,"SOURCE_SHA_DRIFT:"+path.name)
    return b

def load_original():
    pinned_bytes(MODULE,MODULE_SHA)
    spec=util.spec_from_file_location("r001_original_root_librarian",MODULE)
    m=util.module_from_spec(spec)
    spec.loader.exec_module(m)
    prior=json.loads(pinned_bytes(OLD,OLD_SHA))
    required(m.verify_candidate(prior),"OLD_LIBRARIAN_INDEX_INVALID")
    required(prior.get("owner_scope")==SCOPE,"OLD_LIBRARIAN_SCOPE_INVALID")
    required(prior.get("owner_codebook_adopted") is False,"OLD_OWNER_CODEBOOK_CLAIM")
    return m,prior

def read_r176(expected_sha, source_path=None):
    raw=pinned_bytes(source_path if source_path is not None else R176,expected_sha)
    src=json.loads(raw)
    required(src.get("schema")=="BG_ROOT_R176_AUTOMATED_READONLY_EVIDENCE_INTAKE_V1",
             "R176_SCHEMA_INVALID")
    required(src.get("status")=="PASS_AUTOMATIC_READONLY_DISCOVERY_AND_ALLOWLISTED_TEST_VERIFICATION",
             "R176_STATUS_NOT_READY")
    required(src.get("authority_effect")=="NONE" and src.get("native_root_accepted") is False,
             "R176_AUTHORITY_PROMOTION")
    for key in ("root_protected_effects","pb_protected_effects"):
        required(src.get(key)==0,"R176_PROTECTED_EFFECT_IN_INPUT")
    for key in ("root_dispatch_performed","selected_git_modified","arbitrary_candidate_code_executed"):
        required(src.get(key) is False,"R176_FORBIDDEN_EFFECT_IN_INPUT:"+key)
    root=src.get("selected_root_git")
    required(type(root)==dict and root.get("tracked_clean") is True and
             type(root.get("head"))==str and re.fullmatch(r"[a-f0-9]{40}",root["head"]),
             "R176_SELECTED_GIT_STATE_UNQUALIFIED")
    rows=src.get("contract_records")
    required(type(rows)==list and len(rows)>0 and len(rows)<=1000 and
             src.get("source_verified_contract_count")==len(rows),
             "R176_VERIFIED_RECORD_COUNT_MISMATCH")
    seen=set()
    for row in rows:
        required(type(row)==dict and set(row)=={"folder","schema","admission","contract_sha256"},
                 "R176_RECORD_SHAPE_INVALID")
        folder=row["folder"]
        required(type(folder)==str and SIMPLE.fullmatch(folder) and folder not in seen,
                 "R176_DUPLICATE_OR_BAD_FOLDER")
        seen.add(folder)
        required(type(row["schema"])==str and len(row["schema"])<=180 and
                 bool(row["schema"]) and
                 type(row["admission"])==str and row["admission"]=="INDEX_ONLY_UNADMITTED" and
                 type(row["contract_sha256"])==str and
                 HEX.fullmatch(row["contract_sha256"].upper()),
                 "R176_UNTRUSTED_CONTRACT_ROW")
    return src

def derive(src, m, old, r176_sha):
    old_sem=old["semantic_index"]
    old_bindings={b["object_ref"]:dict(b) for b in old_sem["object_bindings"]}
    binding_map={key:dict(value) for key,value in old_bindings.items()}
    concept_map={c["concept_id"]:dict(c) for c in old_sem["concepts"]}
    fresh=0
    overlap=0
    def facet(term):
        cid="CANDIDATE_R176_META:"+digest(term.encode())[:24]
        if cid not in concept_map:
            concept_map[cid]={"concept_id":cid,"preferred_term":term,
              "definition":"Derived navigation facet of the exact R176 intake snapshot; not an original owner codebook term.",
              "definition_state":"REVIEW_REQUIRED",
              "classification_coordinates":[],"boundary_refs":[SCOPE],
              "evidence_refs":["R176_SNAPSHOT_SHA256:"+r176_sha]}
        return cid
    for rec in src["contract_records"]:
        key="work:folder:"+rec["folder"]
        if key in binding_map:
            overlap+=1
            b=binding_map[key]
        else:
            fresh+=1
            b={"object_ref":key,"concept_refs":[],
               "evidence_refs":["R176_SNAPSHOT_SHA256:"+r176_sha],
               "boundary_refs":[SCOPE]}
            binding_map[key]=b
        tags=["r176/source-verified-contract",
              "r176/schema/"+rec["schema"],
              "r176/admission/"+rec["admission"],
              "r176/crosswalk/"+("EXACT_OLD_IDENTITY" if key in old_bindings else "NEW_EXACT_IDENTITY")]
        b["concept_refs"]=sorted(set(b["concept_refs"])|{facet(t) for t in tags})
        b["evidence_refs"]=sorted(set(b["evidence_refs"])|
                                  {"R176_CONTRACT_SHA256:"+rec["contract_sha256"],
                                   "R176_SNAPSHOT_SHA256:"+r176_sha})
    record={"schema":m.INPUT_SCHEMA,"root_id":m.ROOT_ID,"scope":SCOPE,
       "source_ref":"COMPOSITE_PINNED_CENSUS_SNAPSHOT:"+OLD_SHA+":R176:"+r176_sha,
       "source_main_ref":"main@"+src["selected_root_git"]["head"],
       "source_binding":{"canonical_main_ref":"main@"+src["selected_root_git"]["head"],
                         "evidence_refs":["OLD_SEMANTIC_INDEX_SHA256:"+OLD_SHA,
                                         "R176_SNAPSHOT_SHA256:"+r176_sha]},
       "concepts":[concept_map[c] for c in sorted(concept_map)],
       "relations":old_sem["relations"],
       "object_bindings":[binding_map[b] for b in sorted(binding_map)],
       "classifications":old_sem["classifications"]}
    out=m.compile_candidate(record,root_id=m.ROOT_ID,owner_scope=SCOPE,
                            expected_source_sha256=m.source_digest(record))
    required(out.get("status")=="PASS_OWNER_LOCAL_DERIVED_READMODEL" and
             m.verify_candidate(out),"ROOT_SEMANTIC_COMPILE_FAILED:"+str(out.get("reason")))
    required(len(out["semantic_index"]["object_bindings"])==len(old_bindings)+fresh,
             "COMPOSITE_OBJECT_IDENTITY_MISMATCH")
    required(overlap+fresh==len(src["contract_records"]),"COMPOSITE_ROW_COUNT_MISMATCH")
    for ref in old_bindings:
        newb=next(x for x in out["semantic_index"]["object_bindings"] if x["object_ref"]==ref)
        required(set(newb["concept_refs"]).issuperset(old_bindings[ref]["concept_refs"]),
                 "HISTORICAL_FACETS_LOST")
    return out, {"previous_object_count":len(old_bindings),"r176_record_count":len(src["contract_records"]),
                 "exact_identity_overlap":overlap,"new_exact_identity_count":fresh,
                 "union_object_count":len(binding_map),
                 "total_concept_count":len(concept_map),"original_owner_numeric_codes_assigned":0}

def create_exact(path, data):
    if path.exists():
        required(path.is_file() and not path.is_symlink() and
                 path.read_bytes()==data,"GENERATED_IMMUTABLE_OUTPUT_CAS_CONFLICT")
        return "IDEMPOTENT"
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    required(path.read_bytes()==data,"COLD_OUTPUT_WRITE_MISMATCH")
    return "CREATED"

def process(expected_sha, write=False):
    m, old=load_original()
    src=read_r176(expected_sha)
    out,counts=derive(src,m,old,expected_sha)
    output=canon(out)
    metadata={"schema":SCHEMA,"status":"PASS_VERSIONED_OWNER_LOCAL_ROOT_CENSUS_OVERLAY",
              "captured_r176_utc":src["captured_utc"],
              "old_index_sha256":OLD_SHA,"r176_source_sha256":expected_sha,
              "r176_source_fingerprint":src["fingerprint_sha256"],
              "selected_root_git_observed":"main@"+src["selected_root_git"]["head"],
              "index_ref":out["index_ref"],"index_sha256":digest(output),
              **counts,**NO_EFFECT,
              "old_census_complete":False,"composite_census_complete":False,
              "r176_source_generation_cryptographically_current":False,
              "original_owner_dewey_codebook_adopted":False,
              "selected_receiver_or_M060_native_ack_established":False,
              "source_only_no_auto_subscription":True}
    # Any source generation change during build must abort before publishing.
    pinned_bytes(R176,expected_sha)
    pinned_bytes(OLD,OLD_SHA)
    if write:
        prefix="R002_R176_"+expected_sha[:16]
        indexpath=HERE/(prefix+"_INDEX.json")
        meta=HERE/(prefix+"_RECEIPT.json")
        snapshot=HERE/(prefix+"_SOURCE_INPUT.json")
        metadata["source_snapshot_file"]=snapshot.name
        metadata["source_snapshot_sha256"]=expected_sha
        metadata["source_recoverable_offline"]=True
        create_exact(snapshot,pinned_bytes(R176,expected_sha))
        metadata["index_file"]=indexpath.name
        metadata["write_disposition"]="IMMUTABLE_GENERATION_SNAPSHOT"
        create_exact(indexpath,output)
        metadata["receipt_file"]=meta.name
        create_exact(meta,canon(metadata))
        required(digest(indexpath.read_bytes())==metadata["index_sha256"],
                 "FINAL_INDEX_COLD_HASH_FAIL")
    return metadata

def verify(expected_sha):
    m,old=load_original()
    prefix="R002_R176_"+expected_sha[:16]
    indexpath=HERE/(prefix+"_INDEX.json")
    meta=HERE/(prefix+"_RECEIPT.json")
    snapshot=HERE/(prefix+"_SOURCE_INPUT.json")
    src=read_r176(expected_sha,source_path=snapshot)
    metadata=json.loads(meta.read_bytes())
    required(metadata.get("source_snapshot_file")==snapshot.name and
             metadata.get("source_snapshot_sha256")==expected_sha and
             metadata.get("source_recoverable_offline") is True and
             metadata.get("old_index_sha256")==OLD_SHA and
             metadata.get("status")=="PASS_VERSIONED_OWNER_LOCAL_ROOT_CENSUS_OVERLAY" and
             metadata.get("source_only_no_auto_subscription") is True,
             "OFFLINE_SNAPSHOT_RECEIPT_UNBOUND")
    out=json.loads(indexpath.read_bytes())
    required(m.verify_candidate(out) and
             digest(indexpath.read_bytes())==metadata["index_sha256"] and
             metadata["r176_source_sha256"]==expected_sha and
             metadata["index_ref"]==out["index_ref"],"COLD_INDEX_RECEIPT_DRIFT")
    _,counts=derive(src,m,old,expected_sha)
    required(all(metadata[k]==v for k,v in counts.items()),"COLD_GENERATION_COUNTS_DRIFT")
    required(metadata["root_native_accepted"] is False and
             metadata["composite_census_complete"] is False and
             metadata["original_owner_dewey_codebook_adopted"] is False,
             "NATIVE_OR_COVERAGE_CLAIM_FORGED")
    live_status="UNAVAILABLE"
    try:
        live_status="SAME_GENERATION" if digest(R176.read_bytes())==expected_sha else "NEWER_OR_DIFFERENT_GENERATION"
    except OSError:
        pass
    return {"status":"PASS_COLD_OFFLINE_RECOVERABLE_SEMANTIC_OVERLAY",
            "live_source_comparison":live_status,
            "r176_source_sha256":expected_sha,
            "index_sha256":metadata["index_sha256"],
            "exact_identity_overlap":counts["exact_identity_overlap"],
            "new_exact_identity_count":counts["new_exact_identity_count"],
            "union_object_count":counts["union_object_count"],
            **NO_EFFECT}

if __name__=="__main__":
    try:
        required(len(sys.argv)==3 and sys.argv[1] in ("dry-run","build","verify"),
                 "EXPECTED_ACTION_AND_SOURCE_SHA_REQUIRED")
        pin=sys.argv[2].upper()
        value=verify(pin) if sys.argv[1]=="verify" else process(pin,write=sys.argv[1]=="build")
        print(json.dumps(value,sort_keys=True))
    except Exception as ex:
        print(json.dumps({"status":"FAIL_CLOSED","reason":str(ex)[:200],
                          **NO_EFFECT}),file=sys.stderr)
        sys.exit(2)
