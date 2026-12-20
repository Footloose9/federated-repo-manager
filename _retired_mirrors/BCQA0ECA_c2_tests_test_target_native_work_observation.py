from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from target_native_work_observation import NativeObservationError, bind_brain_status


def native_status() -> dict:
    return {
        "status": "PASS",
        "authority_effect": "NONE",
        "control_plane_effect": "READ_ONLY",
        "observed_at_utc": "2026-11-05T19:25:48.733801Z",
        "brain_store_hash_match": True,
        "brain_awareness": {
            "runtime_epoch_id": "PB_RUNTIME_EPOCH:BLUEPRINT_GENESIS:024",
            "canonical_main_ref": "main@e7fdfc3f89b94a340553f0ea3df4ef97d45aa0a6",
            "source_refs": {"work_field_ref": "PB_STRATIFIED_WORK_FIELD:1f1df66ee165f5aec6c023c1e8115dc9884e26e3cb6e9ec5c8f33f61f2481c92"},
        },
        "work_landscape": {
            "status": "PASS",
            "read_only": True,
            "summary": {
                "work_presence_state": "WORK_EXISTS",
                "nonterminal_task_count": 4,
                "open_frontier_count": 2,
                "ready_task_candidate_count": 3,
            },
        },
        "ready_work": {
            "status": "PASS",
            "catalog_id": "PB_PORTFOLIO_READY_WORK_CATALOG:520d2b542e8b0d73cf9e826097d72fab9ed2e3f8e3abceca1076c75685d77145",
            "catalog_observed_main_ref": "main@e7fdfc3f89b94a340553f0ea3df4ef97d45aa0a6",
            "current_main_ref": "main@e7fdfc3f89b94a340553f0ea3df4ef97d45aa0a6",
            "runtime_main_ref": "main@e7fdfc3f89b94a340553f0ea3df4ef97d45aa0a6",
            "currentness_match": True,
            "ready_count": 0,
            "items": [],
        },
        "hive": {"status": "PASS", "active_intents": []},
        "observed_execution_sessions": {"active_count": 0},
    }


class NativeObservationTests(unittest.TestCase):
    def test_current_nonempty_status_binds_as_aggregate_only(self):
        case = bind_brain_status(native_status())
        self.assertEqual(case["classification"], "TOOL_READ_ONLY_OBSERVATION_UNATTESTED")
        self.assertEqual(case["nonterminal_task_count"], 4)
        self.assertEqual(case["decision_or_authority_count"], 3)
        self.assertIsNone(case["selected_native_task_id"])

    def test_forged_authority_refused(self):
        forged = native_status()
        forged["authority_effect"] = "NATIVE_GRANTED"
        with self.assertRaisesRegex(NativeObservationError, "NATIVE_AUTHORITY_ASSERTED"):
            bind_brain_status(forged)

    def test_stale_main_refused(self):
        stale = native_status()
        stale["ready_work"]["runtime_main_ref"] = "main@STALE"
        with self.assertRaisesRegex(NativeObservationError, "NATIVE_MAIN_BINDING_MISMATCH"):
            bind_brain_status(stale)

    def test_dispatchable_ready_item_refused(self):
        dispatchable = native_status()
        dispatchable["ready_work"]["ready_count"] = 1
        dispatchable["ready_work"]["items"] = [{"task_id": "FORGED_OR_UNQUALIFIED"}]
        with self.assertRaisesRegex(NativeObservationError, "NATIVE_READY_WORK_NOT_EMPTY_OR_CURRENT"):
            bind_brain_status(dispatchable)

    def test_cold_replay_is_deterministic(self):
        payload = json.dumps(native_status())
        code = (
            "import json,sys;sys.path.insert(0,sys.argv[1]);"
            "from target_native_work_observation import bind_brain_status;"
            "print(json.dumps(bind_brain_status(json.loads(sys.stdin.read())),sort_keys=True))"
        )
        run = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "src")],
                             input=payload, text=True, capture_output=True, check=True,
                             timeout=12)
        first = bind_brain_status(native_status())
        replay = json.loads(run.stdout)
        self.assertEqual(replay["observation_digest"], first["observation_digest"])
        self.assertIsNone(replay["selected_native_task_id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
