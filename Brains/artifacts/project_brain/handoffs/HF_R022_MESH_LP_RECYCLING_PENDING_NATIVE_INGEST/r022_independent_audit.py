"""Independent stdlib read-only graph/counter audit. Does not import graph builder.
Never touches Root State, transactions, wallet private keys or network.
"""
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import hashlib,json,re
ROOT=Path(__file__).resolve().parent
Q=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-20\PERSONAL_XRPL_QUANT_R010_CORE_ANCHOR_MESH_ISOLATED")
HF=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-21\HF_PB_CONVERGENCE_R028_DEEP_LEDGER_HISTORY_ISOLATED")
B=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\HF_PERSONAL_BOT_R019_R020_TEMPORAL_BACKTEST_FABRIC_ISOLATED")
E=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\PERSONAL_XRPL_BOT_R018_HISTORICAL_ROUTE_SIM_ISOLATED")
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest().upper()
def ck(x,err):
 if not x:raise ValueError("AUDIT_REFUSED_"+err)
r015=json.loads((HF/"R015_FINAL_TOKEN_RISK_DIRECTORY.json").read_bytes())
r010=json.loads((Q/"INPUT_R009_WALLET_155_LP_CUSTODY.json").read_bytes())
r017=json.loads((E/"R017_HISTORICAL_GRAPH.json").read_bytes())
universe=json.loads((B/"R020_HISTORICAL_UNIVERSE.json").read_bytes())
graph=json.loads((ROOT/"R022_HISTORICAL_MESH_GRAPH.json").read_bytes())
core={e["exact_asset_id"] for e in universe["assets"] if e["Core10_match_by_exact_identity"]}
ck(len(core)==10,"CORE10")
issue_map={x["R015_profile_id"]:x["exact_asset_id"] for x in universe["assets"] if x["R015_profile_id"]}
ck(len(issue_map)==55,"R015_PROFILE_MAP")
historical={}
for item in r015["profiles"]:
 asset=issue_map[item["id"]]
 for pool in item["amm_accounts"]:
  historical.setdefault(pool,set()).add(asset)
ck(len(historical)==137,"R015_137")
coassoc={tuple(sorted(m)) for m in historical.values() if len(m)==2 and m.issubset(core)}
ck(len(coassoc)==45,"R015_ALL_45_CORE_ASSOCIATIONS")
ck(len({tuple(sorted(p)) for p in combinations(core,2)})==45,"CORE_DECLARED_ALL_EDGES")
ck(all(len(x)<=2 for x in historical.values()),"POOL_REFERENCED_BY_GT2_ASSET_PROFILES")
r010_accounts={p["amm_account"] for p in r010["positions"]}
r017_accounts={e["pool_account"] for e in r017["edges"]}
ck(len(r010_accounts)==155,"R010_DISTINCT_155")
ck(len(r017_accounts)==40,"R017_DISTINCT_40")
all_accounts=r010_accounts|r017_accounts|set(historical)
ck(len(all_accounts)==236,"R022_EXPECTED_UNION_236")
stored={p["amm_account"] for p in graph["historical_scoped_pool_accounts"]}
ck(stored==all_accounts,"STORED_POOL_SET_MISMATCH")
ck(graph["counts"]["core10_pairs_with_R015_two_profile_historical_association"]==len(coassoc),"CORE_ASSOCIATION_FIELD_MISMATCH")
for v in graph["core_pair_design"].values():
 ck((v["asset_a"],v["asset_b"]) in coassoc,"CORE_ASSOCIATION_NOT_IN_SOURCES")
 ck(v["current_ledger_live_AMM"]=="NOT_ESTABLISHED","FALSE_LIVE_STATE")
 ck(v["R015_pair_cooccurrence_is_not_ledger_pool_object_attestation"],"FALSE_POOL_ATTESTATION")
ck(graph["source_pins"]["R010_wallet"]==graph["source_pins"]["R017_AMM_graph"]==107795993,"EARLY_PIN")
ck(graph["source_pins"]["R015_risk"]==107803064,"LATER_PIN")
ck(graph["source_pins"]["R015_risk"]>graph["source_pins"]["R010_wallet"],"BACKDATED_UNIVERSE")
for name,filename,source in [
 ("R010_155_lp_census","INPUT_R009_WALLET_155_LP_CUSTODY.json",Q),
 ("R017_40_pools","R017_HISTORICAL_GRAPH.json",E),
 ("R015_55_profile_137_pool_association","R015_FINAL_TOKEN_RISK_DIRECTORY.json",HF),
 ("R020_55_issued_universe","R020_HISTORICAL_UNIVERSE.json",B)]:
 ck(graph["sha256_sources"][name]==sha(source/filename),"INPUT_SHA_FAIL_"+name)
# Older R028 effect history is not a complete per-market full-history ledger.
effects=json.loads((HF/"R026_ATLAS_HISTORICAL_ASSET_PROJECTION.json").read_bytes())
counts=effects["parent_projection"]["prior_atlas_historical_extension"]["transaction_type_counts"]
ck(counts=={"AMMDeposit":11,"AMMCreate":1,"AMMWithdraw":6,"AMMVote":1},"R026_TX_HISTORY_CHANGED")
lp=json.loads((HF/"R028_LP_PRECISION_ANALYSIS.json").read_bytes())
ck(lp["inclusive_matches"]==13 and not lp["exact_reconciliation"],"LP_CUSTODY_NOT_EXACT")
review={
 "schema":"HF_R022_INDEPENDENT_GRAPH_AND_EFFECT_SOURCE_REVIEW_V1",
 "status":"PASS_SCOPED_HISTORICAL_GRAPH_REPRODUCIBILITY",
 "R015_all_45_core_pairs_profile_coassociated":45,
 "R015_confirmed_ledger_AMM_object_proofs_for_all_45":False,
 "R010_distinct_positive_LP_accounts":155,
 "R015_distinct_profile_amm_accounts":137,
 "R017_distinct_AMM_source_accounts":40,
 "union_historical_pool_accounts":236,
 "genuine_current_global_AMM_completeness":False,
 "R026_historical_event_counts":counts,
 "R028_serialization_precision_cases":13,
 "R028_exact_LP_supply_reconciled":False,
 "R015_membership_owner_attested":False,
 "separate_independent_process_reviewer":False,
 "new_rpc_calls":0,"wallet_keys_read":False,"Root_mutations":0,
 "input_manifest":{"R010_155_lp_census_sha256":sha(Q/"INPUT_R009_WALLET_155_LP_CUSTODY.json"),
  "R015_profile_directory_sha256":sha(HF/"R015_FINAL_TOKEN_RISK_DIRECTORY.json"),
  "R017_graph_sha256":sha(E/"R017_HISTORICAL_GRAPH.json"),
  "R026_atlas_asset_projection_sha256":sha(HF/"R026_ATLAS_HISTORICAL_ASSET_PROJECTION.json"),
  "R028_LP_precision_sha256":sha(HF/"R028_LP_PRECISION_ANALYSIS.json")}
}
with (ROOT/"R022_INDEPENDENT_READONLY_REVIEW.json").open("x",encoding="utf8",newline="\n") as f:
 json.dump(review,f,indent=2);f.write("\n")
print(json.dumps({"status":review["status"],"core_pairs":len(coassoc),"pooled_accounts":len(all_accounts),
 "real_history_counts":counts,"correctness_bounded":True}))
