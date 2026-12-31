import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from Core.coordination.current_source_state_bundle import build_current_source_state_bundle
from Core.coordination.frontier_authority import frontier_scoped_capability
from Core.coordination.sqlite_store import ProjectBrainStore


def write_claim(path, state):
    path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")


def schedule(state_version=1):
    return [{
        "status": "SCHEDULE_CANDIDATE",
        "frontier_item": {
            "object_id": "F1",
            "subject_id": "S",
            "domain_id": "CORE",
            "state_version": state_version,
            "required_capability": "IMPLEMENT",
            "capability_requirements": ["IMPLEMENT"],
            "completion_criteria": ["done"],
            "checkpoint_requirement": {"required": True},
        },
        "candidate": {
            "priority_dimensions": ["goal_relevance"],
            "priority_tuple": [1.0],
        },
    }]


class CurrentSourceStateBundleTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.db = root / "brain.db"
        self.claims = root / "claims.json"
        self.store = ProjectBrainStore(self.db)
        self.store.initialize()
        self.store.upsert_object({
            "object_id": "F1", "object_type": "FRONTIER_ITEM", "subject_id": "S",
            "domain_id": "CORE", "privacy_class": "PROJECT_PRIVATE", "epistemic_class": "DECISION",
            "frontier_kind": "LATENT_OPPORTUNITY", "frontier_status": "OPEN",
            "goal_refs": [], "dependency_refs": [], "value_vector": {"goal_relevance": 1.0},
        })
        write_claim(self.claims, {"schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 0, "tasks": []})

    def tearDown(self):
        self.td.cleanup()

    def grant(self, capability="IMPLEMENT"):
        self.store.register_authority_grant({
            "grant_id": "G1", "actor_id": "W1", "subject_id": "S", "domain_id": "CORE",
            "capability": capability, "authorized_by": "HUMAN_OWNER",
        }, audit_event_id="AUD-G1")

    def build(self, **kwargs):
        # Mirror canonical frontier projection visibility without creating audit side effects.
        with self.store.connect() as con:
            has_retrieve = con.execute(
                "SELECT 1 FROM authority_grants WHERE grant_id='G-RETRIEVE'"
            ).fetchone()
        if not has_retrieve:
            self.store.register_authority_grant({
                "grant_id": "G-RETRIEVE", "actor_id": "W1", "subject_id": "S", "domain_id": "CORE",
                "capability": "RETRIEVE", "authorized_by": "HUMAN_OWNER",
            }, audit_event_id="AUD-G-RETRIEVE")
        args = dict(
            canonical_main_ref="main@abc", actor_id="W1", subject_id="S", domains=["CORE"],
            claim_state_path=self.claims, schedule_results=schedule(), generated_at_utc="2026-09-21T18:40:00Z",
        )
        args.update(kwargs)
        return build_current_source_state_bundle(self.store, **args)

    def test_explicit_current_empty_state_is_distinct_from_unavailable(self):
        out = self.build()
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["task_records"], [])
        self.assertEqual(out["claim_state"]["tasks"], [])
        self.assertEqual(out["lease_records"], [])
        missing = self.build(claim_state_path=Path(self.td.name) / "missing.json")
        self.assertEqual(missing["status"], "FAIL_CLOSED")
        self.assertEqual(missing["reason"], "CLAIM_STATE_UNAVAILABLE")

    def test_version_and_provenance_binding_changes_source_identity(self):
        first = self.build()
        state = {"schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 1, "tasks": []}
        write_claim(self.claims, state)
        second = self.build()
        self.assertNotEqual(first["source_state_ref"], second["source_state_ref"])
        self.assertEqual(second["version_metadata"]["claim_state_version"], 1)
        self.assertIn("authority_state", second["source_refs"])

    def test_snapshot_consistency_rejects_scheduler_frontier_version_mismatch(self):
        out = self.build(schedule_results=schedule(state_version=99))
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "SCHEDULE_FRONTIER_VERSION_MISMATCH")

    def test_current_authority_is_bound_and_not_persisted_snapshot(self):
        self.grant()
        out = self.build()
        self.assertEqual(out["status"], "PASS")
        decision = out["authority_decisions"][0]
        self.assertEqual(decision["decision"], "ALLOW")
        self.assertEqual(decision["state_ref"], out["source_refs"]["authority_state"])
        self.assertFalse(decision["persisted_authority_snapshot_used"])

    def test_frontier_scoped_implement_satisfies_semantic_implement(self):
        bounded = frontier_scoped_capability(
            subject_id="S",
            domain_id="CORE",
            frontier_id="F1",
            frontier_state_version=1,
            semantic_capability="IMPLEMENT",
        )
        self.grant(capability=bounded)
        out = self.build()
        self.assertEqual(out["status"], "PASS")
        decision = out["authority_decisions"][0]
        self.assertEqual(decision["decision"], "ALLOW")
        cap = decision["capability_decisions"][0]
        self.assertEqual(cap["reason_code"], "ACTIVE_EXPLICIT_FRONTIER_SCOPED_GRANT")
        self.assertEqual(cap["authority_scope"], "FRONTIER_VERSION_SCOPED")
        self.assertEqual(cap["bounded_capability"], bounded)

    def test_current_task_claim_and_lease_projection(self):
        self.store.upsert_object({
            "object_id": "T1", "object_type": "TASK", "subject_id": "S", "domain_id": "CORE",
            "privacy_class": "PROJECT_PRIVATE", "epistemic_class": "DECISION", "frontier_id": "F1",
            "task_status": "REGISTERED", "authority_snapshot": {"decision": "ALLOW"},
        })
        self.store.upsert_object({
            "object_id": "L1", "object_type": "LEASE", "subject_id": "S", "domain_id": "CORE",
            "privacy_class": "PROJECT_PRIVATE", "epistemic_class": "DECISION", "lease_class": "WORK_ITEM",
            "lease_status": "ACTIVE", "task_id": "T1", "authority_snapshot": {"decision": "ALLOW"},
        })
        write_claim(self.claims, {
            "schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 4,
            "tasks": [{"task_id": "T1", "state": "ACTIVE"}],
        })
        out = self.build()
        self.assertEqual([x["object_id"] for x in out["task_records"]], ["T1"])
        self.assertEqual(out["claim_state"]["tasks"][0]["task_id"], "T1")
        self.assertEqual([x["object_id"] for x in out["lease_records"]], ["L1"])

    def test_repository_silence_does_not_become_free(self):
        missing = self.build(claim_state_path=Path(self.td.name) / "absent.json")
        self.assertEqual(missing["status"], "FAIL_CLOSED")
        self.assertNotIn("occupation_state", missing)

    def test_stale_persisted_authority_snapshot_is_rejected_as_current_authority(self):
        self.store.upsert_object({
            "object_id": "T1", "object_type": "TASK", "subject_id": "S", "domain_id": "CORE",
            "privacy_class": "PROJECT_PRIVATE", "epistemic_class": "DECISION", "frontier_id": "F1",
            "task_status": "REGISTERED", "authority_snapshot": {"decision": "ALLOW", "grant_refs": ["OLD"]},
        })
        out = self.build()
        self.assertEqual(out["authority_decisions"][0]["decision"], "DENY")
        self.assertEqual(out["authority_decisions"][0]["grant_refs"], [])

    def test_claim_state_change_during_snapshot_fails_closed(self):
        import Core.coordination.current_source_state_bundle as mod
        original = mod._read_claim_bytes
        calls = {"n": 0}
        def changing(path):
            calls["n"] += 1
            out = original(path)
            if calls["n"] == 2 and out["status"] == "PASS":
                out = dict(out)
                out["bytes_sha256"] = "0" * 64
            return out
        mod._read_claim_bytes = changing
        try:
            out = self.build()
        finally:
            mod._read_claim_bytes = original
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "CLAIM_STATE_CHANGED_DURING_SNAPSHOT")

    def test_deterministic_rebuild(self):
        self.grant()
        first = self.build()
        second = self.build()
        self.assertEqual(first, second)

    def test_no_state_mutation_or_authority_side_effects(self):
        self.grant()
        warm = self.build()
        self.assertEqual(warm["status"], "PASS")
        before_db = hashlib.sha256(self.db.read_bytes()).hexdigest()
        before_claim = hashlib.sha256(self.claims.read_bytes()).hexdigest()
        with self.store.connect() as con:
            before_audit = con.execute("SELECT COUNT(*) AS n FROM security_audit").fetchone()["n"]
        out = self.build()
        self.assertEqual(out["status"], "PASS")
        after_db = hashlib.sha256(self.db.read_bytes()).hexdigest()
        after_claim = hashlib.sha256(self.claims.read_bytes()).hexdigest()
        with self.store.connect() as con:
            after_audit = con.execute("SELECT COUNT(*) AS n FROM security_audit").fetchone()["n"]
        self.assertEqual(before_db, after_db)
        self.assertEqual(before_claim, after_claim)
        self.assertEqual(before_audit, after_audit)


if __name__ == "__main__":
    unittest.main()
