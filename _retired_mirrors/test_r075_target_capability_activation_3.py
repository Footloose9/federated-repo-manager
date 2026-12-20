"""R075 source-bound activation of existing Fabrica consumers."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
ROOT = SRC.parents[0]
sys.path.insert(0, str(SRC))

from greenfield_root import DisposableStore, TargetError
from target_capability_activation import (
    CapabilityActivationError,
    activate_capability,
    discover_capabilities,
)


class TargetCapabilityActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="root-r075-capability-")
        self.state = Path(self.temp.name) / "TARGET_DISPOSABLE_CAPABILITY.sqlite"
        self.store = DisposableStore(self.state)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_discovery_preserves_shadow_librarian_and_no_native_authority(self) -> None:
        catalog = discover_capabilities(ROOT)
        ids = {row["capability_id"] for row in catalog["capabilities"]}
        self.assertEqual(
            ids,
            {"FABRICA_R006_CONSUMER", "FABRICA_R008_GRAPH_PROJECTION", "M060_LIBRARIAN_SHADOW_CANDIDATE"},
        )
        shadow = next(row for row in catalog["capabilities"] if row["capability_id"].startswith("M060"))
        self.assertEqual(shadow["status"], "SHADOW_ONLY_NOT_SELECTED")
        self.assertFalse(catalog["root_native_accepted"])

    def test_existing_consumers_activate_idempotently_and_read_back(self) -> None:
        first = activate_capability(self.store, ROOT)
        second = activate_capability(self.store, ROOT)
        self.assertEqual(first["status"], "OWNER_LOCAL_CAPABILITY_ACTIVATED")
        self.assertEqual(first["retrieval"]["status"], "COLD_CAPABILITY_ACTIVATION_VERIFIED")
        self.assertEqual(first["retrieval"]["result"]["r006"]["status"], "PASS_OWNER_LOCAL_CONSUMER_INGRESS_AND_IMAGE_CUSTODY")
        self.assertEqual(first["retrieval"]["result"]["r008"]["schema"], "BG_ROOT_FABRICA_READ_ONLY_MULTIVIEW_GRAPH_R008")
        self.assertTrue(second["activation"]["idempotent"])
        self.assertEqual(self.store.capability_activation_projection()["count"], 1)
        self.assertFalse(first["native_acceptance"])

    def test_shadow_consumer_and_tampered_activation_refuse(self) -> None:
        with self.assertRaisesRegex(CapabilityActivationError, "CAPABILITY_NOT_SELECTED_FOR_ACTIVATION"):
            activate_capability(self.store, ROOT, "M060_LIBRARIAN_SHADOW_CANDIDATE")
        with self.assertRaisesRegex(TargetError, "CAPABILITY_ACTIVATION_RESULT_DIGEST_INVALID"):
            self.store.record_capability_activation({
                "activation_id": "TARGET_CAPABILITY_ACTIVATION:TAMPERED",
                "capability_id": "FABRICA_R006_CONSUMER",
                "source_sha256": "A" * 64,
                "result": {"tampered": True},
                "result_digest": "B" * 64,
                "classification": "OWNER_LOCAL_CONSUMED",
                "consumer_identity": "EXISTING_R006_ROADMAP_LEARNING_HUD_CONSUMER",
                "effect_scope": "READ_ONLY_SOURCE_BOUND_PROJECTION",
                "authority_effect": "NONE",
                "native_acceptance": False,
            })

    def test_fresh_process_retrieves_same_activation_without_pb(self) -> None:
        result = activate_capability(self.store, ROOT)
        activation_id = result["retrieval"]["activation_id"]
        code = (
            "import json,sys;"
            "from pathlib import Path;"
            "sys.path.insert(0,sys.argv[1]);"
            "from greenfield_root import DisposableStore;"
            "from target_capability_activation import retrieve_activation;"
            "print(json.dumps(retrieve_activation(DisposableStore(Path(sys.argv[2])),sys.argv[3]),sort_keys=True))"
        )
        env = {
            key: value for key, value in __import__("os").environ.items()
            if not key.upper().startswith(("OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_"))
            and not key.upper().endswith(("_API_KEY", "_PASSWORD", "_SECRET", "_TOKEN"))
        }
        run = subprocess.run(
            [sys.executable, "-B", "-c", code, str(SRC), str(self.state), activation_id],
            capture_output=True, text=True, check=True, timeout=30, env=env,
        )
        recovered = json.loads(run.stdout)
        self.assertEqual(recovered["status"], "COLD_CAPABILITY_ACTIVATION_VERIFIED")
        self.assertEqual(recovered["activation_id"], activation_id)
        self.assertFalse(recovered["native_acceptance"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
