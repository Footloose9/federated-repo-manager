"""Assimilation sweep-cursor persistence: convergence survives restarts."""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _StubEngine:
    """Minimum surface PersistenceManager touches in the light save + load paths."""
    def __init__(self):
        self.cycle_count = 7
        self._assimilation_roots = ["x"]
        self._assimilation_sweep_offset = 12345
        self._god_mode = None


def test_cursor_roundtrip():
    from Core.persistence_manager import PersistenceManager
    with tempfile.TemporaryDirectory() as tmp:
        pm = PersistenceManager(base_path=tmp)
        pm.save_engine_state(_StubEngine(), allow_heavy=False)
        cp = os.path.join(tmp, "engine_state", "assimilation_cursor.json")
        assert os.path.exists(cp), "cursor file not written on light save"
        assert json.load(open(cp))["sweep_offset"] == 12345

        fresh = _StubEngine()
        fresh._assimilation_sweep_offset = 0
        pm2 = PersistenceManager(base_path=tmp)
        pm2.load_engine_state(fresh)
        assert fresh._assimilation_sweep_offset == 12345, \
            f"cursor not restored: {fresh._assimilation_sweep_offset}"
        assert fresh.cycle_count == 7


def test_cursor_absent_or_corrupt_is_nonfatal():
    from Core.persistence_manager import PersistenceManager
    with tempfile.TemporaryDirectory() as tmp:
        eng = _StubEngine()
        eng._assimilation_sweep_offset = 0
        PersistenceManager(base_path=tmp).load_engine_state(eng)  # no files at all
        assert eng._assimilation_sweep_offset == 0
        # corrupt cursor must not raise
        sd = os.path.join(tmp, "engine_state")
        open(os.path.join(sd, "assimilation_cursor.json"), "w").write("{not json")
        PersistenceManager(base_path=tmp).load_engine_state(eng)
        assert eng._assimilation_sweep_offset == 0


def test_no_cursor_write_without_roots():
    from Core.persistence_manager import PersistenceManager
    with tempfile.TemporaryDirectory() as tmp:
        eng = _StubEngine()
        eng._assimilation_roots = []  # assimilation not configured -> no cursor file
        PersistenceManager(base_path=tmp).save_engine_state(eng, allow_heavy=False)
        assert not os.path.exists(os.path.join(tmp, "engine_state", "assimilation_cursor.json"))


if __name__ == "__main__":
    test_cursor_roundtrip()
    test_cursor_absent_or_corrupt_is_nonfatal()
    test_no_cursor_write_without_roots()
    print("ALL CURSOR PERSISTENCE TESTS PASSED")
