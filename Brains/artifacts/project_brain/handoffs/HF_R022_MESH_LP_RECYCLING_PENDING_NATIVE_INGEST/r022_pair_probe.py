"""Local source-only pool identity classifications; never read wallet keys or alter sources."""
import json
from pathlib import Path
from collections import Counter
b=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-20\PERSONAL_XRPL_QUANT_R010_CORE_ANCHOR_MESH_ISOLATED")
q=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\HF_PERSONAL_BOT_R019_R020_TEMPORAL_BACKTEST_FABRIC_ISOLATED")
w=json.loads((b/"INPUT_R009_WALLET_155_LP_CUSTODY.json").read_bytes())
u=json.loads((q/"R020_HISTORICAL_UNIVERSE.json").read_bytes())
core={x["exact_asset_id"] for x in u["assets"] if x["Core10_match_by_exact_identity"]}
pairs=Counter();families=Counter();missing=Counter()
pool_ids=set();valid_core=set()
for position in w["positions"]:
 p=position["pool_assets"];ids=[]
 for asset in p:
  fam=asset.get("family");families[fam]+=1
  if fam in ("XRP","NATIVE_XRP","NATIVE"):ident="XRPL_MAINNET:NATIVE:XRP"
  elif asset.get("currency160") and asset.get("issuer"):ident="XRPL_MAINNET:ISSUED:"+asset["currency160"].upper()+":"+asset["issuer"]
  else:ident=None;missing["UNRESOLVED_ASSET_IDENTITY"]+=1
  ids.append(ident)
 if len(ids)!=2 or None in ids or ids[0]==ids[1]:missing["BAD_PAIR"]+=1;continue
 k=tuple(sorted(ids));pairs[k]+=1
 if ids[0] in core and ids[1] in core:valid_core.add(k)
 pool_ids.add(position["amm_account"])
print("R009_WALLET_PIN",w["ledger_index"],w["ledger_hash"])
print("wallet_records",len(w["positions"]),"unique_pool_accounts",len(pool_ids),"unique_pairs",len(pairs))
print("families",families,"missing",missing)
print("FULL_CORE10_PAIR_ACTUAL_COUNTS_WALLET_POSITIVE_LP",len(valid_core),"OF_45")
print("DUPLICATE_PAIR_COUNTS",sum(v>1 for v in pairs.values()))
print("R020_UNIVERSE_BY_CORE",len(core))

print("UNRESOLVED_EXAMPLES",[
 {"family":a.get("family"),"raw_currency":a.get("raw_currency"),
  "currency160":a.get("currency160"),"issuer":str(a.get("issuer"))[:4] if a.get("issuer") else None}
 for row in w["positions"] for a in row["pool_assets"]
 if not (a.get("family") in ("XRP","NATIVE_XRP","NATIVE") or (a.get("currency160") and a.get("issuer")))][:7])

