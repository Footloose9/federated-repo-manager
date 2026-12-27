import unittest
from Core.control_plane.root_cause_effect_projection import project_root_cause_effect
class T(unittest.TestCase):
 def test_proven_root_and_effect_fanout(self):
  o=project_root_cause_effect(symptom={"object_id":"blocked"},causal_edges=[{"cause":"missing-preflight","effect":"blocked","confidence":"PROVEN","evidence_refs":["E1"]},{"cause":"lifecycle-gap","effect":"missing-preflight","confidence":"PROVEN","evidence_refs":["E2"]}],dependency_edges=[{"upstream":"blocked","downstream":"runtime-stale"},{"upstream":"runtime-stale","downstream":"portal-gap"}],remediations=[{"remediation_id":"stage-preflight","targets":["missing-preflight"],"unlocks":["blocked"],"verification_refs":["V1"]}])
  self.assertEqual(o["root_causes"],["lifecycle-gap"]); self.assertEqual(o["affected_objects"],["portal-gap","runtime-stale"]); self.assertFalse(o["authority_granted"])
 def test_hypothesis_never_becomes_proven_root(self):
  o=project_root_cause_effect(symptom={"object_id":"s"},causal_edges=[{"cause":"h","effect":"s","confidence":"STRONGLY_SUPPORTED_HYPOTHESIS"}])
  self.assertEqual(o["root_causes"],[]); self.assertEqual(o["strong_hypotheses"],["h"])
 def test_correlation_is_separate(self):
  o=project_root_cause_effect(symptom={"object_id":"s"},causal_edges=[{"cause":"c","effect":"s","confidence":"CORRELATION"}])
  self.assertEqual(o["correlations"],["c"]); self.assertEqual(o["root_causes"],[])
 def test_proven_cycle_fails_closed(self):
  o=project_root_cause_effect(symptom={"object_id":"a"},causal_edges=[{"cause":"a","effect":"b","confidence":"PROVEN"},{"cause":"b","effect":"a","confidence":"PROVEN"}])
  self.assertEqual(o["status"],"FAIL_CLOSED"); self.assertEqual(o["reason"],"PROVEN_CAUSAL_CYCLE")
 def test_unknown_confidence_fails(self):
  o=project_root_cause_effect(symptom={"object_id":"s"},causal_edges=[{"cause":"x","effect":"s","confidence":"MAYBE"}])
  self.assertEqual(o["reason"],"CAUSAL_CONFIDENCE_INVALID")
if __name__=="__main__":unittest.main()
