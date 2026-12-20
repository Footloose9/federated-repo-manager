"""Sweep-cursor tests for Core.assimilation (estate-wide convergence)."""
import os, sys, tempfile, importlib, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _TE:
    def __init__(self):
        self.capability_index = {}
    def register_capability(self, cap):
        self.capability_index[cap.name] = cap


class _Engine:
    def __init__(self):
        self.transfer_engine = _TE()
        self._assimilation_store = {}


def _make_tree(root, n, sub="files"):
    d = os.path.join(root, sub)
    os.makedirs(d, exist_ok=True)
    for i in range(n):
        with open(os.path.join(d, f"doc_{i:04d}.md"), "w", encoding="utf-8") as f:
            f.write(f"# Doc {i}\nunique body content {i} " + "x" * 50)
    # junk dir must be skipped
    os.makedirs(os.path.join(root, "node_modules"), exist_ok=True)
    with open(os.path.join(root, "node_modules", "junk.md"), "w") as f:
        f.write("junk")
    # non-knowledge ext must be skipped (R236: .py is now an eligible artifact)
    with open(os.path.join(d, "code.log"), "w") as f:
        f.write("no")
    return d


def test_sweep_converges_over_whole_tree():
    from Core.assimilation import assimilate, _enumerate_candidates
    with tempfile.TemporaryDirectory() as tmp:
        n = 12
        _make_tree(tmp, n)
        eng = _Engine()
        offset, seen = 0, set()
        candidates = _enumerate_candidates([tmp])
        assert len(candidates) == n, f"expected {n} candidates, got {len(candidates)}"
        assert candidates == sorted(candidates), "candidates must be deterministically sorted"
        passes = 0
        while passes < 6:  # budget 5 -> ceil(12/5)=3 passes to cover; extra passes prove idempotency
            st = assimilate(eng, [tmp], max_files=5, sweep=True, sweep_offset=offset,
                            candidates=candidates, verbose=False)
            assert st["scanned"] == min(5, n)
            offset = st["next_offset"]
            passes += 1
        assert len(eng._assimilation_store) == n, f"store has {len(eng._assimilation_store)}"
        # convergence + idempotency: re-running any pass registers nothing new
        st = assimilate(eng, [tmp], max_files=5, sweep=True, sweep_offset=0,
                        candidates=candidates, verbose=False)
        assert st["registered"] == 0 and st["dup_hash"] == st["scanned"]


def test_sweep_offset_wraps():
    from Core.assimilation import assimilate, _enumerate_candidates
    with tempfile.TemporaryDirectory() as tmp:
        _make_tree(tmp, 7)
        eng = _Engine()
        candidates = _enumerate_candidates([tmp])
        st = assimilate(eng, [tmp], max_files=5, sweep=True, sweep_offset=5,
                        candidates=candidates, verbose=False)
        assert st["scanned"] == 5            # wraparound window: 5..6,0..2
        assert st["next_offset"] == 10 % 7   # = 3


def test_legacy_head_mode_unchanged():
    from Core.assimilation import assimilate
    with tempfile.TemporaryDirectory() as tmp:
        _make_tree(tmp, 8)
        eng = _Engine()
        st = assimilate(eng, [tmp], max_files=3, verbose=False)
        assert st["scanned"] == 3 and "next_offset" not in st


class AssimilationSweepTests(unittest.TestCase):
    def test_sweep_converges_over_whole_tree(self):
        test_sweep_converges_over_whole_tree()

    def test_sweep_offset_wraps(self):
        test_sweep_offset_wraps()

    def test_legacy_head_mode_unchanged(self):
        test_legacy_head_mode_unchanged()


if __name__ == "__main__":
    unittest.main()
