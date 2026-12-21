"""R243: transfer admission from verified estate records."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.mathematics.justified_transfer import justified_transfers


class JustifiedTransferTests(unittest.TestCase):
    def test_proven_dependency_with_verification_is_justified(self):
        rec = {"id": "thm_spectral", "status": "proven",
               "dependencies": ["cap_normal_matrix"],
               "verified_by": ["test_spectral_diagonalization"]}
        out = justified_transfers([rec])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].source, "cap_normal_matrix")
        self.assertEqual(out[0].target, "thm_spectral")
        self.assertEqual(out[0].evidence, ("test_spectral_diagonalization",))

    def test_proof_text_alone_justifies_when_verification_required(self):
        rec = {"id": "thm_fta", "status": "verified",
               "dependencies": ["cap_polynomial"],
               "proof": "root exists by fundamental theorem of algebra"}
        self.assertEqual(len(justified_transfers([rec])), 1)

    def test_empty_dependencies_yield_no_transfer(self):
        rec = {"id": "thm_fta", "status": "proven",
               "dependencies": [], "verified_by": ["x"]}
        self.assertEqual(justified_transfers([rec]), [])

    def test_unproven_status_yields_no_transfer(self):
        rec = {"id": "guess", "status": "hypothesis",
               "dependencies": ["cap_a"], "verified_by": ["x"]}
        self.assertEqual(justified_transfers([rec]), [])

    def test_missing_verification_is_rejected(self):
        rec = {"id": "thm_x", "status": "proven",
               "dependencies": ["cap_a"], "proof": None}
        self.assertEqual(justified_transfers([rec]), [])
        self.assertEqual(len(justified_transfers([rec], require_verification=False)), 1)

    def test_self_dependency_is_skipped(self):
        rec = {"id": "cap_a", "status": "proven",
               "dependencies": ["cap_a"], "verified_by": ["x"]}
        self.assertEqual(justified_transfers([rec]), [])


if __name__ == "__main__":
    unittest.main()
