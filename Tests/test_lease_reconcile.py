"""Tests for S6 — unified lease reconcile view (Core.coordination.lease_reconcile)."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import driver_leases as dl
from Core.coordination import lease_reconcile as lr
from Core.coordination import scope_leases as sl
from Core.coordination.sqlite_store import ProjectBrainStore

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


class LeaseReconcileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()
        self.db = Path(self.tmp.name) / "store.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_surfaces_are_ok_and_authority_none(self):
        rep = lr.reconcile(self.es, now=T0)
        self.assertEqual(rep["schema"], "FU_LEASE_RECONCILE_V1")
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["unreconciled"], [])
        self.assertFalse(rep["store_leases"]["present"])
        self.assertEqual(rep["authority_effect"], "NONE")

    def test_stale_scope_and_driver_leases_are_reported_unreconciled(self):
        sl.acquire(self.es, actor="hermes:s1", path="core/x.py", ttl_s=30, now=T0)
        r = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                       ttl_s=30, now=T0)
        self.assertEqual(r["status"], "ACTIVE")
        rep = lr.reconcile(self.es, now=_at(31))
        self.assertFalse(rep["ok"])
        surfaces = [u["surface"] for u in rep["unreconciled"]]
        self.assertEqual(surfaces, ["driver_leases", "scope_leases"])
        self.assertEqual(len(rep["scope_leases"]["stale"]), 1)
        self.assertEqual(len(rep["driver_leases"]["stale"]), 1)
        st = lr.status(self.es, now=_at(31))
        self.assertFalse(st["ok"])
        self.assertEqual(len(st["unreconciled"]), 2)

    def test_store_lease_objects_are_counted_from_sqlite_store(self):
        store = ProjectBrainStore(self.db)
        store.initialize()
        store.upsert_object({"object_id": "LEASE:1", "object_type": "LEASE", "subject_id": "SUBJ:1",
                            "domain_id": "alpha", "privacy_class": "PROJECT_PRIVATE",
                            "epistemic_class": "OBSERVATION", "lease_status": "ACTIVE",
                            "lease_class": "WORK_ITEM", "task_id": "T1"})
        store.upsert_object({"object_id": "LEASE:2", "object_type": "LEASE", "subject_id": "SUBJ:1",
                            "domain_id": "alpha", "privacy_class": "PROJECT_PRIVATE",
                            "epistemic_class": "OBSERVATION", "lease_status": "RELEASED",
                            "lease_class": "WORK_ITEM", "task_id": "T1"})
        rep = lr.reconcile(self.es, store_db=self.db, now=T0)
        self.assertTrue(rep["store_leases"]["present"])
        self.assertEqual(rep["store_leases"]["counts"], {"ACTIVE": 1, "RELEASED": 1})
        self.assertEqual(rep["store_leases"]["object_ids"], ["LEASE:1", "LEASE:2"])
        self.assertTrue(rep["ok"])


if __name__ == "__main__":
    unittest.main()
