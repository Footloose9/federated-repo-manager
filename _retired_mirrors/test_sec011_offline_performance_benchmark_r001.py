from __future__ import annotations

import unittest

from sec011_offline_performance_benchmark_r001 import run


class OfflinePerformanceBenchmarkTests(unittest.TestCase):
    def test_bounded_offline_performance_and_resource_measurement(self):
        result = run(count=16, payload_size=128)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["verified_count"], 16)
        self.assertEqual(result["applied_count"], 16)
        self.assertFalse(result["network_used"])
        self.assertEqual(result["authority_effect"], "NONE")
        self.assertFalse(result["protected_store_mutation"])
        self.assertGreater(result["tracemalloc_peak_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
