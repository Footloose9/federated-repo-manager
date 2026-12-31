import unittest

from Core.coordination.worker_capacity import evaluate_worker_capacity


class WorkerCapacityTests(unittest.TestCase):
    def profile(self, **overrides):
        value = {
            "worker_id": "PB_WORKER:TEST:001",
            "max_active_batons": 2,
            "max_mutating_batons": 1,
        }
        value.update(overrides)
        return value

    def baton(self, work_id, mutation_class="READ_ONLY"):
        return {
            "worker_id": "PB_WORKER:TEST:001",
            "work_id": work_id,
            "lease_id": "LEASE:" + work_id,
            "state": "ACTIVE",
            "mutation_class": mutation_class,
        }

    def test_empty_worker_has_capacity(self):
        out = evaluate_worker_capacity(
            self.profile(),
            active_batons=[],
            requested_mutation_class="MUTATING",
        )
        self.assertEqual(out["status"], "CAPACITY_AVAILABLE")
        self.assertTrue(out["capacity_available"])

    def test_active_limit_blocks_second_baton(self):
        out = evaluate_worker_capacity(
            self.profile(max_active_batons=1),
            active_batons=[self.baton("W1")],
            requested_mutation_class="READ_ONLY",
        )
        self.assertEqual(out["status"], "CAPACITY_FULL")

    def test_mutating_limit_blocks_second_mutating_baton(self):
        out = evaluate_worker_capacity(
            self.profile(),
            active_batons=[self.baton("W1", "MUTATING")],
            requested_mutation_class="MUTATING",
        )
        self.assertEqual(out["status"], "CAPACITY_FULL")
        self.assertEqual(out["active_mutating_baton_count"], 1)

    def test_read_only_can_use_remaining_slot(self):
        out = evaluate_worker_capacity(
            self.profile(),
            active_batons=[self.baton("W1", "MUTATING")],
            requested_mutation_class="READ_ONLY",
        )
        self.assertEqual(out["status"], "CAPACITY_AVAILABLE")

    def test_unknown_active_mutation_class_fails_closed(self):
        row = self.baton("W1")
        row["mutation_class"] = "UNKNOWN"
        out = evaluate_worker_capacity(
            self.profile(),
            active_batons=[row],
            requested_mutation_class="READ_ONLY",
        )
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "ACTIVE_BATON_MUTATION_CLASS_INVALID")

    def test_other_worker_batons_do_not_consume_capacity(self):
        row = self.baton("W1")
        row["worker_id"] = "PB_WORKER:OTHER:001"
        out = evaluate_worker_capacity(
            self.profile(),
            active_batons=[row],
            requested_mutation_class="MUTATING",
        )
        self.assertEqual(out["status"], "CAPACITY_AVAILABLE")


if __name__ == "__main__":
    unittest.main()
