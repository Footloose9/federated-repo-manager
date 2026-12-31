"""R022 full *declared* Hyperfabric Core10 graph + bounded observed pool evidence.

Never mistake declared complete mesh for currently live or complete XRPL graph.
All source AMM accounts are historical. Never merge pools across time as if they
could have been routed in the same ledger. No wallet requests, keys, signing, RPC.
"""
from __future__ import annotations
from itertools import combinations
from pathlib import Path
from collections import Counter,defaultdict
import hashlib,json,re
HERE=Path(__file__).resolve().parent
ROOT=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-21\HF_PB_CONVERGENCE_R028_DEEP_LEDGER_HISTORY_ISOLATED")
Q=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-20\PERSONAL_XRPL_QUANT_R010_CORE_ANCHOR_MESH_ISOLATED")
R020=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\HF_PERSONAL_BOT_R019_R020_TEMPORAL_BACKTEST_FABRIC_ISOLATED")
R018=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\PERSONAL_XRPL_BOT_R018_HISTORICAL_ROUTE_SIM_ISOLATED")
STANDARD=re.compile("^[A-Z0-9]{3}$");HEXC=re.compile("^[0-9A-F]{40}$")
ISSUER=re.compile("^r[1-9A-HJ-NP-Za-km-z]{24,35}$")
def ck(condition,msg):
 if not condition:raise ValueError(msg)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest().upper()
def cur160(raw):
 if not isinstance(raw,str):return None
 raw=raw.upper()
 if bool(HEXC.fullmatch(raw)):return raw
 if bool(STANDARD.fullmatch(raw)):return "0"*24+raw.encode("ascii").hex().upper()+"0"*10
 return None
def typed(issue):
 fam=issue.get("family")
 if fam in ("XRP_NATIVE","XRP","NATIVE_XRP") or issue.get("raw_currency")=="XRP":
  return "XRPL_MAINNET:NATIVE:XRP"
 code=issue.get("currency160") or issue.get("raw_currency")
 issuer=issue.get("issuer")
 c=cur160(code)
 if c is None or not isinstance(issuer,str) or not ISSUER.fullmatch(issuer):return None
 return f"XRPL_MAINNET:ISSUED:{c}:{issuer}"
def core_edges(core_nodes):return [tuple(sorted(pair)) for pair in combinations(sorted(core_nodes),2)]
def write(filename,value):
 p=HERE/filename
 with p.open("w",encoding="utf8",newline="\n") as f:json.dump(value,f,indent=2,ensure_ascii=False);f.write("\n")
