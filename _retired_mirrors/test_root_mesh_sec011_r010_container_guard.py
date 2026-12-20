from __future__ import annotations

import unittest

from root_mesh_signed_delta_malformed_input_candidate_r001 import verify_envelope_candidate


class Sec011ContainerGuardR010Tests(unittest.TestCase):
    def test_none_container_returns_structured_rejection(self):
        self.assertEqual(
            verify_envelope_candidate(None, expected_destination="peer:receiver", now=1_700_000_000),
            (False, "MALFORMED_ENVELOPE"),
        )

    def test_list_container_returns_structured_rejection(self):
        self.assertEqual(
            verify_envelope_candidate([], expected_destination="peer:receiver", now=1_700_000_000),
            (False, "MALFORMED_ENVELOPE"),
        )


if __name__ == "__main__":
    unittest.main()
