"""Read only evidence metadata. Never display holdings, wallets or private content."""
from pathlib import Path
import json
r=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-21\HF_PB_CONVERGENCE_R028_DEEP_LEDGER_HISTORY_ISOLATED")
q=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-20\PERSONAL_XRPL_QUANT_R010_CORE_ANCHOR_MESH_ISOLATED")
c=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\HF_PERSONAL_BOT_R019_R020_TEMPORAL_BACKTEST_FABRIC_ISOLATED")
w=json.loads((q/"INPUT_R009_WALLET_155_LP_CUSTODY.json").read_bytes())
print("WALLET_ROOT_KEYS",sorted(w.keys()))
print("WALLET_FIRST_POS_KEYS",sorted(w["positions"][0].keys()))
for a in w["positions"][0].get("pool_assets",[]):print("WALLET_POOL_ASSET_KEYS",sorted(a.keys()))
j=json.loads((r/"R015_FINAL_TOKEN_RISK_DIRECTORY.json").read_bytes())
print("R015_PROFILES",len(j["profiles"]),"CANDIDATES",[(x["display_name"],x.get("amm_count_in_scoped_observation")) for x in j["profiles"] if x.get("origin")=="candidate"])
print("R015_AMM_POOL_UNION",len({a for x in j["profiles"] for a in x.get("amm_accounts",[])}))
print("R028_RELEVANT_R_NAMES")
for p in sorted(r.iterdir()):
 n=p.name
 if (n.startswith(("R009","R010","R011","R015","R016","R017","R018","R019","R020","R021","R022","R023","R024","R025","R026","R027","R028")) and
    any(z in n.lower() for z in ("amm","mesh","pool","lp","custody","archive","historical","graph","inventory","ledger","census","trace","simulator"))):
  print(n)
