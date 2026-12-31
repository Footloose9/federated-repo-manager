#!/usr/bin/env python3
import copy
import unittest

from Core.coordination.session_clerical_projection import project_session_coordination


def event(event_id, event_type, session_id="S1", at="2026-09-21T21:00:00Z", **extra):
    row = {
        "schema": "PB_SESSION_COORDINATION_EVENT_V1",
        "event_id": event_id,
        "event_type": event_type,
        "session_id": session_id,
        "observed_main_ref": "main@abc",
        "emitted_at_utc": at,
        "source_refs": [f"SRC:{event_id}"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    row.update(extra)
    return row


class SessionClericalProjectionTests(unittest.TestCase):
    def test_deterministic_order_and_replay_dedup(self):
        a = event("E1", "SESSION_ONLINE")
        b = event("E2", "SESSION_HEARTBEAT", at="2026-09-21T21:01:00Z")
        out1 = project_session_coordination([a, b, copy.deepcopy(a)])
        out2 = project_session_coordination([b, a])
        self.assertEqual(out1["status"], "PASS")
        self.assertEqual(out1["feed_revision"], out2["feed_revision"])
        self.assertEqual(out1["event_count"], 2)

    def test_event_identity_collision_fails_closed(self):
        a = event("E1", "SESSION_ONLINE")
        b = event("E1", "SESSION_HEARTBEAT")
        out = project_session_coordination([a, b])
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "EVENT_IDENTITY_COLLISION")

    def test_work_intent_requires_work_id(self):
        out = project_session_coordination([event("E1", "WORK_INTENT")])
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "WORK_EVENT_REQUIRES_WORK_ID")

    def test_collision_warning_does_not_grant_authority(self):
        a = event("E1", "WORK_INTENT", session_id="S1", work_id="W1", collision_scopes=["src/core/x.py"])
        b = event("E2", "WORK_INTENT", session_id="S2", work_id="W2", collision_scopes=["src/core/x.py"])
        out = project_session_coordination([a, b])
        self.assertEqual(len(out["collision_warnings"]), 1)
        self.assertFalse(out["collision_warnings"][0]["grants_authority"])

    def test_completion_supersedes_prior_intent_in_projection(self):
        a = event("E1", "WORK_INTENT", work_id="W1", collision_scopes=["A"])
        b = event("E2", "WORK_COMPLETE", work_id="W1", at="2026-09-21T21:02:00Z")
        out = project_session_coordination([a, b])
        self.assertEqual(out["active_work_intents"], [])
        self.assertEqual(out["terminal_work"][0]["state"], "COMPLETE")
        self.assertTrue(any(x["event_id"] == "E2" for x in out["revalidation_triggers"]))

    def test_later_timestamp_intent_cannot_resurrect_terminal_work(self):
        complete = event(
            "E_COMPLETE",
            "WORK_COMPLETE",
            work_id="W1",
            at="2026-09-21T21:02:00Z",
        )
        stale_intent = event(
            "E_STALE_INTENT",
            "WORK_INTENT",
            work_id="W1",
            collision_scopes=["A"],
            at="2026-09-21T21:03:00Z",
        )
        out = project_session_coordination([complete, stale_intent])
        self.assertEqual([], out["active_work_intents"])
        self.assertEqual(1, len(out["terminal_work"]))
        self.assertEqual("E_COMPLETE", out["terminal_work"][0]["event_id"])
        self.assertEqual("COMPLETE", out["terminal_work"][0]["state"])

    def test_cursor_surfaces_only_unseen_events(self):
        a = event("E1", "SESSION_ONLINE")
        b = event("E2", "EVIDENCE_PUBLISHED", at="2026-09-21T21:01:00Z")
        out = project_session_coordination([a, b], seen_event_ids=["E1"])
        self.assertEqual([x["event_id"] for x in out["unseen_events"]], ["E2"])
        self.assertEqual(len(out["clerical_packets"]), 1)
        self.assertEqual(out["clerical_packets"][0]["stage"], "RESULT_EVIDENCE_INTAKE")

    def test_worker_delta_metadata_is_normalized_into_revalidation_trigger(self):
        out = project_session_coordination([
            event(
                "E1",
                "CHECKPOINT_PUBLISHED",
                affected_work_refs=["W3", "W3"],
                invalidated_assumption_refs=["ASSUME:B"],
                satisfied_dependency_refs=["DEP:A"],
                superseded_work_refs=[],
                reselection_required=True,
            )
        ])
        self.assertEqual(out["status"], "PASS")
        trigger = out["revalidation_triggers"][0]
        self.assertEqual(trigger["affected_work_refs"], ["W3"])
        self.assertEqual(trigger["invalidated_assumption_refs"], ["ASSUME:B"])
        self.assertEqual(trigger["satisfied_dependency_refs"], ["DEP:A"])
        self.assertTrue(trigger["reselection_required"])

    def test_invalid_worker_delta_metadata_fails_closed(self):
        out = project_session_coordination([
            event("E1", "CHECKPOINT_PUBLISHED", affected_work_refs="W3")
        ])
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "EVENT_LIST_FIELD_INVALID")

    def test_invalid_reselection_flag_fails_closed(self):
        out = project_session_coordination([
            event("E1", "CHECKPOINT_PUBLISHED", reselection_required="yes")
        ])
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "EVENT_RESELECTION_REQUIRED_INVALID")

    def test_silence_never_infers_dead_session(self):
        out = project_session_coordination([event("E1", "SESSION_ONLINE")])
        self.assertFalse(out["sessions"][0]["death_inferred"])

    def test_projection_does_not_mutate_input(self):
        rows = [event("E1", "SESSION_ONLINE")]
        before = copy.deepcopy(rows)
        project_session_coordination(rows)
        self.assertEqual(rows, before)


if __name__ == "__main__":
    unittest.main()
