from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import root_api_route_discovery_r001 as route


class ApiRouteDiscoveryTests(unittest.TestCase):
    def test_discover_returns_one_sanitized_existing_route(self):
        value = route.discover()
        self.assertEqual(value["route_id"], route.ROUTE_ID)
        self.assertEqual(value["source_status"], "MATCH")
        self.assertEqual(value["historical_probe_status"], "PASS_NO_KEY_EMITTED")
        self.assertIn("gpt-6.1-sol", value["historical_model_ids"])
        self.assertIn("gpt-6-astra", value["historical_model_ids"])
        self.assertFalse(value["dispatchable"])
        self.assertEqual(value["authority_effect"], "NONE")
        self.assertEqual(value["root_native_accepted"], False)

    def test_manifest_drift_fails_before_discovery(self):
        with patch.object(route, "_sha", return_value="0" * 64):
            with self.assertRaisesRegex(route.ApiRouteRefused, "API_ROUTE_MANIFEST_DRIFT"):
                route.discover()

    def test_executor_drift_fails_closed(self):
        calls = iter([route.MANIFEST_SHA256, "0" * 64])
        with patch.object(route, "_sha", side_effect=lambda _path: next(calls)):
            with self.assertRaisesRegex(route.ApiRouteRefused, "API_ROUTE_EXECUTOR_DRIFT"):
                route.discover()

    def test_ledger_drift_fails_closed(self):
        calls = iter([route.MANIFEST_SHA256, route.EXECUTOR_SHA256, "0" * 64])
        with patch.object(route, "_sha", side_effect=lambda _path: next(calls)):
            with self.assertRaisesRegex(route.ApiRouteRefused, "API_ROUTE_LEDGER_DRIFT"):
                route.discover()

    def test_probe_sanitizes_model_listing_without_authority(self):
        value = route.sanitize_models_probe({
            "status": "PASS",
            "model_ids": ["gpt-6.1-sol", "gpt-6-astra", "gpt-6.1-sol"],
            "raw_api_key_emitted": False,
        })
        self.assertEqual(value["model_ids"], ["gpt-6-astra", "gpt-6.1-sol"])
        self.assertFalse(value["api_key_emitted"])
        self.assertFalse(value["root_native_accepted"])

    def test_probe_secret_emission_refuses(self):
        with self.assertRaisesRegex(route.ApiRouteRefused, "API_ROUTE_PROBE_SECRET_EMITTED"):
            route.sanitize_models_probe({
                "status": "PASS", "model_ids": [], "raw_api_key_emitted": True,
            })

    def test_probe_malformed_status_refuses(self):
        with self.assertRaisesRegex(route.ApiRouteRefused, "API_ROUTE_PROBE_STATUS_INVALID"):
            route.sanitize_models_probe({"status": "COMPLETED", "model_ids": []})

    def test_discovery_does_not_create_files_or_accept_caller_path(self):
        before = {p.name for p in route.MANIFEST.parent.iterdir()}
        result = route.discover()
        after = {p.name for p in route.MANIFEST.parent.iterdir()}
        self.assertEqual(before, after)
        self.assertNotIn("caller_path", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
