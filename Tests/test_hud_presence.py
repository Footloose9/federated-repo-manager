"""HUD owner-presence projection: read-only, fail-closed, matches the gate."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engine_state")
for _p in (ROOT, ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import estate_operating_hud as hud  # noqa: E402
import protected_effect_engine as pe  # noqa: E402


def _rec(**kw):
    base = {
        "present": True,
        "within_ttl": True,
        "strength": "triple_round_colocated",
        "grant_id": "PRESENCE_TEST_123",
        "age_s": 12,
        "ttl_s": 259200,
        "method": "windows_hello+phone_strongbox+pi5_ble",
        "verified_utc": "2026-12-29T00:00:00Z",
    }
    base.update(kw)
    return base


class HudPresenceTests(unittest.TestCase):
    def test_helper_maps_live_grant(self):
        with mock.patch.object(
            pe, "presence_gate",
            return_value=(True, "owner_presence_grant:triple_round_colocated", _rec()),
        ):
            v = hud._owner_presence_view()
        self.assertTrue(v["gate_ok"])
        self.assertEqual(v["grant_id"], "PRESENCE_TEST_123")
        self.assertEqual(v["age_s"], 12)
        self.assertEqual(v["ttl_s"], 259200)
        self.assertEqual(v["method"], "windows_hello+phone_strongbox+pi5_ble")
        self.assertEqual(v["verified_utc"], "2026-12-29T00:00:00Z")

    def test_helper_fails_closed_on_error(self):
        with mock.patch.object(pe, "presence_gate", side_effect=RuntimeError("boom")):
            v = hud._owner_presence_view()
        self.assertFalse(v["gate_ok"])
        self.assertTrue(v["reason"].startswith("owner_presence_unavailable:RuntimeError"))
        self.assertIsNone(v["grant_id"])

    def test_markdown_shows_present_grant(self):
        with mock.patch.object(
            pe, "presence_gate",
            return_value=(True, "owner_presence_grant:triple_round_colocated", _rec()),
        ):
            model = hud.build_model()
            md = hud.render_markdown(model)
        p = model["estate"]["owner_presence"]
        self.assertTrue(p["gate_ok"])
        self.assertEqual(p["grant_id"], "PRESENCE_TEST_123")
        self.assertIn("## Owner presence", md)
        self.assertIn("PRESENCE_TEST_123", md)
        self.assertIn("`ok`", md)

    def test_markdown_shows_denied_without_grant(self):
        with mock.patch.object(
            pe, "presence_gate",
            return_value=(False, "owner_presence_required:GRANT_EXPIRED", {}),
        ):
            model = hud.build_model()
            md = hud.render_markdown(model)
        p = model["estate"]["owner_presence"]
        self.assertFalse(p["gate_ok"])
        self.assertIsNone(p["grant_id"])
        self.assertIn("denied", md)
        self.assertIn("GRANT_EXPIRED", md)
        self.assertNotIn("PRESENCE_TEST_123", md)


if __name__ == "__main__":
    unittest.main()
