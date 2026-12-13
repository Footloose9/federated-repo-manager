import unittest
from Faculties.pneuma_continuity import build_continuity_frame,material_change
class PneumaTests(unittest.TestCase):
 def test_frame_preserves_resume_anchor_without_authority(self):
  f=build_continuity_frame('E1','G1',{'next_frontier':'C1','status':'PASS'})
  self.assertEqual(f['continuity_status'],'RESUME_ANCHOR_BOUND');self.assertEqual(f['resume_anchor'],'E1');self.assertFalse(f['native_root_accepted']);self.assertEqual(f['authority_effect'],'NONE')
 def test_stable_replay_is_not_material_change(self):
  a=build_continuity_frame('E1','G1',{'next_frontier':'C1'});b=build_continuity_frame('E2','G1',{'next_frontier':'C1'});self.assertFalse(material_change(a,b))
 def test_new_generation_is_material_change(self):
  a=build_continuity_frame('E1','G1',{'next_frontier':'C1'});b=build_continuity_frame('E2','G2',{'next_frontier':'C1'});self.assertTrue(material_change(a,b))
from Faculties import pneuma_continuity as p
import copy

class PneumaRegressionTests(unittest.TestCase):
 def frame(self, frontier, event="A", source="S1"):
  return p.build_continuity_frame(event, source, frontier)
 def test_report_only_without_typed_keys_is_stable(self):
  a=self.frame({"operational_generation_digest":"G","reporting_digest":"r1"})
  b=self.frame({"operational_generation_digest":"G","reporting_digest":"r2"},"B","S2")
  self.assertFalse(p.material_change(a,b))
 def test_report_only_legacy_cycle_closes(self):
  a=self.frame({"reporting_digest":"a","next_frontier":"C"})
  b=self.frame({"reporting_digest":"b","next_frontier":"C"})
  c=p.close_cycle(a,b)
  self.assertEqual(c["continuity_status"],"STABLE_REPLAY_CLOSED")
  self.assertTrue(c["reporting_only_change_ignored"])
 def test_all_declared_reporting_keys_are_ignored_in_legacy_mode(self):
  for key in p.REPORTING_ONLY_KEYS:
   with self.subTest(key=key):
    a=self.frame({"next_frontier":"C",key:"r1"})
    b=self.frame({"next_frontier":"C",key:"r2"})
    self.assertFalse(p.material_change(a,b))
 def test_report_add_and_remove_not_material(self):
  a=self.frame({"next_frontier":"C"})
  b=self.frame({"next_frontier":"C","reporting_digest":"r"})
  self.assertFalse(p.material_change(a,b))
  self.assertFalse(p.material_change(b,a))
 def test_first_legacy_frame_no_previous(self):
  a=self.frame({"next_frontier":"C"})
  c=p.close_cycle(None,a)
  self.assertEqual(c["continuity_status"],"CONTINUE_ELIGIBLE")
  self.assertEqual(c["authority_effect"],"NONE")
 def test_first_typed_frame_no_previous(self):
  a=self.frame({"consumer_ack_digest":"A"})
  self.assertEqual(p.close_cycle(None,a)["material_change_signal"],"MATERIAL_CHANGE")
 def test_legacy_operational_change_preserved(self):
  a=self.frame({"next_frontier":"C1","reporting_digest":"r"})
  b=self.frame({"next_frontier":"C2","reporting_digest":"r2"})
  self.assertTrue(p.material_change(a,b))
 def test_legacy_decision_change_preserved(self):
  a=self.frame({"decision_action":{"action":"X"}})
  b=self.frame({"decision_action":{"action":"Y"}})
  self.assertTrue(p.material_change(a,b))
 def test_typed_reporting_change_stable(self):
  a=self.frame({"consumer_ack_digest":"A","reporting_digest":"r1"})
  b=self.frame({"consumer_ack_digest":"A","reporting_digest":"r2"})
  c=p.close_cycle(a,b)
  self.assertEqual(c["continuity_status"],"STABLE_REPLAY_CLOSED")
  self.assertTrue(c["reporting_only_change_ignored"])
 def test_each_typed_material_key_changes_eligibility(self):
  for key in p.MATERIAL_FRONTIER_KEYS:
   with self.subTest(key=key):
    self.assertTrue(p.material_change(self.frame({key:"a"}),self.frame({key:"b"})))
 def test_operational_generation_change_material(self):
  a=self.frame({"operational_generation_digest":"G1","reporting_digest":"r"})
  b=self.frame({"operational_generation_digest":"G2","reporting_digest":"r"})
  self.assertTrue(p.material_change(a,b))
 def test_exact_replay_stable_and_inputs_unchanged(self):
  a=self.frame({"consumer_ack_digest":"A"})
  original=copy.deepcopy(a)
  self.assertEqual(p.close_cycle(a,a)["continuity_status"],"STABLE_REPLAY_CLOSED")
  self.assertEqual(a,original)
 def test_legacy_to_typed_transition_material(self):
  a=self.frame({"next_frontier":"C"})
  b=self.frame({"consumer_ack_digest":"A"})
  self.assertTrue(p.material_change(a,b))
 def test_materializer_frame_retains_actual_contract(self):
  a=p.build_materializer_acceptance_frame("CAP",{"status":"PASS","materialization_performed":True,"execution_locality":"OWNER_LOCAL","privacy_classification":"PROJECT_PRIVATE","item_count":2,"total_bytes":10},["A","B"],"GEN")
  self.assertEqual(a["material_frontier"],{"consumer_ack_digest":"CAP","adjudication_digest":"PASS"})
  self.assertEqual(a["frontier"]["context_refs_materialized"],["A","B"])
  self.assertFalse(a["native_root_accepted"])
  self.assertEqual(a["authority_effect"],"NONE")

if __name__=='__main__':unittest.main()
