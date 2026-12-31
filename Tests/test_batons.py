"""Tests for S3 — baton ledger, checkpoint/release/resume continuity and fork/join (Core.coordination.batons).

The prototype decomposition/join semantics live in Tests/test_baton_decomposition.py (ported);
these tests cover the FU baton ledger lifecycle and its recording of the fork/join.
"""
import tempfile
import unittest
from pathlib import Path

from Core.coordination import batons as bm


def _parent_kwargs():
    return dict(
        work_id="WORK:INCREMENT-1",
        objective="S3 increment: work baton ledger and continuity",
        collision_scopes=["repo:alpha", "evidence:alpha"],
        required_capabilities=["IMPLEMENT", "VALIDATE"],
        authority_prerequisites=["GRANT:IMPLEMENT", "GRANT:VALIDATE"],
        bounded_context_refs=["CTX:SPEC", "CTX:CODE", "CTX:TESTS", "CTX:EVIDENCE"],
        completion_criteria=["parent done"],
        source_refs=["STATE:1"],
        temporary_role_expectation="MISSION_OWNER",
    )


def _child_specs():
    return [
        {"child_key": "implementation", "objective": "Implement bounded source slice.",
         "collision_scopes": ["repo:alpha:src"], "parent_collision_scope_refs": ["repo:alpha"],
         "required_capabilities": ["IMPLEMENT"], "authority_prerequisites": ["GRANT:IMPLEMENT"],
         "bounded_context_refs": ["CTX:SPEC", "CTX:CODE"], "depends_on_children": [],
         "completion_criteria": ["implementation artifact ready"],
         "temporary_role_expectation": "IMPLEMENTER"},
        {"child_key": "validation", "objective": "Build independent validation slice.",
         "collision_scopes": ["repo:alpha:tests"], "parent_collision_scope_refs": ["repo:alpha"],
         "required_capabilities": ["VALIDATE"], "authority_prerequisites": ["GRANT:VALIDATE"],
         "bounded_context_refs": ["CTX:SPEC", "CTX:TESTS"], "depends_on_children": [],
         "completion_criteria": ["validation artifact ready"],
         "temporary_role_expectation": "VALIDATOR"},
    ]


class BatonLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()
        opened = bm.open_baton(self.es, **_parent_kwargs())
        self.assertEqual(opened["status"], "BATON_OPEN")
        self.baton = opened["baton"]
        self.bid = self.baton["baton_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_baton_shape_never_grants_authority(self):
        self.assertEqual(self.baton["schema"], "PB_WORK_BATON_V1")
        self.assertIs(self.baton["offer_grants_authority"], False)
        self.assertEqual(self.baton["authority_effect"], "NONE")
        self.assertEqual(self.baton["control_plane_effect"], "COORDINATION_ONLY")
        self.assertEqual(self.baton["current_stage"], "OPEN")
        self.assertIsNone(self.baton["fork_join"])

    def test_open_activate_checkpoint_release_resume_complete(self):
        act = bm.activate(self.es, self.bid, worker="worker:a")
        self.assertEqual(act["status"], "BATON_ACTIVE")
        cp = bm.checkpoint(self.es, self.bid, worker="worker:a",
                           checkpoint_data={"done": ["S3.1"], "next": ["S3.2"]}, note="after step 1")
        self.assertEqual(cp["status"], "CHECKPOINTED")
        self.assertEqual(cp["checkpoints"], 1)
        rel = bm.release_for_handoff(self.es, self.bid, worker="worker:a", note="session end")
        self.assertEqual(rel["status"], "BATON_RELEASED")
        self.assertEqual(rel["checkpoint_ref"], cp["checkpoint_ref"])
        # the same worker cannot resume the baton it released (prototype rule)
        same = bm.resume(self.es, self.bid, worker="worker:a")
        self.assertEqual(same["status"], "FAIL_CLOSED")
        self.assertEqual(same["reason"], "REPLACEMENT_WORKER_MUST_BE_DISTINCT")
        res = bm.resume(self.es, self.bid, worker="worker:b")
        self.assertEqual(res["status"], "BATON_RESUMED")
        self.assertEqual(res["predecessor_worker"], "worker:a")
        self.assertEqual(res["checkpoint_ref"], cp["checkpoint_ref"])
        self.assertEqual(res["resume_count"], 1)
        done = bm.complete(self.es, self.bid, worker="worker:b", result_ref="commit:abc123")
        self.assertEqual(done["status"], "BATON_COMPLETE")
        st = bm.status(self.es)
        self.assertEqual(st["counts"].get("COMPLETE"), 1)
        self.assertEqual(st["batons"][0]["result_ref"], "commit:abc123")
        got = bm.get(self.es, self.bid)
        self.assertEqual(got["continuity"]["resume_count"], 1)
        self.assertEqual(got["continuity"]["handoff_count"], 1)
        self.assertEqual(got["completed_at_utc"] is not None, True)

    def test_refusals(self):
        twice = bm.activate(self.es, self.bid, worker="worker:a")
        self.assertEqual(twice["status"], "BATON_ACTIVE")
        again = bm.activate(self.es, self.bid, worker="worker:c")
        self.assertEqual(again["status"], "FAIL_CLOSED")
        self.assertEqual(again["reason"], "BATON_NOT_OPEN")
        wrong = bm.checkpoint(self.es, self.bid, worker="worker:z", checkpoint_data={})
        self.assertEqual(wrong["status"], "FAIL_CLOSED")
        self.assertEqual(wrong["reason"], "LEASE_WORKER_MISMATCH")
        no_cp = bm.release_for_handoff(self.es, self.bid, worker="worker:a")
        self.assertEqual(no_cp["status"], "FAIL_CLOSED")
        self.assertEqual(no_cp["reason"], "HANDOFF_IDENTITY_INCOMPLETE")
        not_released = bm.resume(self.es, self.bid, worker="worker:b")
        self.assertEqual(not_released["status"], "FAIL_CLOSED")
        self.assertEqual(not_released["reason"], "BATON_NOT_RELEASED")
        no_ref = bm.complete(self.es, self.bid, worker="worker:a", result_ref="")
        self.assertEqual(no_ref["status"], "FAIL_CLOSED")
        self.assertEqual(no_ref["reason"], "RESULT_REF_REQUIRED")
        missing = bm.activate(self.es, "PB_WORK_BATON:missing", worker="worker:a")
        self.assertEqual(missing["reason"], "BATON_NOT_FOUND")

    def test_decompose_records_children_and_join_barrier_then_join(self):
        plan = bm.decompose(self.es, self.bid, _child_specs())
        self.assertEqual(plan["status"], "DECOMPOSITION_CANDIDATE")
        self.assertTrue(plan.get("recorded"))
        self.assertEqual(plan["child_count"], 2)
        self.assertEqual(len(plan["added_child_baton_ids"]), 2)
        st = bm.status(self.es)
        self.assertEqual(st["counts"].get("FORK_CANDIDATE"), 2)
        self.assertIn(self.bid, st["plans"])
        self.assertFalse(st["plans"][self.bid]["join_condition_verified"])
        # join is pending while no child has completed
        pending = bm.join(self.es, self.bid)
        self.assertEqual(pending["status"], "JOIN_PENDING")
        # children become work: activate + complete through the ledger
        for child_id in plan["added_child_baton_ids"]:
            self.assertEqual(bm.activate(self.es, child_id, worker="worker:child")["status"],
                             "BATON_ACTIVE")
            done = bm.complete(self.es, child_id, worker="worker:child",
                               result_ref="artifact:" + child_id[-8:])
            self.assertEqual(done["status"], "BATON_COMPLETE")
        ready = bm.join(self.es, self.bid)
        self.assertEqual(ready["status"], "JOIN_READY")
        self.assertTrue(ready.get("recorded"))
        self.assertFalse(ready["parent_completion_implied"])
        st2 = bm.status(self.es)
        self.assertTrue(st2["plans"][self.bid]["join_condition_verified"])
        # no plan for an unknown parent → fail closed
        self.assertEqual(bm.join(self.es, "PB_WORK_BATON:nope")["reason"], "NO_DECOMPOSITION_PLAN")

    def test_decompose_fail_closed_on_invalid_child_specs(self):
        bad = _child_specs()
        bad[0]["required_capabilities"] = ["WRITE"]  # widens parent capabilities
        out = bm.decompose(self.es, self.bid, bad)
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "CHILD_CAPABILITY_WIDENS_PARENT")
        self.assertEqual(bm.status(self.es)["counts"].get("FORK_CANDIDATE", 0), 0)


if __name__ == "__main__":
    unittest.main()
