"""R006 offline source-bound candidate planning and independent cold readback.

Prepare creates a NEW disposable DB plus external receipt. Cold runs in
a separate process, independently validates the proposal and the 4-task
legacy aggregate and confirms the database did not change during readback.

No network/native MCP calls; no public or private signing keys are required.
"""
from __future__ import annotations

import argparse,hashlib,json,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))

from greenfield_root import DisposableStore,connection,canonical,digest
import target_evidence_import as evidence
from target_source_bound_planner import (
    VerifiedHistoricalCustody,SourceBoundPlanner,
    compare_nonempty_legacy_aggregate,REQUEST_SCHEMA
)

SCHEMA="BG_R006_SOURCE_BOUND_PLANNER_RECEIPT_V1"
DB_FILENAME="TARGET_DISPOSABLE_R006_SOURCE_BOUND.sqlite"
PREPARE="R006_SOURCE_BOUND_PLANNER_PREPARE.json"
COLD="R006_SOURCE_BOUND_PLANNER_COLD_VERIFIED.json"

def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def _require(condition:bool,code:str):
    if not condition:raise RuntimeError(code)

def projection(custody:VerifiedHistoricalCustody)->dict:
    planner=SourceBoundPlanner(custody)
    edge=custody.view.cause_graph()["edges"][0]
    source=custody.record_ref("R022","component",edge["from_component"])
    req={
        "schema":REQUEST_SCHEMA,
        "domain":"BLUEPRINT_GENESIS",
        "privacy_class":"OWNER_LOCAL",
        "intent":"Review source-custodied historical component dependency; do not select native work",
        "effect":"NONE",
        "source_refs":[source],
        "cause_claims":[edge],
    }
    return planner.propose(req)

def observation(path:Path)->dict:
    _require(path.is_file() and not path.is_symlink(),"OBSERVATION_FILE_INVALID")
    doc=json.loads(path.read_text(encoding="utf-8"))
    _require(doc.get("classification")=="TOOL_READ_ONLY_OBSERVATION_UNATTESTED"
             and doc.get("authority_effect")=="NONE",
             "OBSERVATION_CANNOT_GRANT_AUTHORITY")
    return doc

def sanity(db:Path):
    with connection(db) as con:
        counts={x:con.execute("SELECT COUNT(*) FROM "+x).fetchone()[0]
                for x in ("work","authorizations","nonce_registry","receipts","learning")}
    _require(not any(counts.values()),"PROPOSAL_CREATED_EXECUTABLE_STATE")
    return counts

def prepare(home:Path,obs_path:Path):
    db=home/DB_FILENAME
    target=home/PREPARE
    _require(not db.exists() and not target.exists() and not db.is_symlink() and not target.is_symlink(),
             "PROOF_ALREADY_EXISTS_REFUSE_OVERWRITE")
    evidence.verify_bundle_manifest()
    evidence.freeze_sources(home)
    store=DisposableStore(db)
    imported=evidence.migrate(home,db)
    _require(imported["records"]==85 and imported["claims"]==182
             and imported["quarantine"]==0,"HISTORICAL_IMPORT_NOT_QUALIFIED")
    custody=VerifiedHistoricalCustody(store,home)
    output=projection(custody)
    obs=observation(obs_path)
    comparison=compare_nonempty_legacy_aggregate(output,obs)
    _require(output["status"]=="PROPOSAL_ONLY","PROPOSAL_FAIL_CLOSED")
    _require(comparison["status"]=="WORK_PRESENT_DIFFERENT_SEMANTIC_GRAIN","NONEMPTY_SHADOW_INVALID")
    counts=sanity(db)
    record={
        "schema":SCHEMA,
        "status":"PASS_OWNER_LOCAL_PROPOSAL_ONLY",
        "source_manifest_sha256":sha(ROOT/"data/p4_bundle_manifest.json"),
        "source_record_count":imported["records"],
        "historical_assertions":imported["claims"],
        "contradictions":imported["quarantine"],
        "proposal":output,
        "proposal_digest":digest(canonical(output)),
        "native_work_aggregate":obs,
        "native_observation_sha256":sha(obs_path),
        "nonempty_comparison":comparison,
        "nonempty_comparison_digest":digest(canonical(comparison)),
        "database_sha256_after_prepare":sha(db),
        "database_effect_tables":counts,
        "authority_effect":"NONE",
        "native_pb_accepted":False,
        "root_native_accepted":False,
        "network_calls":0,
        "paid_provider_cost_usd":0
    }
    with target.open("x",encoding="utf-8") as f:
        f.write(json.dumps(record,indent=2)+"\n")
    return record

