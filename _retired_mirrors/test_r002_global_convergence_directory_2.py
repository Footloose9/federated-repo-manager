from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from root_fabrica_source_baton_r006 import FabricaComposedRootFacingConsumer
from root_facing_consumer_adapter import ConsumerRefused


class R002GlobalConvergenceDirectoryTests(unittest.TestCase):
    def _consumer(self):
        raw = tempfile.TemporaryDirectory(prefix="root-global-directory-")
        self.addCleanup(raw.cleanup)
        state = Path(raw.name)
        consumer = FabricaComposedRootFacingConsumer(state)
        token = consumer.handle({"method": "initialize", "params": {}})["session_token"]
        return consumer, state, token

    def test_root_directory_joins_existing_projections_without_pb(self):
        consumer, state, token = self._consumer()
        response = consumer.handle({
            "method": "root_local_global_directory_read",
            "params": {"session_token": token},
        })
        directory = response["directory"]
        self.assertEqual(response["status"], "OWNER_LOCAL_GLOBAL_DIRECTORY_READ")
        self.assertEqual(directory["schema"], "BG_ROOT_GLOBAL_CONVERGENCE_DIRECTORY_R001_V1")
        self.assertEqual(directory["consumer"], "ROOT_OWNER_LOCAL_GLOBAL_DIRECTORY_R001")
        self.assertEqual(directory["pb_state"], "CONSTITUENT_OBSERVATION_UNAVAILABLE")
        self.assertFalse(directory["dispatchable"])
        self.assertFalse(directory["native_acceptance"])
        self.assertEqual(directory["authority_effect"], "NONE")
        self.assertIn("ROOT_LOCAL_RUNTIME", {row["work_id"] for row in directory["work_items"]})
        capabilities = {
            row["capability_id"]
            for row in directory["execution_capabilities"]["capabilities"]
        }
        self.assertIn("CODEX_CLI_LOCAL_EXECUTION_SURFACE", capabilities)
        self.assertIn("BRAIN_CODE_R012_LOCAL_EXECUTION_SURFACE", capabilities)
        self.assertTrue(directory["execution_capabilities"]["selection_policy"]["observation_is_not_dispatch"])
        self.assertTrue(any(edge["relationship"] == "PREREQUISITE" for edge in directory["dependency_edges"]))
        self.assertTrue(any(gap["code"] == "NATIVE_LIBRARIAN_ACK_NOT_ESTABLISHED" for gap in directory["trace_gap"]))
        digest = directory["directory_digest"]

        second = consumer.handle({
            "method": "root_local_global_directory_read",
            "params": {"session_token": token},
        })["directory"]
        self.assertEqual(second["directory_digest"], digest)
        self.assertEqual(second["directory_id"], directory["directory_id"])

    def test_stale_worker_population_is_visible_but_not_live_or_dispatchable(self):
        consumer, state, token = self._consumer()
        worker = {
            "status": "PASS",
            "authority_effect": "NONE",
            "root_native_accepted": False,
            "result": {
                "source": "LOCAL_SIDECAR_SQLITE",
                "registered_count": 302,
                "live_count": 0,
                "expired_count": 302,
                "active_count": 302,
                "recovery_candidate_count": 0,
                "stale_count": 302,
                "active_count_semantics": "LEGACY_EXPIRED_COMPATIBILITY_ONLY",
                "stale_count_semantics": "LEGACY_EXPIRED_COMPATIBILITY_ONLY",
                "worker_records_omitted": True,
            },
        }
        directory = consumer.handle({
            "method": "root_local_global_directory_read",
            "params": {"session_token": token, "worker_observation": worker},
        })["directory"]
        population = directory["worker_projection"]
        self.assertEqual(population["live_count"], 0)
        self.assertEqual(population["expired_count"], 302)
        self.assertEqual(population["stale_count"], 302)
        self.assertTrue(population["retirement_actions_performed"] == 0)
        self.assertTrue(population["stale_records_do_not_equal_live_workers"])
        finding = next(g for g in directory["trace_gap"] if g["code"] == "STALE_WORKER_COMPATIBILITY_RECORDS_VISIBLE")
        self.assertEqual(finding["status"], "REVIEW_ONLY")
        self.assertFalse(directory["dispatchable"])

    def test_forged_authority_observation_is_refused(self):
        consumer, state, token = self._consumer()
        forged = {"status": "PASS", "authority_effect": "ROOT_GRANT", "root_native_accepted": True}
        with self.assertRaisesRegex(ConsumerRefused, "DIRECTORY_ROOT_AUTHORITY_EFFECT"):
            consumer.handle({
                "method": "root_local_global_directory_read",
                "params": {"session_token": token, "root_observation": forged},
            })

    def test_cold_process_rebuilds_same_directory_digest_without_provider(self):
        consumer, state, token = self._consumer()
        first = consumer.handle({
            "method": "root_local_global_directory_read",
            "params": {"session_token": token},
        })["directory"]
        script = (
            "import json,sys; sys.path.insert(0,sys.argv[1]); "
            "from pathlib import Path; from root_custody_runtime import RootCustodyRuntime; "
            "from root_global_convergence_directory_r001 import build_global_directory; "
            "p=Path(sys.argv[2]); RootCustodyRuntime(p); "
            "print(json.dumps(build_global_directory(state_dir=p),sort_keys=True))"
        )
        env = dict(os.environ)
        env.pop("OPENAI_API_KEY", None)
        env.pop("OPENAI_API_BASE", None)
        cold = subprocess.run(
            [sys.executable, "-I", "-B", "-c", script, str(SRC), str(state)],
            cwd=str(ROOT), capture_output=True, text=True, check=True, timeout=40, env=env,
        )
        second = json.loads(cold.stdout)
        self.assertEqual(second["directory_digest"], first["directory_digest"])
        self.assertEqual(second["pb_state"], "CONSTITUENT_OBSERVATION_UNAVAILABLE")
        self.assertFalse(second["dispatchable"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
