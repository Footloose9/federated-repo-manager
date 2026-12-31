#!/usr/bin/env python3
import unittest

from Core.coordination.work_field import project_work_field


def q(work_id, region, priority, *, context=None, occupied="FREE", unlock=0, critical=0.0):
    return {
        "work_id": work_id,
        "domain_id": "PROJECT_BRAIN_CONTROL_PLANE",
        "region_id": region,
        "priority_rank": priority,
        "reasoning_mass": 1.0,
        "implementation_mass": 1.0,
        "validation_mass": 0.5,
        "context_mass": 0.5,
        "uncertainty": 0.0,
        "dependency_unlock_count": unlock,
        "critical_path_weight": critical,
        "urgency": 0.0,
        "aging": 0.0,
        "collision_pressure": 0.0,
        "dependency_risk": 0.0,
        "parallelism_capacity": 2,
        "occupation_state": occupied,
        "context_refs": context or [],
    }


class WorkFieldTests(unittest.TestCase):
    def test_projects_mass_heat_and_bundle(self):
        out = project_work_field([
            q("W1", "HOT", 1, context=["A", "B"], unlock=3, critical=2.0),
            q("W2", "HOT", 2, context=["A", "C"], critical=1.0),
            q("W3", "COLD", 3),
        ])
        self.assertEqual("PASS", out["status"])
        self.assertEqual(3, out["summary"]["quantum_count"])
        self.assertEqual("HOT", out["regions"][0]["region_id"])
        self.assertEqual(1, out["summary"]["bundle_candidate_count"])
        self.assertGreater(out["bundle_candidates"][0]["context_reuse_ratio"], 0.0)

    def test_region_saturation_is_explicit(self):
        out = project_work_field([
            q("W1", "R", 1, occupied="WORKER:A"),
            q("W2", "R", 2, occupied="WORKER:B"),
        ])
        self.assertTrue(out["regions"][0]["saturated"])

    def test_duplicate_work_fails_closed(self):
        out = project_work_field([q("W1", "R", 1), q("W1", "R", 2)])
        self.assertEqual("FAIL_CLOSED", out["status"])
        self.assertEqual("DUPLICATE_WORK_ID", out["reason"])


if __name__ == "__main__":
    unittest.main()
