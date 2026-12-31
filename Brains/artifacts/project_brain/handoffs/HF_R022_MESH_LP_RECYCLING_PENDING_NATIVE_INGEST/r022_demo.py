"""R022 user-inspired, explicitly synthetic LP harvest / inventory recycling scenario."""
from __future__ import annotations
import json
from pathlib import Path
from copy import deepcopy
from r022_liquidity_strategy_kernel import (
 check,apply_synthetic,share,pool_ratio,D,
 AMM_SINGLE_DEPOSIT,AMM_SINGLE_WITHDRAW,AMM_SWAP,
 EXTERNAL_AMM_SWAP,DEX_OFFER_CREATE,DEX_OFFER_FILL)
ROOT=Path(__file__).resolve().parent
UNIVERSE=Path(r"C:\Users\iamhu\Documents\Codex\2026-10-23\HF_PERSONAL_BOT_R019_R020_TEMPORAL_BACKTEST_FABRIC_ISOLATED\R020_HISTORICAL_UNIVERSE.json")
def setup():
 x=json.loads((ROOT/"R022_HISTORICAL_MESH_GRAPH.json").read_bytes())
 label={r["display"]:r["asset_id"] for r in x["design_core_nodes"]}
 universe=json.loads(UNIVERSE.read_bytes())
 rlusd=next(y["exact_asset_id"] for y in universe["assets"] if y.get("R015_label")=="RLUSD")
 anon=label["ANON"];treason=label["TREASON"];gallows=label["GALLOWS"]
 pools={
  "SIM_POOL_ANON_TREASON":{"account":"SIM_POOL_ANON_TREASON","assets":[anon,treason],
    "reserves":{anon:"1000",treason:"1000"},"lp_supply":"100","fee_raw":100},
  "SIM_POOL_TREASON_GALLOWS":{"account":"SIM_POOL_TREASON_GALLOWS","assets":[treason,gallows],
    "reserves":{treason:"500",gallows:"500"},"lp_supply":"50","fee_raw":200},
  "SIM_POOL_GALLOWS_RLUSD":{"account":"SIM_POOL_GALLOWS_RLUSD","assets":[gallows,rlusd],
    "reserves":{gallows:"400",rlusd:"800"},"lp_supply":"80","fee_raw":300}
 }
 wallet={"assets":{anon:"50",treason:"50",gallows:"50",rlusd:"1000"},
  "LP_tokens":{p:"0" for p in pools}}
 return {"schema":"HF_R022_SYNTHETIC_AMM_LP_LADDER_STATE_V1",
  "simulation_only":True,
  "pools":pools,"wallet":wallet,"open_dex_offers":[],"events":[]},label,rlusd
