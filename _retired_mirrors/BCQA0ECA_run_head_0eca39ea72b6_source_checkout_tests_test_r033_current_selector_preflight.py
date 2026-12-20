import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.r033_current_selector_preflight import evaluate_selector


def good_observation():
    return {
        "task_name": "OriginalRootBrainMCP-AtLogon",
        "task_state": "Running",
        "run_level": "Limited",
        "profile_sha256": "A" * 64,
        "profile_entrypoint": "C:/release/server/root_mcp_stdio.py",
        "child_entrypoint": "C:/release/server/root_mcp_stdio.py",
        "candidate_entrypoint_path": "C:/release/server/root_mcp_stdio.py",
        "manifest_sha256": "B" * 64,
        "entrypoint_sha256": "E" * 64,
        "manifest_entrypoint_sha256": "E" * 64,
        "manifest_profile_sha256": "A" * 64,
        "manifest_acl_sha256": "F" * 64,
        "manifest_rollback_profile_sha256": "A" * 64,
        "profile_sddl_sha256": "F" * 64,
        "task_action_sha256": "1" * 64,
        "task_definition_sha256": "2" * 64,
        "startup_wrapper_sha256": "3" * 64,
        "admission_record_present": True,
        "admission_record_binding": True,
        "admission_task_action_sha256": "1" * 64,
        "admission_task_definition_sha256": "2" * 64,
        "admission_startup_wrapper_sha256": "3" * 64,
        "expected_tools": 35,
        "expected_fingerprint": "C" * 64,
        "host_accepted": False,
        "installed_selected": False,
        "native_authority_accepted": False,
        "legacy_preimage_sha256": "A" * 64,
    }


class CurrentSelectorPreflightTests(unittest.TestCase):
    def test_candidate_manifest_is_not_native_selection(self):
        result = evaluate_selector(good_observation())
        self.assertEqual(result["status"], "PASS_READ_ONLY_PRELIGHT")
        self.assertEqual(result["authority_effect"], "NONE")
        self.assertFalse(result["root_native_accepted"])
        self.assertFalse(result["writes_performed"])

    def test_legacy_preimage_drift_holds(self):
        observation = good_observation()
        observation.pop("admission_record_present")
        observation["profile_sha256"] = "D" * 64
        result = evaluate_selector(observation)
        self.assertEqual(result["status"], "HOLD_SOURCE_CLOSED_RELEASE_RECONCILIATION")
        self.assertIn("LEGACY_R033_PREIMAGE_NOT_CURRENT", result["reasons"])

    def test_profile_and_child_binding_mismatch_holds(self):
        observation = good_observation()
        observation["child_entrypoint"] = "C:/other/server/root_mcp_stdio.py"
        result = evaluate_selector(observation)
        self.assertIn("PROFILE_CHILD_BINDING_MISMATCH", result["reasons"])

    def test_candidate_manifest_cannot_mask_incumbent_process(self):
        observation = good_observation()
        observation["candidate_entrypoint_path"] = "C:/candidate/server/root_mcp_stdio.py"
        result = evaluate_selector(observation)
        self.assertEqual(result["status"], "HOLD_SOURCE_CLOSED_RELEASE_RECONCILIATION")
        self.assertIn("CANDIDATE_PROCESS_BINDING_MISMATCH", result["reasons"])

    def test_unpinned_release_custody_holds(self):
        observation = good_observation()
        observation["manifest_entrypoint_sha256"] = None
        observation["manifest_profile_sha256"] = None
        observation["manifest_acl_sha256"] = None
        observation["manifest_rollback_profile_sha256"] = None
        result = evaluate_selector(observation)
        self.assertIn("RELEASE_ENTRYPOINT_PIN_MISSING_OR_MISMATCH", result["reasons"])
        self.assertIn("SELECTOR_ACL_PIN_MISSING", result["reasons"])
        self.assertIn("ROLLBACK_PREIMAGE_PIN_MISSING_OR_MISMATCH", result["reasons"])

    def test_admission_record_binding_mismatch_holds(self):
        observation = good_observation()
        observation["admission_record_binding"] = False
        result = evaluate_selector(observation)
        self.assertIn("ADMISSION_RECORD_BINDING_MISMATCH", result["reasons"])

    def test_candidate_claiming_installation_or_authority_holds(self):
        observation = good_observation()
        observation["installed_selected"] = True
        result = evaluate_selector(observation)
        self.assertIn("CANDIDATE_AUTHORITY_OR_SELECTION_CLAIM_UNSAFE", result["reasons"])

    def test_non_limited_task_holds(self):
        observation = good_observation()
        observation["run_level"] = "Highest"
        result = evaluate_selector(observation)
        self.assertIn("TASK_PRINCIPAL_NOT_LIMITED", result["reasons"])


if __name__ == "__main__":
    unittest.main()