def cold(home:Path,obs_path:Path):
    db=home/DB_FILENAME
    input_path=home/PREPARE
    target=home/COLD
    _require(db.is_file() and not db.is_symlink()
             and input_path.is_file() and not input_path.is_symlink()
             and not target.exists(),
             "COLD_SOURCE_OR_DESTINATION_INVALID")
    before=sha(db)
    prior=json.loads(input_path.read_text(encoding="utf-8"))
    _require(prior.get("schema")==SCHEMA and prior.get("authority_effect")=="NONE",
             "PREPARE_RECEIPT_INVALID")
    _require(prior["database_sha256_after_prepare"]==before,
             "DISPOSABLE_DB_CHANGED_BEFORE_COLD")
    _require(prior["native_observation_sha256"]==sha(obs_path),
             "NATIVE_OBSERVATION_DIGEST_CHANGED")
    imported=evidence.verify_import(home,db)
    custody=VerifiedHistoricalCustody(DisposableStore(db),home)
    output=projection(custody)
    obs=observation(obs_path)
    comparison=compare_nonempty_legacy_aggregate(output,obs)
    counts=sanity(db)
    _require(output==prior["proposal"]
             and digest(canonical(output))==prior["proposal_digest"],
             "COLD_PROPOSAL_DIGEST_MISMATCH")
    _require(comparison==prior["nonempty_comparison"]
             and digest(canonical(comparison))==prior["nonempty_comparison_digest"],
             "COLD_LEGACY_SHADOW_MISMATCH")
    _require(before==sha(db),"READ_ONLY_COLD_CHANGED_DATABASE")
    receipt={
        "schema":"BG_R006_K0_COLD_REPLAY_V1",
        "status":"PASS_INDEPENDENT_PROCESS_PROPOSAL_ONLY",
        "proposal_digest":digest(canonical(output)),
        "nonempty_comparison_digest":digest(canonical(comparison)),
        "legacy_case_grain":obs["case_grain"],
        "legacy_nonterminal_count":obs["nonterminal_task_count"],
        "legacy_ready_count":obs["ready_count"],
        "source_records":imported["records"],
        "cross_source_claims":imported["claims"],
        "quarantines":imported["quarantine"],
        "effect_table_rows":counts,
        "database_sha256_unchanged":before,
        "matched_case_behavior_equivalence_established":False,
        "proposals_are_native_ready_work":False,
        "authority_effect":"NONE",
        "protected_effects":0
    }
    with target.open("x",encoding="utf-8") as f:
        f.write(json.dumps(receipt,indent=2)+"\n")
    return receipt

def main():
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=("prepare","cold"))
    p.add_argument("--home",type=Path,required=True)
    p.add_argument("--observation",type=Path,required=True)
    args=p.parse_args()
    home=args.home
    _require(home.is_dir() and not home.is_symlink()
             and home.resolve()!=ROOT.resolve(),
             "ISOLATED_OWNER_LOCAL_RECEIPT_DIRECTORY_REQUIRED")
    doc=prepare(home,args.observation) if args.operation=="prepare" else cold(home,args.observation)
    print(json.dumps({"status":doc["status"],"schema":doc["schema"],
        "proposal_digest":doc.get("proposal_digest"),
        "nonempty_comparison_digest":doc.get("nonempty_comparison_digest"),
        "authority_effect":doc["authority_effect"]},indent=2))

if __name__=="__main__":main()
