from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from root_security_pulse_fabric_r001 import SecurityPulseFabricRefused, build_component_pulse_fabric


class SurfaceLifecycleReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="root-surface-lifecycle-")
        self.source = Path(self.temp.name) / "source.txt"
        self.source.write_text("source-bound", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def build(self, component):
        observer = {
            "component_id": component["observer_id"],
            "observer_id": component["component_id"],
            "observes": [],
            "lifecycle_state": "ACTIVE_SUPPORTING",
            "observation_status": "PASS",
        }
        return build_component_pulse_fabric(
            components=[component, observer],
            source_paths={"TEST_SOURCE": self.source},
            generation=2,
            observed_at_utc="2026-11-08T23:00:00Z",
        )

    def test_superseded_surface_is_archive_recommended_without_effect(self):
        fabric = self.build({
            "component_id": "OLD_SURFACE",
            "observer_id": "OLD_OBSERVER",
            "observes": [],
            "lifecycle_state": "SUPERSEDED_ARCHIVABLE",
            "observation_status": "PASS",
            "evidence": {"preserve_evidence": True, "superseded_by": "NEW_SURFACE"},
        })
        self.assertEqual(fabric["lifecycle_dispositions"][0]["recommended_surface"], "ARCHIVED_RECOVERABLE")
        self.assertEqual(fabric["lifecycle_findings"][0]["disposition"], "ARCHIVE_REVIEW_REQUIRED_PRESERVE_EVIDENCE")
        self.assertEqual(fabric["archive_effects_performed"], 0)
        self.assertEqual(fabric["deletion_effects_performed"], 0)
        self.assertFalse(fabric["dispatchable"])

    def test_archived_surface_cannot_reenter_active_view_without_fresh_evidence(self):
        with self.assertRaisesRegex(SecurityPulseFabricRefused, "ARCHIVED_REVIVAL_REQUIRES_FRESH_EVIDENCE"):
            self.build({
                "component_id": "OLD_SURFACE",
                "observer_id": "OLD_OBSERVER",
                "observes": [],
                "previous_lifecycle_state": "ARCHIVED_RECOVERABLE",
                "lifecycle_state": "ACTIVE_SUPPORTING",
                "observation_status": "PASS",
            })

        fabric = self.build({
            "component_id": "OLD_SURFACE",
            "observer_id": "OLD_OBSERVER",
            "observes": [],
            "previous_lifecycle_state": "ARCHIVED_RECOVERABLE",
            "reentry_evidence_ref": "receipt:source-revalidated",
            "lifecycle_state": "ACTIVE_SUPPORTING",
            "observation_status": "PASS",
            "evidence": {"archive_ref": "archive://old-surface"},
        })
        self.assertNotIn(
            "PULSE_FABRIC_ARCHIVED_REVIVAL_REQUIRES_FRESH_EVIDENCE",
            [item.get("reason") for item in fabric["lifecycle_findings"]],
        )
        self.assertEqual(fabric["archive_effects_performed"], 0)

    def test_archived_state_requires_recoverable_custody_reference(self):
        with self.assertRaisesRegex(SecurityPulseFabricRefused, "ARCHIVE_REF_REQUIRED"):
            self.build({
                "component_id": "OLD_SURFACE",
                "observer_id": "OLD_OBSERVER",
                "observes": [],
                "lifecycle_state": "ARCHIVED_RECOVERABLE",
                "observation_status": "PASS",
            })


if __name__ == "__main__":
    unittest.main(verbosity=2)
