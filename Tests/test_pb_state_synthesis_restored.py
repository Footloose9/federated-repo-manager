import unittest
from Core.control_plane.state_synthesis import *
class Tests(unittest.TestCase):
 def test_dependency_propagation(self):
  a=affected_projections(DEFAULT_DEPENDENCIES,["portfolio"])
  self.assertLess(a.index("coherence"),a.index("work_materialization"))
  self.assertLess(a.index("work_materialization"),a.index("ready_work")); self.assertIn("portal",a)
 def test_cycle_fails_closed(self):
  with self.assertRaises(StateSynthesisError): dependency_order({"a":["b"],"b":["a"]})
 def test_mixed_generation_cannot_be_healthy(self):
  p={n:{"generation":9} for n in ["ready_work","scheduler","hive","foreman","portal"]}; p["hive"]["generation"]=8
  h=convergence_health(canonical_generation=9,projections=p,required=list(p))
  self.assertEqual("DEGRADED",h["overall_state"]); self.assertEqual("STALE",h["projection_states"]["hive"])
 def test_duplicate_dependency_is_not_cycle(self):
  self.assertEqual(['parent','child'],dependency_order({'child':['parent','parent'],'parent':[]}))
 def test_failed_or_stale_matching_generation_is_not_healthy(self):
  h=convergence_health(canonical_generation=1,projections={'x':{'generation':1,'status':'FAIL_CLOSED','currentness':'STALE'}},required=['x'])
  self.assertEqual('FAIL_CLOSED',h['overall_state'])
 def test_rebuild_reports_converging(self):
  p={"ready_work":{"generation":4},"hive":{"generation":3,"rebuilding":True}}
  h=convergence_health(canonical_generation=4,projections=p,required=["ready_work","hive"]); self.assertEqual("CONVERGING",h["overall_state"])
 def test_missing_required_projection_fails_closed(self):
  h=convergence_health(canonical_generation=4,projections={},required=["ready_work"]); self.assertEqual("FAIL_CLOSED",h["overall_state"])
if __name__=="__main__": unittest.main()
