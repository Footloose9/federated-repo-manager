import unittest
from Core.control_plane.durable_learning_continuity import evaluate

class DurableLearningContinuityTests(unittest.TestCase):
    def test_material_learning_without_artifact_fails_closed(self):
        out=evaluate(material_learning=True, artifacts=[])
        self.assertEqual(out["status"], "FAIL_CLOSED")

    def test_provenance_and_epistemic_status_are_required(self):
        out=evaluate(material_learning=True, artifacts=[{"kind":"ARCHITECTURAL_DECISION","durable_ref":"docs/x"}])
        self.assertEqual(out["reason"], "DURABLE_REF_AND_PROVENANCE_REQUIRED")
        out=evaluate(material_learning=True, artifacts=[{"kind":"INFERRED_LESSON","durable_ref":"docs/x","provenance_refs":["E:1"]}])
        self.assertEqual(out["reason"], "EPISTEMIC_STATUS_REQUIRED")

    def test_typed_provenanced_materialization_passes_without_authority(self):
        row={"kind":"INVARIANT","durable_ref":"docs/security/PB_MCP_CUTOVER_SECURITY_CONTINUITY_R024.md",
             "provenance_refs":["commit:f668a2ac938029eb265934ba01ab476909180ccb"]}
        out=evaluate(material_learning=True, artifacts=[row])
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["authority_effect"], "NONE")

if __name__=="__main__": unittest.main()
