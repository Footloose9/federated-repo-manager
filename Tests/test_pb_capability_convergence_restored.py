import unittest
from Core.control_plane.capability_convergence import dependency_graph_health, project_capability_convergence

class CapabilityConvergenceTests(unittest.TestCase):
    def obs(self, generation="GEN:1"):
        return {"status":"CURRENT","generation_ref":generation,"authoritative_basis":True,"evidence_refs":["E:1"]}

    def test_capability_specific_convergence(self):
        out=project_capability_convergence(operation_class="ISOLATED_SOURCE_WORK",generation_ref="GEN:1",requirements=["source","collision"],observations={"source":self.obs(),"collision":self.obs()})
        self.assertEqual(out["status"],"CONVERGED")
        self.assertFalse(out["authority_granted"])

    def test_unrelated_stale_projection_does_not_block(self):
        out=project_capability_convergence(operation_class="ISOLATED_SOURCE_WORK",generation_ref="GEN:1",requirements=["source"],observations={"source":self.obs(),"watcher":self.obs("GEN:0")})
        self.assertEqual(out["status"],"CONVERGED")
    def test_required_stale_projection_blocks(self):
        out=project_capability_convergence(operation_class="RUNTIME_SUCCESSOR",generation_ref="GEN:1",requirements=["source","watcher"],observations={"source":self.obs(),"watcher":self.obs("GEN:0")})
        self.assertEqual(out["status"],"BLOCKED")
        self.assertEqual(out["blockers"],["watcher"])

    def test_dependency_dag(self):
        out=dependency_graph_health({"projection":["brain_state"],"certificate":["projection"]})
        self.assertEqual(out["status"],"PASS")

    def test_dependency_cycle_fails_closed(self):
        out=dependency_graph_health({"a":["b"],"b":["a"]})
        self.assertEqual(out["status"],"FAIL_CLOSED")

if __name__=="__main__":
    unittest.main()
