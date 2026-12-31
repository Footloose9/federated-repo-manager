"""R022 causal XRPL AMM liquidity-action research kernel, SYNTHETIC_ONLY.

This does NOT compute exact XLS-30 LP-token issuance/redemption, which depends
on pool reserves, TradingFee, rounding, modes and ledger engine. For explicitly
SYNTHETIC transactions, caller supplies expected mint/burn/output and the
engine verifies reserve, LP and cash-flow conservation for a declared event.
NEVER sign, submit, or construct a transaction for live execution.
"""
from __future__ import annotations
from copy import deepcopy
from decimal import Decimal,InvalidOperation
from typing import Any
import re

class Refusal(ValueError):pass
AMM_SINGLE_DEPOSIT="AMMDeposit_single"
AMM_SINGLE_WITHDRAW="AMMWithdraw_single"
AMM_PROPORTIONAL_WITHDRAW="AMMWithdraw_proportional"
AMM_SWAP="AMM_swap"
EXTERNAL_AMM_SWAP="EXTERNAL_AMM_swap"
DEX_OFFER_CREATE="DEX_non_crossing_offer_create"
DEX_OFFER_FILL="DEX_offer_fill"
ALLOWED={AMM_SINGLE_DEPOSIT,AMM_SINGLE_WITHDRAW,AMM_PROPORTIONAL_WITHDRAW,
 AMM_SWAP,EXTERNAL_AMM_SWAP,DEX_OFFER_CREATE,DEX_OFFER_FILL}
def need(test,error):
 if not test:raise Refusal(error)
