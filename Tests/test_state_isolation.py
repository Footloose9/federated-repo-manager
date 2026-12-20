"""R231: tests must not read or write the live checkout engine_state."""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import re
import unittest
from pathlib import Path

LIVE_STATE = Path(r"C:/Users/iamhu/FabricaUltima/engine_state").resolve()
TESTS_DIR = Path(__file__).resolve().parent

CONSTRUCTOR_RE = re.compile(r"(create_system\(|AutonomousReconciliationEngine\(|PersistenceManager\()")


class TestStateIsolation(unittest.TestCase):
    def test_default_persistence_manager_does_not_use_live_state(self):
        from Core.persistence_manager import PersistenceManager
        pm = PersistenceManager()
        state_dir = Path(pm.state_dir).resolve()
        self.assertNotEqual(state_dir.parent, LIVE_STATE.parent,
                            "default PersistenceManager points at live engine_state")
        self.assertFalse(str(state_dir).lower().startswith(str(LIVE_STATE).lower()),
                         "default PersistenceManager points inside live engine_state")

    def test_modules_that_construct_engines_import_state_isolation(self):
        missing = []
        for path in sorted(TESTS_DIR.glob("test_*.py")):
            if path.name == Path(__file__).name:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if CONSTRUCTOR_RE.search(text) and "import _test_state" not in text:
                missing.append(path.name)
        self.assertEqual(missing, [], f"test modules missing _test_state isolation: {missing}")


if __name__ == "__main__":
    unittest.main()
