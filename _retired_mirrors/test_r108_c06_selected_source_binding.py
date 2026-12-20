"""C06 selected Root consumer integration over the existing source policy."""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
import sys
sys.path.insert(0, str(SRC))

from root_facing_consumer_adapter import ConsumerRefused, RootFacingConsumer
from root_custody_runtime import CustodyRefused, RootCustodyRuntime
import root_fabrica_reviewed_source_policy_r006 as policy


SOURCE_ID = "FABSOURCE_CENSUS_R001"
SOURCE_SHA = "8D74407F181D853CE93309CAA66214FB308F2E936C1BDE351B2606D22C44FBF2"


def source_effect() -> tuple[str, str]:
    content = json.dumps({
        "schema": policy.EFFECT_SCHEMA,
        "source_id": SOURCE_ID,
        "source_sha256": SOURCE_SHA,
        "domain": "ROOT_FABRICA_CENSUS",
        "work_id": "ROOT_WORK:C06_SOURCE_BINDING",
        "authority_effect": "NONE",
        "root_native_accepted": False,
        "pb_native_accepted": False,
    }, sort_keys=True, separators=(",", ":")) + "\n"
    return "root-cycle/fabrica/census/c06-source-binding.json", content


class C06SelectedSourceBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="root-r108-c06-")
        self.addCleanup(self.temp.cleanup)
        self.consumer = RootFacingConsumer(Path(self.temp.name) / "state")
        self.token = self.consumer.handle({"method": "initialize", "params": {}})["session_token"]
        self.relative_path, self.content = source_effect()

    def submit(self, **changes):
        params = {
            "session_token": self.token,
            "source_id": SOURCE_ID,
            "expected_source_sha256": SOURCE_SHA,
            "objective": "ROOT_NUCLEUS:C06 selected reviewed source binding",
            "relative_path": self.relative_path,
            "content": self.content,
        }
        params.update(changes)
        return self.consumer.handle({
            "method": "root_local_objective_submit", "params": params,
        })

    def test_reviewed_source_is_selected_and_registry_is_persisted(self):
        submitted = self.submit()
        self.assertEqual(submitted["status"], "PENDING")
        self.assertEqual(submitted["reviewed_source_id"], SOURCE_ID)
        self.assertEqual(submitted["reviewed_source_sha256"], SOURCE_SHA)
        self.assertEqual(submitted["reviewed_registry_sha256"], policy.POLICY_SHA256)
        with closing(sqlite3.connect(self.consumer.runtime.db)) as db:
            row = db.execute(
                "SELECT intent_json FROM work WHERE task_id=?",
                (submitted["task_id"],),
            ).fetchone()
        self.assertIsNotNone(row)
        plan = json.loads(row[0])
        self.assertEqual(len(plan["source_refs"]), 2)
        self.assertEqual(plan["source_refs"][0]["source_id"], SOURCE_ID)
        self.assertEqual(plan["source_refs"][1]["source_id"], policy.SOURCE_REF_ID)
        self.assertEqual(plan["source_refs"][1]["sha256"], policy.POLICY_SHA256)

    def test_selected_effect_and_cold_readback_keep_source_binding(self):
        submitted = self.submit()
        effect = self.consumer.handle({
            "method": "root_local_select_execute",
            "params": {"session_token": self.token},
        })
        self.assertEqual(effect["status"], "OWNER_LOCAL_VERIFIED")
        self.assertFalse(effect["native_acceptance"])
        self.assertEqual(effect["authority_effect"], "NONE")
        cold = RootFacingConsumer(Path(self.temp.name) / "state")
        cold_token = cold.handle({"method": "initialize", "params": {}})["session_token"]
        readback = cold.handle({
            "method": "root_local_readback",
            "params": {"session_token": cold_token, "task_id": submitted["task_id"]},
        })
        self.assertEqual(readback["status"], "COLD_OWNER_LOCAL_VERIFIED")
        self.assertFalse(readback["learning_native_acceptance"])

    def test_unreviewed_or_changed_source_is_refused_before_persistence(self):
        with self.assertRaisesRegex(ConsumerRefused, "FABRICA_SOURCE_NOT_OWNER_REVIEWED"):
            self.submit(source_id="FABSOURCE_UNKNOWN")
        with self.assertRaisesRegex(ConsumerRefused, "FABRICA_SOURCE_EXPECTED_SHA_NOT_APPROVED"):
            self.submit(expected_source_sha256="0" * 64)
        with self.assertRaisesRegex(ConsumerRefused, "OBJECTIVE_FIELDS_INVALID"):
            self.submit(source_path="C:/arbitrary.txt")
        with closing(sqlite3.connect(self.consumer.runtime.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM work").fetchone()[0], 0)

    def test_registry_pin_is_not_caller_supplied(self):
        with patch.object(policy, "POLICY_SHA256", "0" * 64):
            with self.assertRaisesRegex(ConsumerRefused, "FABRICA_REVIEW_POLICY_SHA_CHANGED"):
                self.submit()
        with closing(sqlite3.connect(self.consumer.runtime.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM work").fetchone()[0], 0)

    @unittest.skipUnless(os.name == "nt", "R111 pre-fence handle contract is Windows-specific")
    def test_handle_refusal_precedes_effecting_fence_and_retry_recovers(self):
        source = Path(self.temp.name) / "r111-reviewed-source.json"
        registry = Path(self.temp.name) / "r111-reviewed-registry.json"
        source.write_bytes(b'{"source":"R111_TEST_ONLY"}\n')
        registry.write_bytes(b'{"registry":"R111_TEST_ONLY"}\n')
        runtime = RootCustodyRuntime(Path(self.temp.name) / "custody-state")
        workspace = Path(self.temp.name) / "workspace"
        workspace.mkdir()
        task = runtime.submit_objective(
            objective="ROOT_NUCLEUS:R111 pre-fence custody test",
            source_path=source,
            source_id="R111_REVIEWED_SOURCE",
            expected_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest().upper(),
            additional_source_pins=((
                registry,
                "R111_REVIEWED_REGISTRY",
                hashlib.sha256(registry.read_bytes()).hexdigest().upper(),
            ),),
            relative_path="root-cycle/r111-prefence/effect.json",
            content='{"authority_effect":"NONE","R111":"TEST_ONLY"}\n',
            mission_id="ROOT_MISSION:PRIMARY",
        )
        claim = runtime.claim_next(
            worker_label="ROOT_R111_PREFENCE_WORKER",
            session_label="ROOT_R111_PREFENCE_SESSION",
            mission_id="ROOT_MISSION:PRIMARY",
        )
        with patch("root_custody_runtime.hold_reviewed_sources",
                   side_effect=CustodyRefused("R103_SOURCE_HELD_OPEN_REFUSED_WINERROR_32")):
            with self.assertRaisesRegex(CustodyRefused, "R103_SOURCE_HELD_OPEN_REFUSED"):
                runtime.execute_claim(claim, Path(self.temp.name) / "workspace")
        with closing(sqlite3.connect(runtime.db)) as db:
            self.assertEqual(db.execute(
                "SELECT status FROM root_owner_claims WHERE claim_id=?", (claim["claim_id"],)
            ).fetchone()[0], "RESERVED")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)
        completed = runtime.execute_claim(claim, workspace)
        self.assertEqual(completed["status"], "OWNER_LOCAL_CLAIM_EFFECT_COMPLETE")
        self.assertEqual(runtime.cold_read(task["task_id"], workspace)["status"],
                         "COLD_OWNER_LOCAL_VERIFIED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
