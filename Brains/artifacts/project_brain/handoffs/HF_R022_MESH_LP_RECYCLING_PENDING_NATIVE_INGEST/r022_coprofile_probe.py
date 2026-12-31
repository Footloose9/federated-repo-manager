import json
from pathlib import Path
from collections import Counter
root=Path(__file__).resolve().parent
g=json.loads((root/"R022_HISTORICAL_MESH_GRAPH.json").read_bytes())
core={x["asset_id"] for x in g["design_core_nodes"]}
pools=g["historical_scoped_pool_accounts"]
paircore=set();allpairs=set()
for x in pools:
 m=x["R015_profile_member_assets"]
 if len(m)==2:
  k=tuple(m);allpairs.add(k)
  if all(t in core for t in m):paircore.add(k)
print("R015_2PROFILE_EXACT_UNORDERED_ASSET_PAIR_CANDIDATES",len(allpairs))
print("R015_2PROFILE_CORE_PAIR_CANDIDATES",len(paircore),"OF_45")
print("R015_CORE_PAIR_COVERAGE_IF_CO_PROFILE_INFERRED",len(paircore))
print("R015_CORE_PROFILE_MISSING_FROM_2PROFILE_CANDIDATES",45-len(paircore))
print("R017_40_AMMS_IN_R015_MEMBER",sum(bool(x["R015_profile_member_assets"]) and x["R017_asset_pair"] is not None for x in pools))
print("R010_155_AMMS_IN_R015_MEMBER",sum(bool(x["R015_profile_member_assets"]) and any(y["kind"]=="R010_PERSONAL_WALLET_POSITIVE_LP_CENSUS" for y in x["historical_sources"]) for x in pools))
