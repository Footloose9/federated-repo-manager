"""R022 reproducibility and fail-closed cases for historical graph + synthetic actions."""
from __future__ import annotations
import copy,json,unittest
from pathlib import Path
import r022_liquidity_strategy_kernel as k
import r022_demo
ROOT=Path(__file__).resolve().parent
def event(**x):return {"source_class":"SYNTHETIC_RESEARCH_ONLY",**x}
class R022Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.graph=json.loads((ROOT/"R022_HISTORICAL_MESH_GRAPH.json").read_bytes())
  cls.trace=json.loads((ROOT/"R022_SYNTHETIC_RECYCLING_CAUSAL_TRACE.json").read_bytes())
 def setUp(self):
  self.s,self.labels,self.rlusd=r022_demo.setup()
  self.A=self.labels["ANON"]
  self.T=self.labels["TREASON"]
  self.G=self.labels["GALLOWS"]
  self.P="SIM_POOL_ANON_TREASON"
 def deposit(self,s=None):
  return k.apply_synthetic(s or self.s,event(type=k.AMM_SINGLE_DEPOSIT,pool_id=self.P,
        asset=self.A,amount="10",LP_minted="0.47"))
 def test_01_complete_core_design_K10_45(self):
  self.assertEqual(len(self.graph["design_core_nodes"]),10)
  self.assertEqual(len(self.graph["core_pair_design"]),45)
  self.assertEqual(set(self.graph["design_complete_core_degrees"].values()),{9})
 def test_02_R015_all_45_core_coassociated(self):
  self.assertEqual(self.graph["counts"]["core10_pairs_with_R015_two_profile_historical_association"],45)
  self.assertTrue(all(v["R015_two_profile_pair_cooccurrence"] for v in self.graph["core_pair_design"].values()))
 def test_03_coassociation_not_ledger_object_proof(self):
  self.assertTrue(all(v["R015_pair_cooccurrence_is_not_ledger_pool_object_attestation"] for v in self.graph["core_pair_design"].values()))
 def test_04_full_historical_236_no_live_promotion(self):
  self.assertEqual(len(self.graph["historical_scoped_pool_accounts"]),236)
  self.assertFalse(self.graph["current_full_Hyperfabric_global_pool_completion"])
  self.assertTrue(all(x["is_live_now"]=="NOT_ESTABLISHED" for x in self.graph["historical_scoped_pool_accounts"]))
 def test_05_155_R010_137_R015_40_R017_not_concurrent(self):
  n=self.graph["counts"]
  self.assertEqual((n["R010_wallet_positive_LP_pools"],n["R015_profile_referenced_pool_accounts"],n["R017_historical_pinned_amm_pairs"]),(155,137,40))
  self.assertNotEqual(self.graph["source_pins"]["R015_risk"],self.graph["source_pins"]["R017_AMM_graph"])
  self.assertTrue(self.graph["R015_and_R010_pins_not_joint_execution_snapshot"])
 def test_06_no_silent_resolution_123_unknown_accounts(self):
  self.assertEqual(self.graph["counts"]["accounts_needing_identity_reconciliation"],123)
  self.assertEqual(self.graph["counts"]["R010_wallet_pair_unresolved_count"],61)
 def test_07_synthetic_state_valid(self):
  self.assertTrue(k.check(self.s))
  self.assertTrue(self.s["simulation_only"])
 def test_08_single_deposit_increases_only_one_reserve_and_mints_LP(self):
  before=copy.deepcopy(self.s)
  s=self.deposit()
  self.assertEqual(k.D(s["pools"][self.P]["reserves"][self.A]),k.D(before["pools"][self.P]["reserves"][self.A])+10)
  self.assertEqual(s["pools"][self.P]["reserves"][self.T],before["pools"][self.P]["reserves"][self.T])
  self.assertEqual(k.D(s["wallet"]["LP_tokens"][self.P]),k.D("0.47"))
  self.assertEqual(k.D(s["wallet"]["assets"][self.T]),k.D(before["wallet"]["assets"][self.T]))
 def test_09_no_other_pool_mutation_from_deposit(self):
  before=copy.deepcopy(self.s);s=self.deposit()
  for pool in before["pools"]:
   if pool!=self.P:self.assertEqual(s["pools"][pool],before["pools"][pool])
 def test_10_ratio_changes_with_liquidity_deposit(self):
  original=k.pool_ratio(self.s,self.P,self.A,self.T)
  added=k.pool_ratio(self.deposit(),self.P,self.A,self.T)
  self.assertNotEqual(original,added)
 def test_11_LP_claim_changes_after_external_later_swap(self):
  s=self.deposit()
  claim=k.share(s,self.P)
  s=k.apply_synthetic(s,event(type=k.EXTERNAL_AMM_SWAP,pool_id=self.P,
     asset_in=self.T,asset_out=self.A,amount_in="4",amount_out="3.6"))
  self.assertNotEqual(k.share(s,self.P),claim)
  self.assertEqual(s["wallet"]["assets"][self.A],"40")
  self.assertEqual(s["wallet"]["assets"][self.T],"50")
 def test_12_harvest_requires_explicit_withdrawal(self):
  s=self.deposit()
  self.assertEqual(s["wallet"]["assets"][self.T],"50")
  s=k.apply_synthetic(s,event(type=k.AMM_SINGLE_WITHDRAW,pool_id=self.P,
    asset=self.T,amount_out="3",LP_burned="0.25"))
  self.assertEqual(s["wallet"]["assets"][self.T],"53")
  self.assertEqual(s["wallet"]["LP_tokens"][self.P],"0.22")
 def test_13_withdrawal_cannot_spend_more_LP_than_held(self):
  with self.assertRaisesRegex(k.Refusal,"INSUFFICIENT_LP"):
   k.apply_synthetic(self.s,event(type=k.AMM_SINGLE_WITHDRAW,pool_id=self.P,
     asset=self.T,amount_out="3",LP_burned="0.25"))
 def test_14_single_deposit_refuses_zero_mint(self):
  with self.assertRaisesRegex(k.Refusal,"NONPOSITIVE_SINGLE_DEPOSIT"):
   k.apply_synthetic(self.s,event(type=k.AMM_SINGLE_DEPOSIT,pool_id=self.P,
     asset=self.A,amount="10",LP_minted="0"))
 def test_15_swap_changes_only_touched_pool_and_wallet(self):
  before=copy.deepcopy(self.s)
  s=k.apply_synthetic(self.s,event(type=k.AMM_SWAP,pool_id=self.P,
   asset_in=self.A,asset_out=self.T,amount_in="2",amount_out="1.5"))
  self.assertEqual(s["wallet"]["assets"][self.A],"48")
  self.assertEqual(s["wallet"]["assets"][self.T],"51.5")
  self.assertEqual(s["pools"]["SIM_POOL_GALLOWS_RLUSD"],before["pools"]["SIM_POOL_GALLOWS_RLUSD"])
 def test_16_external_AMM_action_does_not_change_simulated_wallet(self):
  before=copy.deepcopy(self.s)
  s=k.apply_synthetic(self.s,event(type=k.EXTERNAL_AMM_SWAP,pool_id=self.P,
   asset_in=self.A,asset_out=self.T,amount_in="2",amount_out="1.5"))
  self.assertEqual(s["wallet"],before["wallet"])
 def test_17_non_crossing_offer_does_not_fill(self):
  before=copy.deepcopy(self.s)
  s=k.apply_synthetic(self.s,event(type=k.DEX_OFFER_CREATE,pool_id=self.P,
    asset_sell=self.A,asset_buy=self.T,offer_amount_sell="3",
    crossing_result="NOT_CROSSED_IN_SYNTHETIC_FIXTURE"))
  self.assertEqual(s["pools"],before["pools"])
  self.assertEqual(s["wallet"],before["wallet"])
  self.assertEqual(len(s["open_dex_offers"]),1)
 def test_18_unqualified_offer_crossing_claim_rejected(self):
  with self.assertRaisesRegex(k.Refusal,"REAL_OFFER_CREATE_MAY_CROSS_IMMEDIATELY"):
   k.apply_synthetic(self.s,event(type=k.DEX_OFFER_CREATE,pool_id=self.P,
   asset_sell=self.A,asset_buy=self.T,offer_amount_sell="3",crossing_result="UNKNOWN"))
 def test_19_later_synthetic_DEX_fill_recycles_inventory(self):
  s=k.apply_synthetic(self.s,event(type=k.DEX_OFFER_FILL,
    asset_sell=self.A,asset_buy=self.T,sold="3",received="3.1",
    fill_source="SYNTHETIC_FIXTURE_ONLY"))
  self.assertEqual(s["wallet"]["assets"][self.A],"47")
  self.assertEqual(s["wallet"]["assets"][self.T],"53.1")
  self.assertFalse(s["events"][-1]["can_submit"])
 def test_20_real_or_forged_ledger_token_refused(self):
  with self.assertRaisesRegex(k.Refusal,"REAL_LEDGER_OR_UNATTESTED_EVENT_REFUSED"):
   k.apply_synthetic(self.s,{"source_class":"LEDGER_VALIDATED_ROOT_GRANTED",
    "type":k.AMM_SINGLE_DEPOSIT,"pool_id":self.P,"asset":self.A,
    "amount":"10","LP_minted":"0.47"})
 def test_21_negative_reserve_prevented(self):
  with self.assertRaisesRegex(k.Refusal,"POOL_RESERVE_NONPOSITIVE"):
   k.apply_synthetic(self.deposit(),event(type=k.AMM_SINGLE_WITHDRAW,pool_id=self.P,
    asset=self.A,amount_out="2000",LP_burned="0.25"))
 def test_22_bad_trading_fee_rejected(self):
  bad=copy.deepcopy(self.s)
  bad["pools"][self.P]["fee_raw"]=1001
  with self.assertRaisesRegex(k.Refusal,"AMM_TRADING_FEE_INVALID"):k.check(bad)
 def test_23_proportional_withdraw_obeys_share_and_no_single_fee_assumption(self):
  s=self.deposit();held=k.D(s["wallet"]["LP_tokens"][self.P])
  initial=k.D(s["pools"][self.P]["lp_supply"])
  s=k.apply_synthetic(s,event(type=k.AMM_PROPORTIONAL_WITHDRAW,pool_id=self.P,LP_burned="0.10"))
  self.assertEqual(k.D(s["wallet"]["LP_tokens"][self.P]),held-k.D("0.10"))
  self.assertEqual(k.D(s["pools"][self.P]["lp_supply"]),initial-k.D("0.10"))
 def test_24_full_recycling_demo_has_seven_non_executable_steps(self):
  self.assertEqual(self.trace["synthetic_action_count"],7)
  self.assertTrue(self.trace["AMM_pool_2_unchanged_after_first_deposit"])
  self.assertEqual(self.trace["execution"],"SYNTHETIC_ONLY_NO_LEDGER_ENGINE_PARITY")
  self.assertTrue(all(not e["can_submit"] and not e["other_AMMs_automatically_rebalanced"] for e in self.trace["synthetic_event_trace"]))
 def test_25_LP_fee_benefit_is_not_instant_cash_profit(self):
  p=k.share(self.deposit(),self.P)
  self.assertFalse(p["assessed_current_cash_profit"])
  self.assertTrue(p["LP_fees_are_part_of_pool_claim_not_a_direct_cash_payout"])
if __name__=="__main__":unittest.main(verbosity=2)
