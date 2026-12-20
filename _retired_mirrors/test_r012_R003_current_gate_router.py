"""Cold Root-first routing adversarial tests. No native execution."""
from __future__ import annotations
import copy,importlib.util,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("root_first_r003",HERE/"r012_R003_current_gate_router.py")
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
B={"available":True,"store_current":True,"ready_count":0}
ROOT={"root_id":"M001","root_protected_authority":"NONE"}
def intent(domain="ROOT_LOCAL_DEVELOPMENT",effects=None,requires_pb=False,mut=False,prod=False):
 return {"domain":domain,"effects_requested":effects if effects is not None else ["local:source"],"needs_pb_for_root_work":requires_pb,"pb_mutation_requested":mut,"production_effect_requested":prod}
def evaluate(i=None,pb=None,root=None,gate=True,permission=True,collision=True):
 return M.classify(i if i is not None else intent(),
      pb if pb is not None else B,root if root is not None else ROOT,
      source_gate_pass=gate,owner_local_permission=permission,
      collision_clear=collision)
class TestRootFirst(unittest.TestCase):
 def assertRejected(self,fn,code=None):
  with self.assertRaises(M.Hold) as ctx:fn()
  if code:self.assertIn(code,str(ctx.exception))
 def test_01_actual_existing_gate_sha(self):self.assertEqual(M.selected_gate()["selected_gate_sha256"],M.GATE_SHA)
 def test_02_base_root_local_allowed(self):self.assertEqual(evaluate()["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_03_pb_zero_not_root_veto(self):self.assertTrue(evaluate()["pb_ready_work_never_root_veto"])
 def test_04_pb_1_not_root_governor(self):self.assertEqual(evaluate(pb={**B,"ready_count":1})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_05_pb_99_not_root_governor(self):self.assertEqual(evaluate(pb={**B,"ready_count":99})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_06_pb_unavailable_root_continues(self):self.assertEqual(evaluate(pb={**B,"available":False})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_07_pb_stale_root_continues(self):self.assertEqual(evaluate(pb={**B,"store_current":False})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_08_root_no_source_gate_holds(self):self.assertEqual(evaluate(gate=False)["status"],"HOLD_ROOT_LOCAL_SCOPE_OR_COLLISION")
 def test_09_root_no_owner_scope_holds(self):self.assertEqual(evaluate(permission=False)["status"],"HOLD_ROOT_LOCAL_SCOPE_OR_COLLISION")
 def test_10_root_collision_holds(self):self.assertEqual(evaluate(collision=False)["status"],"HOLD_ROOT_LOCAL_SCOPE_OR_COLLISION")
 def test_11_pb_root_mission_veto_refused(self):self.assertRejected(lambda:evaluate(i=intent(requires_pb=True)),"PB_ROOT_MISSION_GOVERNANCE_REFUSED")
 def test_12_root_local_pb_write_disguised_refused(self):self.assertRejected(lambda:evaluate(i=intent(mut=True)))
 def test_13_root_local_production_disguised_refused(self):self.assertRejected(lambda:evaluate(i=intent(prod=True)))
 def test_14_root_local_unbounded_path_refused(self):self.assertRejected(lambda:evaluate(i=intent(effects=["C:\\Windows\\System32"])))
 def test_15_root_local_extra_effect_rejected(self):self.assertRejected(lambda:evaluate(i=intent(effects=["local:test","pb:write"])))
 def test_16_root_local_named_two_actions(self):self.assertEqual(evaluate(i=intent(effects=["local:source","local:qa"]))["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_17_root_local_outputs_no_native_acceptance(self):self.assertEqual(evaluate()["native_root_authority_effect"],"NONE")
 def test_18_root_local_no_claim_or_lease(self):self.assertTrue(evaluate()["no_work_claim_or_lease"])
 def test_19_optional_pb_donor_available(self):self.assertEqual(evaluate(i=intent("PB_DONOR_READ",["read:pb-source"]))["status"],"PASS_PB_OPTIONAL_SOURCE_PINNED_READ_ONLY")
 def test_20_optional_pb_donor_unavailable(self):self.assertEqual(evaluate(i=intent("PB_DONOR_READ",["read:pb-source"]),pb={**B,"available":False})["status"],"HOLD_OPTIONAL_PB_DONOR_UNAVAILABLE_ROOT_UNAFFECTED")
 def test_21_optional_pb_donor_stale(self):self.assertEqual(evaluate(i=intent("PB_DONOR_READ",["read:pb-source"]),pb={**B,"store_current":False})["status"],"HOLD_OPTIONAL_PB_DONOR_UNAVAILABLE_ROOT_UNAFFECTED")
 def test_22_pb_read_cannot_mutate(self):self.assertRejected(lambda:evaluate(i=intent("PB_DONOR_READ",["read:pb"],mut=True)))
 def test_23_pb_read_cannot_be_production(self):self.assertRejected(lambda:evaluate(i=intent("PB_DONOR_READ",["read:pb"],prod=True)))
 def test_24_pb_read_cannot_be_unbounded(self):self.assertRejected(lambda:evaluate(i=intent("PB_DONOR_READ",["write:pb"])))
 def test_25_pb_native_write_requires_effect_owner(self):self.assertEqual(evaluate(i=intent("PB_CONSTITUENT_EFFECT",["pb:write"],mut=True))["status"],"HOLD_PB_NATIVE_EFFECT_OWNER_TASK_LEASE_AND_SCOPE")
 def test_26_pb_write_still_hold_with_ready_100(self):self.assertEqual(evaluate(i=intent("PB_CONSTITUENT_EFFECT",["pb:write"],mut=True),pb={**B,"ready_count":100})["status"],"HOLD_PB_NATIVE_EFFECT_OWNER_TASK_LEASE_AND_SCOPE")
 def test_27_pb_write_must_declare_mutation(self):self.assertRejected(lambda:evaluate(i=intent("PB_CONSTITUENT_EFFECT",["pb:write"])))
 def test_28_pb_effect_no_protected_write(self):self.assertEqual(evaluate(i=intent("PB_CONSTITUENT_EFFECT",["pb:write"],mut=True))["PB_native_effects"],0)
 def test_29_root_native_store_holds(self):self.assertEqual(evaluate(i=intent("ROOT_PROTECTED_EFFECT",["root:store"],prod=True))["status"],"HOLD_ROOT_EFFECT_SIDE_ISSUER_WITNESS_REGISTRAR")
 def test_30_root_native_future_self_claim_still_holds(self):
  self.assertEqual(evaluate(i=intent("ROOT_PROTECTED_EFFECT",["root:store"],prod=True),root={**ROOT,"root_protected_authority":"QUALIFIED_EXTERNAL_UNVERIFIED"})["status"],"HOLD_ROOT_EFFECT_SIDE_ISSUER_WITNESS_REGISTRAR")
 def test_31_mixed_root_and_pb_read(self):self.assertEqual(evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build","read:pb"]))["status"],"PASS_ROOT_LOCAL_PB_DONOR_OPTIONAL")
 def test_32_mixed_pb_offline_root_continues(self):
  v=evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build","read:pb"]),pb={**B,"available":False})
  self.assertIn("PB_OPTIONAL_IMPORT_HOLD_ROOT_CONTINUES",v["permitted_candidate_routes"])
 def test_33_mixed_pb_stale_root_continues(self):
  v=evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build","read:pb"]),pb={**B,"store_current":False})
  self.assertIn("SOURCE_BOUND_ROOT_LOCAL_CANDIDATE",v["permitted_candidate_routes"])
 def test_34_mixed_pb_mutation_refused(self):self.assertRejected(lambda:evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build","pb:write"],mut=True)))
 def test_35_mixed_prod_refused(self):self.assertRejected(lambda:evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build"],prod=True)))
 def test_36_mixed_collision_held(self):self.assertEqual(evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build"]),collision=False)["status"],"HOLD_ROOT_LOCAL_SCOPE_OR_COLLISION")
 def test_37_pb_cannot_be_root_governor(self):self.assertRejected(lambda:evaluate(i=intent("MIXED_ROOT_WITH_PB_DONOR",["local:build"],requires_pb=True)))
 def test_38_unsupported_domain_refused(self):self.assertRejected(lambda:evaluate(i=intent("TAMPERED",["local:a"])))
 def test_39_empty_effects_can_be_safe(self):self.assertEqual(evaluate(i=intent(effects=[]))["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_40_unbounded_effects_refused(self):self.assertRejected(lambda:evaluate(i=intent(effects=["local:x"]*9)))
 def test_41_effect_nonstring_refused(self):self.assertRejected(lambda:evaluate(i=intent(effects=[{"cmd":"rm"}])))
 def test_42_effect_overlong_refused(self):self.assertRejected(lambda:evaluate(i=intent(effects=["local:"+"X"*90])))
 def test_43_pb_negative_count_not_root_veto(self):self.assertEqual(evaluate(pb={**B,"ready_count":-1})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_44_pb_ready_string_not_root_veto(self):self.assertEqual(evaluate(pb={**B,"ready_count":"0"})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_45_pb_availability_not_bool_not_root_veto(self):self.assertEqual(evaluate(pb={**B,"available":"yes"})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_46_source_gate_not_bool_refused(self):self.assertRejected(lambda:evaluate(gate="true"))
 def test_47_root_id_unqualified_refused(self):self.assertRejected(lambda:evaluate(root={**ROOT,"root_id":"PB"}))
 def test_48_unknown_root_authority_refused(self):self.assertRejected(lambda:evaluate(root={**ROOT,"root_protected_authority":"SUPERUSER"}))
 def test_49_missing_intent_key_refused(self):
  q=intent();del q["domain"];self.assertRejected(lambda:evaluate(i=q))
 def test_50_extra_intent_key_refused(self):
  q=intent();q["root_grant"]=True;self.assertRejected(lambda:evaluate(i=q))
 def test_51_missing_pb_context_not_root_veto(self):self.assertEqual(evaluate(pb={})["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_52_no_protected_root_or_pb_effect_from_route(self):
  cases=[intent(),intent("ROOT_PROTECTED_EFFECT",["root:store"],prod=True),intent("PB_CONSTITUENT_EFFECT",["pb:task"],mut=True)]
  for c in cases:
   x=evaluate(i=c)
   self.assertEqual(x["execution_effect"],"NONE")
   self.assertEqual(x["PB_native_effects"],0)
 def test_53_duplicate_json_key_refused(self):
  self.assertRejected(lambda:M.strict_parse(b'{"a":1,"a":2}'),"DUPLICATE_JSON_KEY")
 def test_54_owner_principal_remains_mission_owner(self):self.assertTrue(evaluate()["human_principal_mission_owner"])
 def test_55_constituent_not_root_grant(self):self.assertTrue(evaluate()["pb_store_integrity_does_not_inherit_root_authority"])
 def test_56_no_pb_object_root_local_unblocked(self):
  self.assertEqual(M.classify(intent(),None,ROOT,source_gate_pass=True,owner_local_permission=True,collision_clear=True)["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
 def test_57_no_pb_object_root_protected_holds_issuer(self):
  self.assertEqual(M.classify(intent("ROOT_PROTECTED_EFFECT",["root:store"],prod=True),None,ROOT)["status"],"HOLD_ROOT_EFFECT_SIDE_ISSUER_WITNESS_REGISTRAR")
 def test_58_no_pb_object_mixed_root_still_proceeds(self):
  res=M.classify(intent("MIXED_ROOT_WITH_PB_DONOR",["local:build","read:pb"]),None,ROOT,source_gate_pass=True,owner_local_permission=True,collision_clear=True)
  self.assertEqual(res["status"],"PASS_ROOT_LOCAL_PB_DONOR_OPTIONAL")
  self.assertIn("PB_OPTIONAL_IMPORT_HOLD_ROOT_CONTINUES",res["permitted_candidate_routes"])
 def test_59_pb_donor_requires_status(self):
  self.assertRejected(lambda:M.classify(intent("PB_DONOR_READ",["read:pb"]),None,ROOT))
 def test_60_pb_mutation_requires_status(self):
  self.assertRejected(lambda:M.classify(intent("PB_CONSTITUENT_EFFECT",["pb:write"],mut=True),None,ROOT))
 def test_61_pb_donor_rejects_malformed_data(self):
  self.assertRejected(lambda:M.classify(intent("PB_DONOR_READ",["read:pb"]),{"available":"yes"},ROOT))
 def test_62_pb_inaccessible_even_when_poisoned_no_root_veto(self):
  self.assertEqual(M.classify(intent(),{"unexpected":"corruption"},ROOT,source_gate_pass=True,owner_local_permission=True,collision_clear=True)["status"],"PASS_OWNER_LOCAL_ROOT_INDEPENDENT_OF_PB")
if __name__=="__main__":unittest.main(verbosity=2)