def demo():
 s,label,rlusd=setup()
 before=deepcopy(s)
 anon=label["ANON"];treason=label["TREASON"];gallows=label["GALLOWS"]
 def evt(**kw):
  kw["source_class"]="SYNTHETIC_RESEARCH_ONLY"
  return kw
 # Operator deposits what is relatively abundant, receives LP share (NOT the other token).
 s=apply_synthetic(s,evt(type=AMM_SINGLE_DEPOSIT,pool_id="SIM_POOL_ANON_TREASON",
      asset=anon,amount="10",LP_minted="0.47"))
 pool2_unchanged_after_initial_deposit=(before["pools"]["SIM_POOL_TREASON_GALLOWS"]==s["pools"]["SIM_POOL_TREASON_GALLOWS"])
 ratio_after_deposit=pool_ratio(s,"SIM_POOL_ANON_TREASON",anon,treason)
 lp_claim_before_external=share(s,"SIM_POOL_ANON_TREASON")
 # External agent's LATER AMM trade, not automatic consequence of the deposit.
 s=apply_synthetic(s,evt(type=EXTERNAL_AMM_SWAP,pool_id="SIM_POOL_ANON_TREASON",
      asset_in=treason,asset_out=anon,amount_in="4",amount_out="3.6"))
 lp_claim_after_external=share(s,"SIM_POOL_ANON_TREASON")
 # Explicit LP redemption ("harvesting") takes one chosen token and burns LP;
 # amount_out and LP_burned are hypothetical, NOT ledger-formula-computed.
 s=apply_synthetic(s,evt(type=AMM_SINGLE_WITHDRAW,pool_id="SIM_POOL_ANON_TREASON",
      asset=treason,amount_out="3",LP_burned="0.25"))
 # DEX maker ladder order does NOT automatically fill.
 s=apply_synthetic(s,evt(type=DEX_OFFER_CREATE,pool_id="SIM_POOL_GALLOWS_RLUSD",
      asset_sell=treason,asset_buy=rlusd,offer_amount_sell="2",
      crossing_result="NOT_CROSSED_IN_SYNTHETIC_FIXTURE"))
 # A separately modeled hypothetical fill updates token inventory, not AMM state.
 s=apply_synthetic(s,evt(type=DEX_OFFER_FILL,asset_sell=treason,asset_buy=rlusd,
      sold="2",received="2.1",fill_source="SYNTHETIC_FIXTURE_ONLY"))
 # Reinvest part of newly acquired quote token in a separate AMM.
 s=apply_synthetic(s,evt(type=AMM_SINGLE_DEPOSIT,pool_id="SIM_POOL_GALLOWS_RLUSD",
      asset=rlusd,amount="2",LP_minted="0.09"))
 # Continue across a third core pool over time.
 s=apply_synthetic(s,evt(type=AMM_SINGLE_DEPOSIT,pool_id="SIM_POOL_TREASON_GALLOWS",
      asset=gallows,amount="1",LP_minted="0.045"))
 out={
  "schema":"HF_R022_SYNTHETIC_LIQUIDITY_MINING_RECYCLING_TRACE_V1",
  "execution":"SYNTHETIC_ONLY_NO_LEDGER_ENGINE_PARITY",
  "synthetic_pool_count":3,"synthetic_action_count":len(s["events"]),
  "Core10_used":["ANON","TREASON","GALLOWS"],
  "anchor_used":"RLUSD_ISSUED_ASSET_EXACT_ID_FROM_R015",
  "single_sided_deposit_only_mints_LP":True,
  "single_sided_withdraw_redeems_LP_for_requested_token":True,
  "new_counterasset_from_deposit_without_withdrawal":False,
  "LP_gross_claim_before_later_external_swap":lp_claim_before_external,
  "LP_gross_claim_after_later_external_swap":lp_claim_after_external,
  "price_ratio_after_initial_deposit":ratio_after_deposit,
  "AMM_pool_2_unchanged_after_first_deposit":pool2_unchanged_after_initial_deposit,
  "synthetic_event_trace":s["events"],
  "ending_wallet_assets_only_synthetic":s["wallet"]["assets"],
  "ending_wallet_LP_only_synthetic":s["wallet"]["LP_tokens"],
  "no_automatic_cross_pool_rebalance":True,
  "non_synthetic_profit_proven":False,
  "current_pool_reserves_queried":False,
  "current_XMagnetic_UI_ratio_queried":False,
  "no_wallet_connection":True,"no_signing":True,"no_root_mutation":True}
 target=ROOT/"R022_SYNTHETIC_RECYCLING_CAUSAL_TRACE.json"
 with target.open("w",encoding="utf8",newline="\n") as f:json.dump(out,f,indent=2);f.write("\n")
 print(json.dumps({"synthetic_events":len(s["events"]),
   "deposit_only_mints_LP":out["single_sided_deposit_only_mints_LP"],
   "claim_changes_after_external_swap":lp_claim_before_external!=lp_claim_after_external,
   "source":"SYNTHETIC_ONLY_NO_LEDGER_EFFECTS"}))
if __name__=="__main__":demo()
