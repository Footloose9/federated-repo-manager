#!/usr/bin/env python3
import unittest

from Core.coordination.frontier_authority import (
    evaluate_frontier_capability,
    frontier_scoped_capability,
)


class FrontierAuthorityTests(unittest.TestCase):
    def frontier(self, version=1):
        return {
            "object_id": "F1",
            "subject_id": "S1",
            "domain_id": "D1",
            "state_version": version,
        }

    def test_exact_frontier_version_scoped_grant_allows_semantic_capability(self):
        bounded = frontier_scoped_capability(
            subject_id="S1",
            domain_id="D1",
            frontier_id="F1",
            frontier_state_version=1,
            semantic_capability="IMPLEMENT",
        )
        out = evaluate_frontier_capability(
            frontier=self.frontier(1),
            semantic_capability="IMPLEMENT",
            authority_rows=[{
                "grant_id": "G-SCOPED",
                "subject_id": "S1",
                "domain_id": "D1",
                "capability": bounded,
                "status": "ACTIVE",
            }],
        )
        self.assertEqual(out["decision"], "ALLOW")
        self.assertEqual(out["reason_code"], "ACTIVE_EXPLICIT_FRONTIER_SCOPED_GRANT")
        self.assertEqual(out["authority_scope"], "FRONTIER_VERSION_SCOPED")
        self.assertEqual(out["scoped_grant_refs"], ["G-SCOPED"])

    def test_frontier_version_change_invalidates_scoped_grant(self):
        bounded = frontier_scoped_capability(
            subject_id="S1",
            domain_id="D1",
            frontier_id="F1",
            frontier_state_version=1,
            semantic_capability="IMPLEMENT",
        )
        out = evaluate_frontier_capability(
            frontier=self.frontier(2),
            semantic_capability="IMPLEMENT",
            authority_rows=[{
                "grant_id": "G-SCOPED",
                "subject_id": "S1",
                "domain_id": "D1",
                "capability": bounded,
                "status": "ACTIVE",
            }],
        )
        self.assertEqual(out["decision"], "DENY")
        self.assertEqual(out["reason_code"], "MISSING_ACTIVE_EXPLICIT_GRANT")
        self.assertEqual(out["scoped_grant_refs"], [])

    def test_explicit_generic_grant_remains_supported_but_distinguishable(self):
        out = evaluate_frontier_capability(
            frontier=self.frontier(1),
            semantic_capability="IMPLEMENT",
            authority_rows=[{
                "grant_id": "G-GENERIC",
                "subject_id": "S1",
                "domain_id": "D1",
                "capability": "IMPLEMENT",
                "status": "ACTIVE",
            }],
        )
        self.assertEqual(out["decision"], "ALLOW")
        self.assertEqual(out["reason_code"], "ACTIVE_EXPLICIT_GENERIC_GRANT")
        self.assertEqual(out["authority_scope"], "DOMAIN_CAPABILITY")
        self.assertEqual(out["generic_grant_refs"], ["G-GENERIC"])


if __name__ == "__main__":
    unittest.main()
