"""G6.4: assimilation pacing defaults live on the engine, not in configure_*."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.autonomous_integration import AutonomousReconciliationEngine


class PacingDefaults(unittest.TestCase):
    def _bare_engine(self):
        e = object.__new__(AutonomousReconciliationEngine)
        e.ASSIMILATION_INTERVAL = 1
        e.ASSIMILATION_FILE_BUDGET = 5000
        e.CONCEPT_INTERVAL = 10
        e.CONCEPT_RECORD_BUDGET = 2000
        return e

    def test_configure_assimilation_keeps_engine_pacing(self):
        e = self._bare_engine()
        e.configure_assimilation([sys.prefix])
        self.assertEqual(e.ASSIMILATION_INTERVAL, 1)
        self.assertEqual(e.ASSIMILATION_FILE_BUDGET, 5000)
        self.assertEqual(e._assimilation_roots, [sys.prefix])

    def test_configure_assimilation_explicit_override_still_works(self):
        e = self._bare_engine()
        e.configure_assimilation([sys.prefix], interval=4, file_budget=250)
        self.assertEqual(e.ASSIMILATION_INTERVAL, 4)
        self.assertEqual(e.ASSIMILATION_FILE_BUDGET, 250)

    def test_configure_concept_model_keeps_engine_pacing(self):
        e = self._bare_engine()
        e.CONCEPT_INTERVAL = 7
        e.CONCEPT_RECORD_BUDGET = 333
        e.configure_concept_model()
        self.assertEqual(e.CONCEPT_INTERVAL, 7)
        self.assertEqual(e.CONCEPT_RECORD_BUDGET, 333)
        self.assertTrue(e._concept_enabled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