def build():
 universe=json.loads((R020/"R020_HISTORICAL_UNIVERSE.json").read_bytes())
 risk=json.loads((ROOT/"R015_FINAL_TOKEN_RISK_DIRECTORY.json").read_bytes())
 wallet=json.loads((Q/"INPUT_R009_WALLET_155_LP_CUSTODY.json").read_bytes())
 graph=json.loads((R018/"R017_HISTORICAL_GRAPH.json").read_bytes())
 core={x["exact_asset_id"]:x["Core10_info"]["display_name"] for x in universe["assets"] if x["Core10_info"]}
 ck(len(core)==10,"CORE10_INCOMPLETE")
 proposed=core_edges(core)
 ck(len(proposed)==45,"CORE10_K10_NOT_45")
 ck(universe["R015_scoped_profile_count"]==55,"UNIVERSE_55_NOT_PRESENT")
 ck(wallet["wallet_positive_lp_total"]==len(wallet["positions"])==155,"R010_WALLET_HISTORY_COUNT_DIFFERENT")
 ck(wallet["ledger_index"]==graph["ledger_index"]==107795993,"R010_R017_ASOF_NOT_EQUAL")
 ck(risk["pin"]["index"]==107803064,"R015_NEWER_ASOF_MISSING")
 pools={}
 def obtain(account):
  ck(isinstance(account,str) and ISSUER.fullmatch(account),"BAD_AMM_ACCOUNT")
  return pools.setdefault(account,{"amm_account":account,"historical_sources":[],
   "R010_asset_pair":None,"R017_asset_pair":None,
   "R015_profile_member_assets":[],
   "candidate_exact_pair":None,
   "pair_identity_status":"UNQUALIFIED",
   "is_live_now":"NOT_ESTABLISHED",
   "LP_permanence":"NOT_ESTABLISHED",
   "funded_book_depth":"NOT_ESTABLISHED",
   "swap_execution":"NOT_AUTHORIZED",
   "single_sided_AMMDeposit_execution":"NOT_AUTHORIZED",
   "single_sided_AMMWithdraw_execution":"NOT_AUTHORIZED"})
 unknown_r010=[]
 for p in wallet["positions"]:
  a=obtain(p["amm_account"])
  ids=[typed(x) for x in p["pool_assets"]]
  ck(len(ids)==2,"R010_POOL_HAS_NOT_TWO_ASSETS")
  if ids[0] and ids[1] and ids[0]!=ids[1]:
   pair=sorted(ids)
   a["R010_asset_pair"]=pair
   a["candidate_exact_pair"]=pair
   a["pair_identity_status"]="R010_HISTORICAL_LP_RECORD_PAIR_ONLY"
  else:unknown_r010.append(p["amm_account"])
  a["historical_sources"].append({"kind":"R010_PERSONAL_WALLET_POSITIVE_LP_CENSUS",
   "ledger_index":wallet["ledger_index"],"ledger_hash":wallet["ledger_hash"],
   "source_sha256":sha(Q/"INPUT_R009_WALLET_155_LP_CUSTODY.json"),
   "wallet_position_observed":True,"owner_and_LP_fraction_not_exported":True})
 ck(len({p["amm_account"] for p in wallet["positions"]})==155,"DUPLICATE_POSITIVE_LP_POOL")
 r017_graph_edges={}
 for e in graph["edges"]:
  acct=e["pool_account"]
  a=obtain(acct)
  pair=sorted(e["asset_pair"])
  r017_graph_edges[acct]=pair
  a["R017_asset_pair"]=pair
  a["historical_sources"].append({"kind":"R017_RECORDED_PINNED_AMM_PAIR",
   "ledger_index":graph["ledger_index"],"ledger_hash":graph["ledger_hash"],
   "raw_response_sha256":e["response_sha256"],
   "original_R017_file_sha256":sha(R018/"R017_HISTORICAL_GRAPH.json"),
   "recorded_source_qualification":"R017_SEGMENT_RECORDED_VERIFIED_PAIR"})
  if a["candidate_exact_pair"] is not None and a["candidate_exact_pair"]!=pair:
   a["pair_identity_status"]="R010_R017_EXACT_PAIR_CONFLICT_FAIL_CLOSED"
  else:
   a["candidate_exact_pair"]=pair
   a["pair_identity_status"]="R017_HISTORICAL_PINNED_AMM_PAIR"
 ck(len(r017_graph_edges)==40,"R017_40_AMMS_EXPECTED")
 per_pool_members=defaultdict(set)
 for pr in risk["profiles"]:
  code=cur160(pr["currency"])
  ck(code is not None and bool(ISSUER.fullmatch(pr["issuer"])),"R015_ISSUE_INVALID")
  ident=f"XRPL_MAINNET:ISSUED:{code}:{pr['issuer']}"
  for account in pr.get("amm_accounts",[]):
   obtain(account)
   per_pool_members[account].add(ident)
 ck(len(per_pool_members)==137,"R015_137_POOL_REFERENCE_EXPECTED")
 for acct,members in per_pool_members.items():
  a=pools[acct]
  a["R015_profile_member_assets"]=sorted(members)
  a["historical_sources"].append({
   "kind":"R015_SCOPED_PROFILE_MARKET_ASSOCIATION_NOT_POOL_OBJECT_PROOF",
   "ledger_index":risk["pin"]["index"],"ledger_hash":risk["pin"]["hash"],
   "source_sha256":sha(ROOT/"R015_FINAL_TOKEN_RISK_DIRECTORY.json"),
   "coverage":"BOUNDED_137_SINK_WALLET_AMM_NETWORK_NOT_GLOBAL"})
  if len(members)>2:a["pair_identity_status"]="INCONSISTENT_R015_MORE_THAN_TWO_PROFILES"
  if a["candidate_exact_pair"] is not None and not members.issubset(set(a["candidate_exact_pair"])):
   a["pair_identity_status"]="R015_PROFILE_MEMBER_CONFLICT_WITH_KNOWN_PAIR"
 # Do not infer an exact AMM pair from two profile mentions; only ledger object
 # pair or independent R010 wallet position evidence counts as such.
 scoped_core={}
 observed_R015_profile_core_pairs=defaultdict(list)
 for acct,members in per_pool_members.items():
  if len(members)==2 and all(x in core for x in members):
   observed_R015_profile_core_pairs[tuple(sorted(members))].append(acct)
 observed_core_pairs=defaultdict(list)
 for acct,p in pools.items():
  pair=p["candidate_exact_pair"]
  if (pair is not None and len(pair)==2 and all(x in core for x in pair) and
    p["pair_identity_status"] not in ("R010_R017_EXACT_PAIR_CONFLICT_FAIL_CLOSED","R015_PROFILE_MEMBER_CONFLICT_WITH_KNOWN_PAIR")):
   observed_core_pairs[tuple(pair)].append(acct)
 for a,b in proposed:
  accounts=sorted(observed_core_pairs.get((a,b),[]))
  profile_only=sorted(observed_R015_profile_core_pairs.get((a,b),[]))
  scoped_core[a+"||"+b]={
   "asset_a":a,"asset_b":b,"display":[core[a],core[b]],
   "declared_complete_K10_design":True,
   "historical_qualified_pool_accounts_in_examined_sources":accounts,
   "historical_pool_count_in_scope":len(accounts),
   "R015_two_profile_association_pool_accounts":profile_only,
   "R015_two_profile_pair_cooccurrence":bool(profile_only),
   "R015_pair_cooccurrence_is_not_ledger_pool_object_attestation":True,
   "current_ledger_live_AMM":"NOT_ESTABLISHED",
   "current_LP_ownership":"NOT_ESTABLISHED",
   "current_executable_liquidity":"NOT_ESTABLISHED",
   "evidence_absence_is_not_pool_nonexistence":True}
 accounts=list(pools.values())
 verified_pair=[x for x in accounts if x["candidate_exact_pair"] is not None]
 fromcollections=Counter(x["pair_identity_status"] for x in accounts)
 out={
  "schema":"HF_R022_HISTORICAL_MESH_HYPERGRAPH_V1",
  "disposition":"COMPLETE_DESIGN_K10_PLUS_SCOPED_HISTORICAL_ACCOUNTS_NOT_GLOBAL_CURRENT_TOPOLOGY",
  "network":"XRPL_MAINNET",
  "design_core_nodes":[{"asset_id":k,"display":v} for k,v in sorted(core.items())],
  "design_unique_core_pair_edges":45,
  "design_complete_core_degrees":{k:9 for k in core},
  "core_pair_design":scoped_core,
  "historical_scoped_pool_accounts":sorted(accounts,key=lambda x:x["amm_account"]),
  "counts":{"core10_design_edges":45,
   "core10_pairs_with_evidence_backed_pool_in_scope":sum(bool(x["historical_qualified_pool_accounts_in_examined_sources"]) for x in scoped_core.values()),
   "core10_pairs_not_resolved_in_scoped_history":sum(not x["historical_qualified_pool_accounts_in_examined_sources"] for x in scoped_core.values()),
   "core10_pairs_with_R015_two_profile_historical_association":sum(x["R015_two_profile_pair_cooccurrence"] for x in scoped_core.values()),
   "core10_pairs_without_R015_two_profile_historical_association":sum(not x["R015_two_profile_pair_cooccurrence"] for x in scoped_core.values()),
   "R010_wallet_positive_LP_pools":len(wallet["positions"]),
   "R010_wallet_pair_unresolved_count":len(unknown_r010),
   "R017_historical_pinned_amm_pairs":len(r017_graph_edges),
   "R015_profile_referenced_pool_accounts":len(per_pool_members),
   "union_historical_pool_account_ids_across_noncontemporaneous_sources":len(pools),
   "accounts_with_any_exact_source_pair_in_scope":len(verified_pair),
   "accounts_needing_identity_reconciliation":len(pools)-len(verified_pair),
   "R015_profile_memberships_by_pool_count":dict(Counter(len(v) for v in per_pool_members.values())),
   "historical_pool_pair_status":dict(fromcollections)},
  "source_pins":{
   "R010_wallet":wallet["ledger_index"],"R017_AMM_graph":graph["ledger_index"],
   "R015_risk":risk["pin"]["index"]},
  "sha256_sources":{
   "R010_155_lp_census":sha(Q/"INPUT_R009_WALLET_155_LP_CUSTODY.json"),
   "R017_40_pools":sha(R018/"R017_HISTORICAL_GRAPH.json"),
   "R015_55_profile_137_pool_association":sha(ROOT/"R015_FINAL_TOKEN_RISK_DIRECTORY.json"),
   "R020_55_issued_universe":sha(R020/"R020_HISTORICAL_UNIVERSE.json")},
  "graph_includes_potential_transaction_edges_not_only_swaps":True,
  "separate_action_layers":["AMM_SWAP","AMM_SINGLE_ASSET_DEPOSIT","AMM_TWO_ASSET_DEPOSIT",
   "AMM_SINGLE_ASSET_WITHDRAW","AMM_TWO_ASSET_WITHDRAW","LP_TRANSFER","LP_FEE_ACCRUAL",
   "AMM_VOTE","AMM_BID","DEX_OFFER_CREATE","DEX_OFFER_CANCEL","DEX_CROSS",
   "PAYMENT_PATHFINDING_AUTOBRIDGE","ISSUER_TRUST_FREEZE_TRANSFER_RATE",
   "XAHAU_BRIDGE_SETTLEMENT_AS_SEPARATE_LEDGER_PROCESS"],
  "R015_profile_association_is_not_pool_pair_proof":True,
  "source_subset_does_not_establish_any_current_absence":True,
  "R015_and_R010_pins_not_joint_execution_snapshot":True,
  "historical_legacy_217_pool_census":"PRIOR_RESEARCH_REPORTED_NOT_INDEPENDENTLY_REVERIFIED_HERE",
  "current_full_Hyperfabric_global_pool_completion":False,
  "network_requests":0,"keys_read":False,
  "Root_Store_mutated":False,"Brain_admitted":False,"live_trades":0
 }
 write("R022_HISTORICAL_MESH_GRAPH.json",out)
 print(json.dumps({"status":out["disposition"],"counts":out["counts"]},indent=2))
if __name__=="__main__":build()
