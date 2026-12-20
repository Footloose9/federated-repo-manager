from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import base64
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from greenfield_root import DisposableStore, GreenfieldRoot, TargetError, TestIssuer, canonical, connection, digest


SOURCE = {"source_id": "R037_TARGET_TEST_CONTRACT", "sha256": "a" * 64}
EDGES = [{"from": "OWNER_INTENT", "to": "TARGET_WORK", "relation": "CAUSES"}]


class GreenfieldTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="target-greenfield-")
        self.db = Path(self.temp.name) / "TARGET_DISPOSABLE_TEST.sqlite"
        self.issuer = TestIssuer()
        self.store = DisposableStore(self.db)
        self.root = GreenfieldRoot(self.store, issuer=self.issuer)

    def tearDown(self):
        self.temp.cleanup()

    def task(self, intent="bounded local analysis"):
        return self.root.propose(domain="TEST_DOMAIN_A", intent=intent, source_refs=[SOURCE], cause_edges=EDGES,
                                 unsafe_fixture=True)["task_id"]

    def test_vertical_slice_and_cold_recovery(self):
        task_id = self.task()
        self.root.authorize_simulated(task_id)
        result = self.root.execute_simulated(task_id)
        self.assertEqual(result["status"], "SIMULATED_COMPLETE")
        fresh = GreenfieldRoot(DisposableStore(self.db), issuer=self.issuer)
        self.assertEqual(fresh.retrieve(task_id, "TEST_DOMAIN_A")["ack_digest"], result["ack_digest"])
        self.assertEqual(fresh.next_work()["next_work"], [])
        self.assertFalse(fresh.hud_projection()["snapshot"]["root_native_accepted"])

    def test_signature_scope_expiry_and_replay_refuse(self):
        task_id = self.task()
        self.root.authorize_simulated(task_id)
        with self.assertRaisesRegex(TargetError, "AUTHORIZATION_EXPIRED"):
            expired = GreenfieldRoot(self.store, issuer=self.issuer, now_utc="2026-11-05T15:02:00Z")
            expired.execute_simulated(task_id)
        with connection(self.db) as con:
            payload = con.execute("SELECT payload_json FROM authorizations WHERE task_id=?", (task_id,)).fetchone()[0]
            forged = base64.b64encode(Ed25519PrivateKey.generate().sign(payload.encode())).decode()
            con.execute("UPDATE authorizations SET signature_b64=? WHERE task_id=?", (forged, task_id))
        with self.assertRaisesRegex(TargetError, "SIGNATURE_INVALID"):
            self.root.execute_simulated(task_id)
        task_id = self.task("replay after forged signature")
        self.root.authorize_simulated(task_id)
        result = self.root.execute_simulated(task_id)
        self.assertEqual(result["status"], "SIMULATED_COMPLETE")
        with self.assertRaisesRegex(TargetError, "TASK_NOT_PENDING"):
            with self.root.store.path.open("rb"):
                pass
            # The completed task is intentionally not re-authorized.
            self.root.authorize_simulated(task_id)

    def test_scope_and_protected_effect_refuse_without_writes(self):
        before = self.store.verify_chain()["events"]
        with self.assertRaisesRegex(TargetError, "EFFECT_OR_DOMAIN_NOT_QUALIFIED"):
            self.root.propose(domain="PROJECT_BRAIN", intent="protected", source_refs=[SOURCE], cause_edges=[], effect="PROTECTED_STORE_WRITE")
        self.assertEqual(self.store.verify_chain()["events"], before)
        task_id = self.task("private")
        self.root.authorize_simulated(task_id)
        self.root.execute_simulated(task_id)
        with self.assertRaisesRegex(TargetError, "DOMAIN_OR_PRIVACY_SCOPE_DENIED"):
            self.root.retrieve(task_id, "TEST_DOMAIN_B")

    def test_interruption_rolls_back_and_cold_retry_succeeds(self):
        task_id = self.task("interrupted")
        self.root.authorize_simulated(task_id)
        with self.assertRaisesRegex(TargetError, "INTERRUPTED_BEFORE_COMMIT"):
            self.root.execute_simulated(task_id, interrupt_before_commit=True)
        fresh = GreenfieldRoot(DisposableStore(self.db), issuer=self.issuer)
        self.assertEqual(fresh.next_work()["next_work"][0]["task_id"], task_id)
        self.assertEqual(fresh.execute_simulated(task_id)["status"], "SIMULATED_COMPLETE")

    def test_replay_duplicate_intent_and_tamper_refuse(self):
        first = self.task("same")
        second = self.root.propose(domain="TEST_DOMAIN_A", intent="same", source_refs=[SOURCE], cause_edges=EDGES,
                                   unsafe_fixture=True)
        self.assertEqual(first, second["task_id"])
        self.assertTrue(second["idempotent"])
        self.root.authorize_simulated(first)
        self.root.execute_simulated(first)
        with self.store.path.open("r+b") as f:
            data = bytearray(f.read())
            index = data.find(b"TARGET_LEARNING_ACK_COMMITTED")
            self.assertGreater(index, 0)
            data[index] = ord("X")
            f.seek(0); f.write(data); f.truncate()
        with self.assertRaisesRegex(TargetError, "EVENT_CHAIN_TAMPERED"):
            GreenfieldRoot(DisposableStore(self.db), issuer=self.issuer).retrieve(first, "TEST_DOMAIN_A")

    def test_nonce_reuse_across_decision_ids_is_refused(self):
        first = self.task("nonce one")
        second = self.task("nonce two")
        self.root.authorize_simulated(first, nonce="GLOBAL-NONCE-001")
        with self.assertRaisesRegex(TargetError, "NONCE_REPLAY_OR_DECISION_COLLISION"):
            self.root.authorize_simulated(second, nonce="GLOBAL-NONCE-001")

    def test_signed_revocation_anchor_revocation_and_nonce_reuse(self):
        task_id = self.task("revocation")
        self.root.authorize_simulated(task_id)
        self.root.revoke(task_id, nonce="REVOCATION-NONCE-001")
        with self.assertRaisesRegex(TargetError, "AUTHORIZATION_MISSING_OR_REVOKED"):
            self.root.execute_simulated(task_id)
        with self.assertRaisesRegex(TargetError, "REVOCATION_NONCE_REPLAY"):
            self.root.revoke(task_id, nonce="REVOCATION-NONCE-001")

        task2 = self.task("anchor revocation")
        self.root.authorize_simulated(task2)
        self.store.revoke_test_anchor(self.issuer.issuer_id)
        with self.assertRaisesRegex(TargetError, "ISSUER_ANCHOR_REVOKED_OR_MISSING"):
            self.root.execute_simulated(task2)

    def test_tenant_binding_and_duplicate_capability_refuse(self):
        task_id = self.task("tenant binding")
        self.root.authorize_simulated(task_id)
        with connection(self.db) as con:
            row = con.execute("SELECT payload_json FROM authorizations WHERE task_id=?", (task_id,)).fetchone()
            payload = json.loads(row[0])
            payload["domain"] = "TEST_DOMAIN_B"
            con.execute("UPDATE authorizations SET payload_json=?,signature_b64=? WHERE task_id=?", (canonical(payload), self.issuer.sign(payload), task_id))
        with self.assertRaisesRegex(TargetError, "AUTHORIZATION_TENANT_BINDING_MISMATCH"):
            self.root.execute_simulated(task_id)

        task2 = self.task("duplicate capabilities")
        self.root.authorize_simulated(task2)
        with connection(self.db) as con:
            row = con.execute("SELECT payload_json FROM authorizations WHERE task_id=?", (task2,)).fetchone()
            payload = json.loads(row[0])
            payload["capabilities"] = ["SIMULATED_EXECUTE", "SIMULATED_EXECUTE"]
            con.execute("UPDATE authorizations SET payload_json=?,signature_b64=? WHERE task_id=?", (canonical(payload), self.issuer.sign(payload), task2))
        with self.assertRaisesRegex(TargetError, "CAPABILITY_SET_INVALID"):
            self.root.execute_simulated(task2)

    def test_unsigned_revocation_refuses(self):
        task_id = self.task("unsigned revoke")
        self.root.authorize_simulated(task_id)
        with connection(self.db) as con:
            decision_id = con.execute("SELECT decision_id FROM authorizations WHERE task_id=?", (task_id,)).fetchone()[0]
        anchor = self.store.get_anchor(self.issuer.issuer_id)
        envelope = {
            "schema": "TARGET_TEST_SIGNED_REVOCATION_V1", "decision_id": decision_id, "task_id": task_id,
            "issuer_id": self.issuer.issuer_id, "anchor_id": anchor["anchor_id"], "anchor_digest": anchor["anchor_digest"],
            "nonce": "UNSIGNED-REVOCATION", "issued_at_utc": "2026-11-05T15:00:00Z",
            "expires_at_utc": "2026-11-05T16:00:00Z", "generation": self.root.generation, "reason": "test",
        }
        with self.assertRaisesRegex(TargetError, "SIGNATURE_INVALID"):
            self.root.revoke_with_envelope(task_id, envelope, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
