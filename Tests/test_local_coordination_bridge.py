#!/usr/bin/env python3
import tempfile
import unittest
from pathlib import Path

from Core.coordination.local_coordination_bridge import LocalCoordinationBridge
from Core.coordination.sqlite_store import ProjectBrainStore


def event(event_id, event_type, **extra):
    row = {
        "schema": "PB_SESSION_COORDINATION_EVENT_V1",
        "event_id": event_id,
        "event_type": event_type,
        "session_id": "S1",
        "observed_main_ref": "main@abc",
        "emitted_at_utc": "2026-09-21T22:00:00Z",
        "source_refs": [f"SRC:{event_id}"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }
    row.update(extra)
    return row


class LocalCoordinationBridgeTests(unittest.TestCase):
    def make_bridge(self):
        td = tempfile.TemporaryDirectory()
        path = Path(td.name) / "brain.db"
        ProjectBrainStore(path).initialize()
        return td, LocalCoordinationBridge(str(path))

    def test_empty_snapshot_passes(self):
        td, bridge = self.make_bridge()
        try:
            out = bridge.snapshot()
            self.assertEqual(out["status"], "PASS")
            self.assertEqual(out["projection"]["event_count"], 0)
            self.assertFalse(out["current_runtime_epoch_asserted"])
        finally:
            td.cleanup()

    def test_emit_then_snapshot(self):
        td, bridge = self.make_bridge()
        try:
            e = event("E1", "SESSION_ONLINE")
            emitted = bridge.emit(e)
            self.assertEqual(emitted["status"], "PASS")
            snap = bridge.snapshot()
            self.assertEqual(snap["projection"]["event_count"], 1)
            self.assertEqual(snap["projection"]["unseen_events"][0]["event_id"], "E1")
        finally:
            td.cleanup()

    def test_cursor_hides_seen_event(self):
        td, bridge = self.make_bridge()
        try:
            bridge.emit(event("E1", "SESSION_ONLINE"))
            snap = bridge.snapshot(seen_event_ids=["E1"])
            self.assertEqual(snap["projection"]["unseen_events"], [])
        finally:
            td.cleanup()

    def test_snapshot_ignores_noncoordination_runtime_event(self):
        td, bridge = self.make_bridge()
        try:
            bridge.store.record_event({
                "event_id": "PB_EVENT:SEED:1",
                "event_type": "PROJECT_SUBTREE_SEED_APPLIED",
                "project_id": "PB_PROJECT:TEST",
            })
            bridge.emit(event("E1", "SESSION_ONLINE"))
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "PASS")
            self.assertEqual(snap["projection"]["event_count"], 1)
            self.assertEqual(snap["projection"]["unseen_events"][0]["event_id"], "E1")
        finally:
            td.cleanup()

    def test_legacy_event_missing_time_and_main_uses_read_only_sentinels(self):
        td, bridge = self.make_bridge()
        try:
            legacy = event("E_LEGACY", "SESSION_ONLINE")
            legacy.pop("emitted_at_utc")
            legacy.pop("observed_main_ref")
            bridge.store.record_event(legacy)
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "PASS")
            self.assertEqual(snap["projection"]["event_count"], 1)
            row = snap["projection"]["unseen_events"][0]
            self.assertEqual(row["event_id"], "E_LEGACY")
            self.assertTrue(row["emitted_at_utc"].startswith("1970-01-01T"))
            self.assertTrue(
                row["observed_main_ref"].startswith("legacy@unresolved:")
            )
            self.assertTrue(row["legacy_projection_compatibility"]["read_only"])
        finally:
            td.cleanup()

    def test_store_append_order_beats_future_skew_for_work_lifecycle(self):
        td, bridge = self.make_bridge()
        try:
            bridge.emit(
                event(
                    "E_INTENT",
                    "WORK_INTENT",
                    work_id="WORK:1",
                    emitted_at_utc="2099-01-01T00:00:00Z",
                    collision_scopes=["SCOPE:1"],
                )
            )
            bridge.emit(
                event(
                    "E_COMPLETE",
                    "WORK_COMPLETE",
                    work_id="WORK:1",
                    emitted_at_utc="2026-09-24T23:59:00Z",
                    collision_scopes=["SCOPE:1"],
                    reselection_required=True,
                )
            )
            snap = bridge.snapshot()
            self.assertEqual("PASS", snap["status"])
            self.assertEqual([], snap["projection"]["active_work_intents"])
            self.assertEqual("WORK:1", snap["projection"]["terminal_work"][0]["work_id"])
            self.assertEqual("COMPLETE", snap["projection"]["terminal_work"][0]["state"])
            unseen = {row["event_id"]: row for row in snap["projection"]["unseen_events"]}
            self.assertEqual("2099-01-01T00:00:00Z", unseen["E_INTENT"]["emitted_at_utc"])
            self.assertNotIn("_projection_order", unseen["E_INTENT"])
        finally:
            td.cleanup()

    def test_malformed_coordination_event_still_fails_closed(self):
        td, bridge = self.make_bridge()
        try:
            bridge.store.record_event({
                "event_id": "E_BAD",
                "event_type": "WORK_COMPLETE",
            })
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "FAIL_CLOSED")
            self.assertEqual(
                snap["projection"]["reason"],
                "EVENT_REQUIRED_FIELD_MISSING",
            )
        finally:
            td.cleanup()

    def test_snapshot_normalizes_only_legacy_null_timestamp_without_mutating_store(self):
        td, bridge = self.make_bridge()
        try:
            legacy = event("E_LEGACY", "WORK_COMPLETE", work_id="W_OLD")
            legacy["emitted_at_utc"] = None
            bridge.store.record_event(legacy)
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "PASS")
            self.assertEqual(snap["legacy_compatibility"]["normalized_missing_emitted_at_count"], 1)
            self.assertEqual(snap["legacy_compatibility"]["normalized_event_ids"], ["E_LEGACY"])
            self.assertFalse(snap["legacy_compatibility"]["stored_payloads_mutated"])
            self.assertEqual(bridge.store.get_event("E_LEGACY")["emitted_at_utc"], None)
            terminal = snap["projection"]["terminal_work"]
            self.assertTrue(any(row["work_id"] == "W_OLD" and row["state"] == "COMPLETE" for row in terminal))
        finally:
            td.cleanup()

    def test_snapshot_normalizes_legacy_missing_main_ref_from_provenance(self):
        td, bridge = self.make_bridge()
        try:
            legacy = event("E_MAIN_LEGACY", "CHECKPOINT_PUBLISHED")
            legacy["observed_main_ref"] = None
            legacy["source_refs"] = ["merge@abcdef1234567890"]
            bridge.store.record_event(legacy)
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "PASS")
            compat = snap["legacy_compatibility"]
            self.assertEqual(compat["normalized_missing_observed_main_ref_count"], 1)
            row = compat["observed_main_ref_normalizations"][0]
            self.assertEqual(row["normalized_ref"], "legacy@commit:abcdef1234567890")
            self.assertEqual(row["basis"], "PROVENANCE_COMMIT_REF")
            self.assertIsNone(bridge.store.get_event("E_MAIN_LEGACY")["observed_main_ref"])
        finally:
            td.cleanup()

    def test_snapshot_marks_unresolved_legacy_main_ref_without_claiming_currentness(self):
        td, bridge = self.make_bridge()
        try:
            legacy = event("E_MAIN_UNKNOWN", "CHECKPOINT_PUBLISHED")
            legacy["observed_main_ref"] = None
            legacy["source_refs"] = ["PB_WORK_RELEASE:abc"]
            bridge.store.record_event(legacy)
            snap = bridge.snapshot()
            self.assertEqual(snap["status"], "PASS")
            row = snap["legacy_compatibility"]["observed_main_ref_normalizations"][0]
            self.assertEqual(row["normalized_ref"], "legacy@unresolved:E_MAIN_UNKNOWN")
            self.assertEqual(row["basis"], "UNRESOLVED_LEGACY_CURRENTNESS")
            self.assertFalse(snap["current_runtime_epoch_asserted"])
        finally:
            td.cleanup()

    def test_emit_with_null_timestamp_remains_strict_and_fails_closed(self):
        td, bridge = self.make_bridge()
        try:
            bad = event("E_NEW_BAD", "WORK_COMPLETE", work_id="W_NEW")
            bad["emitted_at_utc"] = None
            emitted = bridge.emit(bad)
            self.assertEqual(emitted["status"], "FAIL_CLOSED")
            self.assertEqual(emitted["validation"]["reason"], "EVENT_REQUIRED_FIELD_MISSING")
        finally:
            td.cleanup()

    def test_invalid_event_fails_closed(self):
        td, bridge = self.make_bridge()
        try:
            out = bridge.emit({"event_id":"E1","event_type":"SESSION_ONLINE"})
            self.assertEqual(out["status"], "FAIL_CLOSED")
        finally:
            td.cleanup()


if __name__ == "__main__":
    unittest.main()