def D(raw):
 need(isinstance(raw,str) and len(raw)<100 and bool(re.fullmatch(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?",raw)),
      "POSITIVE_DECIMAL_STRING_REQUIRED")
 try:v=Decimal(raw)
 except InvalidOperation as e:raise Refusal("AMOUNT_DECIMAL_INVALID") from e
 need(v.is_finite() and v>=0 and -100<=v.as_tuple().exponent<=100,"AMOUNT_INVALID")
 return v
def string(d):return str(d)
def asset_ok(asset):
 need(isinstance(asset,str) and
      (asset=="XRPL_MAINNET:NATIVE:XRP" or asset.startswith("XRPL_MAINNET:ISSUED:")),
      "EXACT_XRPL_ISSUE_REQUIRED")
 if asset!="XRPL_MAINNET:NATIVE:XRP":
  issue=asset.split(":")
  need(len(issue)==4 and len(issue[2])==40 and len(issue[3])>=25,
        "ISSUE_CURRENCY160_OR_ISSUER_MISSING")
def check(state):
 need(state.get("schema")=="HF_R022_SYNTHETIC_AMM_LP_LADDER_STATE_V1","SYNTHETIC_SCHEMA_REQUIRED")
 need(state.get("simulation_only") is True,"NON_SYNTHETIC_STATE_REFUSED")
 need(isinstance(state.get("pools"),dict) and state["pools"],"POOLS_REQUIRED")
 need(isinstance(state.get("wallet"),dict),"SYNTHETIC_WALLET_REQUIRED")
 need(isinstance(state["wallet"].get("assets"),dict),"ASSETS_MISSING")
 need(isinstance(state["wallet"].get("LP_tokens"),dict),"LP_TOKENS_MISSING")
 for a,b in state["wallet"]["assets"].items():
  asset_ok(a);D(b)
 for pool_id,p in state["pools"].items():
  need(pool_id==p["account"],"POOL_ACCOUNT_MISMATCH")
  assets=p["assets"]
  need(len(assets)==2 and assets[0]!=assets[1],"POOL_PAIR_INVALID")
  for a in assets:
   asset_ok(a)
   need(a in p["reserves"],"POOL_MISSING_RESERVE")
   need(D(p["reserves"][a])>0,"POOL_EMPTY_OR_NEGATIVE")
  need(D(p["lp_supply"])>0,"LP_SUPPLY_INVALID")
  need(type(p["fee_raw"]) is int and 0<=p["fee_raw"]<=1000,"AMM_TRADING_FEE_INVALID")
  held=D(state["wallet"]["LP_tokens"].get(pool_id,"0"))
  need(held<=D(p["lp_supply"]),"WALLET_LP_EXCEEDS_TOTAL")
 need(isinstance(state.get("open_dex_offers"),list),"DEX_LIST_INVALID")
 return True
def wallet_amount(state,a):return D(state["wallet"]["assets"].get(a,"0"))
def wallet_set(state,a,v):
 need(v>=0,"INSUFFICIENT_WALLET_ASSET")
 state["wallet"]["assets"][a]=string(v)
def lp_amount(state,p):return D(state["wallet"]["LP_tokens"].get(p,"0"))
def lp_set(state,p,v):
 need(v>=0,"INSUFFICIENT_WALLET_LP")
 state["wallet"]["LP_tokens"][p]=string(v)
def reserve(pool,a):return D(pool["reserves"][a])
def pool_set(pool,a,v):
 need(v>0,"POOL_RESERVE_NONPOSITIVE")
 pool["reserves"][a]=string(v)
def share(state,pool_id):
 check(state)
 p=state["pools"][pool_id]
 ratio=lp_amount(state,pool_id)/D(p["lp_supply"])
 # Proportional gross claim only; real single-sided withdrawals charge fees,
 # and issuer restrictions/precision can prevent realization.
 return {"LP_fraction":string(ratio),
  "underlying_before_single_sided_withdrawal_fees":{
    a:string(reserve(p,a)*ratio) for a in p["assets"]},
  "assessed_current_cash_profit":False,
  "LP_fees_are_part_of_pool_claim_not_a_direct_cash_payout":True}
def pool_ratio(state,pool_id,from_asset,to_asset):
 check(state)
 p=state["pools"][pool_id]
 need(from_asset in p["reserves"] and to_asset in p["reserves"] and from_asset!=to_asset,
      "WRONG_POOL_ASSETS")
 return string(reserve(p,to_asset)/reserve(p,from_asset))
def apply_synthetic(state,event:dict):
 check(state)
 need(isinstance(event,dict) and event.get("source_class")=="SYNTHETIC_RESEARCH_ONLY",
      "REAL_LEDGER_OR_UNATTESTED_EVENT_REFUSED")
 kind=event.get("type")
 need(kind in ALLOWED,"UNQUALIFIED_TRANSACTION_TYPE")
 before=deepcopy(state)
 result=deepcopy(state)
 affected=set()
 trade_asset_changes={}
 lp_changes={}
 effects=[]
 pool_id=event.get("pool_id")
 if kind!=DEX_OFFER_FILL:
  need(pool_id in result["pools"],"UNKNOWN_POOL_ACCOUNT")
  pool=result["pools"][pool_id]
  assets=pool["assets"]
 if kind==AMM_SINGLE_DEPOSIT:
  asset=event.get("asset")
  need(asset in assets,"DEPOSIT_ISSUE_NOT_IN_POOL")
  amount=D(event.get("amount"))
  minted=D(event.get("LP_minted"))
  need(amount>0 and minted>0,"NONPOSITIVE_SINGLE_DEPOSIT")
  wallet_set(result,asset,wallet_amount(result,asset)-amount)
  pool_set(pool,asset,reserve(pool,asset)+amount)
  pool["lp_supply"]=string(D(pool["lp_supply"])+minted)
  lp_set(result,pool_id,lp_amount(result,pool_id)+minted)
  affected.add(pool_id)
  trade_asset_changes[asset]=string(-amount)
  lp_changes[pool_id]=string(minted)
  effects.append("DIRECT_POOL_SINGLE_ASSET_RESERVE_INCREASE")
  effects.append("DIRECT_MINT_LP_TOKENS_TO_PROVIDER")
 elif kind==AMM_SINGLE_WITHDRAW:
  asset=event.get("asset")
  need(asset in assets,"WITHDRAW_ISSUE_NOT_IN_POOL")
  amount=D(event.get("amount_out"))
  burned=D(event.get("LP_burned"))
  need(amount>0 and burned>0,"NONPOSITIVE_SINGLE_WITHDRAW")
  need(lp_amount(result,pool_id)>=burned,"INSUFFICIENT_LP")
  pool_set(pool,asset,reserve(pool,asset)-amount)
  pool["lp_supply"]=string(D(pool["lp_supply"])-burned)
  wallet_set(result,asset,wallet_amount(result,asset)+amount)
  lp_set(result,pool_id,lp_amount(result,pool_id)-burned)
  affected.add(pool_id)
  trade_asset_changes[asset]=string(amount);lp_changes[pool_id]=string(-burned)
  effects.extend(["DIRECT_POOL_SINGLE_RESERVE_DECREASE",
                  "DIRECT_REDEEM_LP_TOKENS_FOR_ONE_ASSET"])
 elif kind==AMM_PROPORTIONAL_WITHDRAW:
  burned=D(event.get("LP_burned"))
  supply=D(pool["lp_supply"])
  need(burned>0 and burned<=lp_amount(result,pool_id) and burned<supply,
       "LP_WITHDRAW_EXCEEDS_AVAILABLE_OR_EMPTIES_POOL")
  fraction=burned/supply
  for a in assets:
   out=reserve(pool,a)*fraction
   pool_set(pool,a,reserve(pool,a)-out)
   wallet_set(result,a,wallet_amount(result,a)+out)
   trade_asset_changes[a]=string(out)
  pool["lp_supply"]=string(supply-burned)
  lp_set(result,pool_id,lp_amount(result,pool_id)-burned)
  affected.add(pool_id)
  lp_changes[pool_id]=string(-burned)
  effects.append("DIRECT_PROPORTIONAL_RESERVE_AND_LP_REDEMPTION")
 elif kind in (AMM_SWAP,EXTERNAL_AMM_SWAP):
  a,b=event.get("asset_in"),event.get("asset_out")
  need(a in assets and b in assets and a!=b,"SWAP_WRONG_ASSETS")
  i=D(event.get("amount_in"));o=D(event.get("amount_out"))
  need(i>0 and o>0 and o<reserve(pool,b),"SWAP_AMOUNTS_INVALID")
  if kind==AMM_SWAP:
   wallet_set(result,a,wallet_amount(result,a)-i)
   wallet_set(result,b,wallet_amount(result,b)+o)
   trade_asset_changes[a]=string(-i);trade_asset_changes[b]=string(o)
  pool_set(pool,a,reserve(pool,a)+i)
  pool_set(pool,b,reserve(pool,b)-o)
  affected.add(pool_id)
  effects.append("DIRECT_AMM_SWAP_RESERVE_CHANGE")
  if kind==EXTERNAL_AMM_SWAP:effects.append("WALLET_NOT_COUNTERPARTY_OF_EXTERNAL_TRADE")
 elif kind==DEX_OFFER_CREATE:
  # A real XRPL OfferCreate can cross an order or AMM immediately.
  # This is explicitly a synthetic non-crossing offer. Caller cannot pretend
  # a submitted offer in a real ledger has zero execution without metadata.
  need(event.get("crossing_result")=="NOT_CROSSED_IN_SYNTHETIC_FIXTURE",
       "REAL_OFFER_CREATE_MAY_CROSS_IMMEDIATELY")
  a,b=event.get("asset_sell"),event.get("asset_buy")
  need(isinstance(a,str) and isinstance(b,str) and a!=b,
       "DEX_ASSET_PAIR_INVALID")
  asset_ok(a);asset_ok(b)
  amount=D(event.get("offer_amount_sell"))
  need(amount>0,"DEX_OFFER_NONPOSITIVE")
  result["open_dex_offers"].append({
   "offer_id":"SYNTHETIC_"+str(len(result["open_dex_offers"])+1),
   "asset_sell":a,"asset_buy":b,"offer_amount_sell":string(amount),
   "source_class":"NONCROSSING_SYNTHETIC_ONLY",
   "funded_real_book_depth":False})
  effects.append("NON_CROSSING_SYNTHETIC_DEX_OFFER_RECORD")
 elif kind==DEX_OFFER_FILL:
  # Distinct execution evidence from a separate counterparty/venue.
  need(event.get("fill_source")=="SYNTHETIC_FIXTURE_ONLY",
       "DEX_FILL_NEEDS_QUALIFIED_LEDGER_METADATA")
  a,b=event.get("asset_sell"),event.get("asset_buy")
  asset_ok(a);asset_ok(b);need(a!=b,"DEX_SAME_ASSET")
  amount=D(event.get("sold"));received=D(event.get("received"))
  need(amount>0 and received>0,"DEX_FILL_NONPOSITIVE")
  wallet_set(result,a,wallet_amount(result,a)-amount)
  wallet_set(result,b,wallet_amount(result,b)+received)
  trade_asset_changes[a]=string(-amount)
  trade_asset_changes[b]=string(received)
  effects.append("SYNTHETIC_DEX_FILL_INVENTORY_CHANGE")
 check(result)
 before_accounts=set(before["pools"]);after_accounts=set(result["pools"])
 need(before_accounts==after_accounts,"NONLOCAL_POOL_CREATED")
 for other in before["pools"]:
  if other not in affected:
   need(before["pools"][other]==result["pools"][other],"UNDECLARED_OTHER_POOL_MUTATION")
 result["events"]=result.get("events",[])+[{
  "sequence":len(result.get("events",[]))+1,
  "type":kind,"source_class":"SYNTHETIC_RESEARCH_ONLY",
  "directly_mutated_AMM_accounts":sorted(affected),
  "wallet_asset_changes":trade_asset_changes,
  "wallet_LP_changes":lp_changes,
  "direct_effects":effects,
  "other_AMMs_automatically_rebalanced":False,
  "subsequent_arbitrage_automatically_assumed":False,
  "LP_token_mint_burn_matches_ledger_engine":"NOT_QUALIFIED",
  "can_submit":False,
  "net_profit_not_qualified":True}]
 return result
