"""R282 estate batch runner: scopes, budgets, idempotence, source immutability."""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _snapshot(root):
    """Content hashes of every file, to prove the runner never writes sources."""
    out = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            with open(full, "rb") as handle:
                out[os.path.relpath(full, root)] = hashlib.sha256(handle.read()).hexdigest()
    return out


def _make_engine(state_dir, estate):
    """Engine with persistence redirected to this test's temp state base."""
    import Core.autonomous_integration as ai
    from Core.persistence_manager import PersistenceManager as Real

    original = ai.PersistenceManager
    ai.PersistenceManager = lambda *a, **kw: Real(str(state_dir))
    try:
        return ai.AutonomousReconciliationEngine(
            estate_roots=[estate],
            ledger_path=os.path.join(state_dir, "ledger.db"),
        )
    finally:
        ai.PersistenceManager = original


def _tree(root):
    _write(os.path.join(root, "a.md"), "# Alpha\n\nfirst document body\n")
    _write(os.path.join(root, "b.md"), open(os.path.join(root, "a.md"), encoding="utf-8").read())
    _write(os.path.join(root, "c.txt"), "charlie body\n")
    _write(os.path.join(root, "notes", "private.md"), "delta body\n")
    _write(os.path.join(root, "credentials.md"), "TOKEN=not-real\n")
    _write(os.path.join(root, "cache", ".venvs", "x.md"), "generated venv file\n")
    with open(os.path.join(root, "big.bin"), "wb") as handle:
        handle.write(b"\x00\x01\x02binary")
    with open(os.path.join(root, "large.md"), "w", encoding="utf-8") as handle:
        handle.write("padding " * (700_000))  # > MAX_FILE_BYTES


class EstateBatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r282_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.estate = os.path.join(self.tmp, "estate")
        os.makedirs(self.estate)

    def _engine(self):
        return _make_engine(os.path.join(self.tmp, "state"), self.estate)

    def test_batch_registers_new_skips_policy_and_dedupes(self):
        from Core.recomposition.estate_assimilation import Batch, run_batch

        _tree(self.estate)
        before = _snapshot(self.estate)
        engine = self._engine()
        batch = Batch("test_batch", (self.estate,), max_files=1000, max_bytes=10 ** 9)
        manifest = run_batch(engine, batch, log=lambda _m: None)

        self.assertTrue(manifest["completed"], manifest)
        self.assertEqual(manifest["registered_total"], 3, manifest["slices"])
        self.assertEqual(manifest["duplicate_total"], 1, manifest["slices"])
        skipped = manifest["skipped"]
        self.assertEqual(skipped["sensitive_name"], 1, skipped)    # credentials.md
        self.assertEqual(skipped["invisible_dir"], 1, skipped)     # cache/.venvs
        self.assertEqual(skipped["binary_or_other"], 1, skipped)   # big.bin
        self.assertEqual(skipped["too_large"], 1, skipped)         # large.md
        self.assertEqual(len(engine._assimilation_store), 3)
        # sources untouched: no writes, no moves, no rewrites
        self.assertEqual(_snapshot(self.estate), before, "assimilation modified a source file")

    def test_budget_slices_reconcile_to_the_whole_batch(self):
        from Core.recomposition.estate_assimilation import Batch, run_batch

        for index in range(4):
            _write(os.path.join(self.estate, f"f{index}.md"), f"document {index}\n")
        engine = self._engine()
        batch = Batch("test_slices", (self.estate,), max_files=2, max_bytes=10 ** 9)
        manifest = run_batch(engine, batch, log=lambda _m: None)

        self.assertTrue(manifest["completed"])
        self.assertEqual(len(manifest["slices"]), 2, manifest["slices"])
        self.assertEqual(sum(s["files"] for s in manifest["slices"]), 4)
        self.assertEqual(sum(s["registered"] for s in manifest["slices"]), 4)
        self.assertEqual(sum(s["dup_hash"] for s in manifest["slices"]), 0)

    def test_rerun_is_idempotent(self):
        from Core.recomposition.estate_assimilation import Batch, run_batch

        _write(os.path.join(self.estate, "only.md"), "only once\n")
        engine = self._engine()
        batch = Batch("test_idem", (self.estate,), max_files=100, max_bytes=10 ** 9)

        first = run_batch(engine, batch, log=lambda _m: None)
        second = run_batch(engine, batch, log=lambda _m: None)

        self.assertEqual(first["registered_total"], 1)
        self.assertEqual(second["registered_total"], 0, second["slices"])
        self.assertTrue(second["completed"])
        self.assertEqual(len(engine._assimilation_store), 1)

    def test_resume_skips_completed_prefix(self):
        from Core.recomposition.estate_assimilation import Batch, run_batch

        for index in range(6):
            _write(os.path.join(self.estate, f"d{index}.md"), f"document {index}\n")
        engine = self._engine()
        batch = Batch("test_resume", (self.estate,), max_files=2, max_bytes=10 ** 9)

        first = run_batch(engine, batch, log=lambda _m: None)
        self.assertEqual(first["registered_total"], 6)
        cursor = first["slices"][-1]["to"]

        # A restart picks up after the last completed slice; the remaining
        # files are the ones added since, and nothing is re-registered.
        _write(os.path.join(self.estate, "d6.md"), "document 6\n")
        second = run_batch(engine, batch, start_cursor=cursor, log=lambda _m: None)

        self.assertEqual(second["resumed_from"], cursor)
        self.assertEqual(second["registered_total"], 1, second["slices"])
        self.assertEqual(len(engine._assimilation_store), 7)

    def test_forbidden_root_refuses_to_run(self):
        from Core.recomposition.estate_assimilation import FORBIDDEN_ROOTS, Batch, run_batch

        engine = self._engine()
        batch = Batch("test_forbidden", (FORBIDDEN_ROOTS[0],),
                      max_files=10, max_bytes=10 ** 9)
        with self.assertRaises(ValueError) as ctx:
            run_batch(engine, batch, log=lambda _m: None)
        self.assertIn("owner-excluded", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()