"""Tests for the estate deception digest (Core/recomposition/deception.py) — R294.

Synthetic event snapshots and pins only (no Pi contact). Pins: the clue graph (BFS closure,
depth, frontier), waste accounting, the nine invariants catching each class of violation,
pin matching, status honesty (absent/current/drift/tamper), digest determinism, error stages,
and wiring: godmode criterion, trace-gap G16 (missing and drift predictions), CLI.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import deception as dc

REPO = Path(__file__).resolve().parents[1]


def _ev(host, path="/", ts=1000, ip="127.0.0.1", sid="s1", method="GET", status=200, bytes_=100,
        auth=False, reveals=None, leaks=None, theme=None, ua="trapman-sim/1", params=None, **extra):
    e = {"rid": f"r-{host}-{ts}", "fp": "06617c76", "ts": ts, "sid": sid, "ip": ip, "ua": ua,
         "method": method, "host": host, "path": path, "status": status, "bytes": bytes_, "auth": auth}
    if reveals is not None:
        e["reveals"] = reveals
    if leaks is not None:
        e["leaks"] = leaks
    if theme is not None:
        e["theme"] = theme
    if params is not None:
        e["params"] = params
    e.update(extra)
    return e


EVENTS = [
    _ev("www", "/", ts=1000, reveals=["api"]),
    _ev("api", "/developers", ts=1200, bytes_=400, reveals=["api", "vault-a-01"], params=["owner_id"]),
    _ev("api", "/v1/documents", ts=1400, bytes_=300, auth=True, theme="cards", leaks=["vault-a-01"]),
    _ev("vault-a-01", "/v1/x", ts=1700, bytes_=500, auth=True, theme="cards", reveals=["vault-b-02"]),
    _ev("vault-a-01", "/v1/y", ts=1900, bytes_=200, status=423, theme="cards", reveals=["git-c-01"]),
]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.es = self.root / "engine_state"
        self.es.mkdir()
        self.ep = self.es / dc.EVENTS_NAME
        self.cp = self.es / dc.CONFIG_NAME
        self._write_events(EVENTS)
        self._write_cfg()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_events(self, events):
        text = "".join(json.dumps(e) + "\n" for e in events)
        self.ep.write_text(text, encoding="utf-8")
        return hashlib.sha256(self.ep.read_bytes()).hexdigest()

    def _write_cfg(self, sha=None, extra=None):
        sha = sha if sha is not None else hashlib.sha256(self.ep.read_bytes()).hexdigest()
        cfg = {"schema": "fu_estate_deception_config_v1", "pulled_utc": "2026-12-31T14:40:00Z",
               "host": "g2-witness", "phase": 1, "mode": "loopback-only",
               "trapman": {"commit": "f2c06ce", "version": "1.0.4", "license": "Apache-2.0"},
               "unit_sha256": "u" * 64, "env_sha256": "e" * 64,
               "env": {"TRAP_COMPACT": "1", "TRAP_HOST": "127.0.0.1"},
               "events": {"file": "engine_state/" + dc.EVENTS_NAME, "sha256": sha, "lines": 5}}
        if extra:
            cfg.update(extra)
        self.cp.write_text(json.dumps(cfg), encoding="utf-8")


class Digest(Fixture):
    def test_run_digest_basics(self):
        doc = dc.run(self.root)
        self.assertTrue(doc["ok"], doc.get("error"))
        self.assertEqual(doc["engine"], dc.ENGINE)
        self.assertEqual(doc["schema"], dc.SCHEMA)
        self.assertEqual(doc["engagement"]["requests"], 5)
        self.assertEqual(doc["engagement"]["sessions"], 1)
        self.assertEqual(doc["engagement"]["ips"], ["127.0.0.1"])
        self.assertEqual(doc["source"]["pin_match"], True)
        self.assertEqual(doc["source"]["host"], "g2-witness")
        self.assertEqual(doc["themes"], {"unthemed": 2, "cards": 3})
        self.assertEqual(doc["status_counts"], {"200": 4, "423": 1})
        self.assertEqual(doc["methods"], {"GET": 5})
        self.assertEqual(doc["auth_true"], 2)
        self.assertEqual(doc["response"]["bytes_total"], 1500)
        self.assertEqual(doc["waste"]["est_tokens_read"], round(1500 * dc.TOKENS_PER_BYTE))
        self.assertEqual(doc["waste"]["est_cost_usd"], [0.0004, 0.0019])
        self.assertEqual(doc["invariants_passed"], len(doc["invariants"]))
        self.assertTrue(doc["invariants_ok"])
        self.assertEqual(len(doc["invariants"]), 9)
        self.assertEqual(dc.body_digest(doc), doc["digest"])

    def test_clue_graph_closure_depth_frontier(self):
        doc = dc.run(self.root)
        cg = doc["clue_graph"]
        self.assertEqual(cg["root"], "www")
        self.assertEqual(cg["edges"], 5)          # www->api, api->api (self), api->vault-a-01, vault-a-01->vault-b-02, vault-a-01->git-c-01
        self.assertEqual(cg["reveal_entries"], 5)
        self.assertEqual(cg["leak_entries"], 1)   # api -> vault-a-01
        self.assertEqual(cg["hosts_in_closure"], 5)  # www(0), api(1), vault-a-01(2), vault-b-02 + git-c-01(3)
        self.assertEqual(cg["max_depth"], 3)
        self.assertEqual(cg["observed_hosts"], 3)  # www, api, vault-a-01
        self.assertEqual(cg["frontier_hosts"], 2)  # vault-b-02, git-c-01 never observed
        self.assertEqual(cg["observed_outside_closure"], 0)
        self.assertEqual(cg["depth_histogram"], {"0": 1, "1": 1, "2": 1, "3": 2})

    def test_digest_is_stable_across_runs(self):
        a = dc.run(self.root)
        b = dc.run(self.root)
        self.assertEqual(a["digest"], b["digest"])
        self.assertEqual(a["clue_graph"], b["clue_graph"])

    def test_status_ok_and_then_not_present(self):
        self.assertFalse(dc.status(self.root)["present"])
        dc.run(self.root)
        st = dc.status(self.root)
        self.assertTrue(st["ok"] and st["current"] and st["digest_recomputed"])
        self.assertEqual(st["requests"], 5)
        self.assertEqual(st["max_depth"], 3)
        (self.es / dc.OUT_NAME).unlink()
        self.assertFalse(dc.status(self.root)["present"])


class Honesty(Fixture):
    def test_events_change_makes_digest_not_current_and_g16_predicts_drift(self):
        dc.run(self.root)
        from Core.recomposition import trace_gap
        gaps = [g for g in trace_gap.detect(self.root) if g.get("id") == "G16"]
        self.assertEqual(gaps, [])
        self._write_events(EVENTS + [_ev("api", "/more", ts=2100)])
        st = dc.status(self.root)
        self.assertTrue(st["present"])
        self.assertFalse(st["current"])
        self.assertFalse(st["ok"])
        self.assertTrue(st["events_current"] is False)
        gaps = [g for g in trace_gap.detect(self.root) if g.get("id") == "G16"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["kind"], "estate_deception_drift")
        self.assertEqual(gaps[0]["predicted_criterion"], "estate_deception_digested")
        self.assertEqual(gaps[0]["predicted_effect"].split(":")[0], "estate_deception_digested must be non-PASS")

    def test_config_change_makes_digest_not_current(self):
        dc.run(self.root)
        self._write_cfg(extra={"note": "re-pinned"})
        st = dc.status(self.root)
        self.assertFalse(st["config_current"])
        self.assertFalse(st["current"])

    def test_tampered_digest_is_detected(self):
        dc.run(self.root)
        p = self.es / dc.OUT_NAME
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["engagement"]["requests"] = 999
        p.write_text(json.dumps(doc), encoding="utf-8")
        st = dc.status(self.root)
        self.assertFalse(st["digest_recomputed"])
        self.assertFalse(st["current"])
        self.assertFalse(st["ok"])

    def test_g16_missing_snapshot(self):
        from Core.recomposition import trace_gap
        gaps = [g for g in trace_gap.detect(self.root) if g.get("id") == "G16"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["kind"], "snapshot_missing")

    def test_pin_mismatch_is_not_ok(self):
        self._write_cfg(sha="0" * 64)
        doc = dc.run(self.root)
        self.assertFalse(doc["source"]["pin_match"])
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "pin")

    def test_error_stages(self):
        self.ep.unlink()
        doc = dc.run(self.root)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "events")
        self._write_events(EVENTS)
        self.cp.unlink()
        doc = dc.run(self.root)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "config")
        self._write_cfg()
        self.ep.write_text("{not json}\n", encoding="utf-8")
        doc = dc.run(self.root)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "events")
        self.assertIn("line 1", doc["error"])


class Invariants(Fixture):
    def _failed(self, events):
        self._write_events(events)
        self._write_cfg()
        doc = dc.run(self.root)
        self.assertFalse(doc["ok"])
        return doc, [x["id"] for x in doc["invariants"] if not x["ok"]]

    def test_unknown_key_breaks_schema(self):
        doc, bad = self._failed([_ev("www", ts=1000, extra_secret="x")])
        self.assertIn("I1_schema", bad)
        self.assertEqual(doc["stage"], "invariants")

    def test_non_loopback_address_breaks_loopback(self):
        doc, bad = self._failed([_ev("www", ts=1000, ip="192.168.40.9")])
        self.assertIn("I2_loopback", bad)

    def test_bad_host_label_and_clue_target(self):
        doc, bad = self._failed([_ev("www.evil.test", ts=1000), _ev("www", ts=1100, reveals=["Bad Host"])])
        self.assertIn("I3_host_labels", bad)

    def test_time_not_monotonic(self):
        doc, bad = self._failed([_ev("www", ts=2000), _ev("api", ts=1000)])
        self.assertIn("I4_time_monotonic", bad)
        self.assertIn("I8_clue_closure", bad)  # api was never revealed

    def test_response_over_cap(self):
        doc, bad = self._failed([_ev("www", ts=1000, bytes_=dc.MAX_RESPONSE_BYTES + 1)])
        self.assertIn("I5_response_bounded", bad)

    def test_missing_session_fields(self):
        e = _ev("www", ts=1000)
        e["sid"] = ""
        doc, bad = self._failed([e])
        self.assertIn("I6_session_fields", bad)

    def test_unknown_method(self):
        doc, bad = self._failed([_ev("www", ts=1000, method="BREW")])
        self.assertIn("I7_methods_known", bad)

    def test_param_value_and_url_like_target(self):
        doc, bad = self._failed([_ev("www", ts=1000, params=["a=b"], leaks=["http://x/y"])])
        self.assertIn("I9_names_only", bad)
        self.assertIn("I3_host_labels", bad)


class Wiring(unittest.TestCase):
    def test_module_contract(self):
        self.assertEqual(dc.ENGINE, "ESTATE_DECEPTION_DIGEST_R001")
        self.assertEqual(dc.SCHEMA, "fu_estate_deception_v1")
        self.assertEqual(dc.OUT_NAME, "estate_deception.json")
        self.assertIn("host", dc.ALLOWED_KEYS)
        self.assertEqual(dc.MAX_RESPONSE_BYTES, 65536)
        self.assertEqual(dc.LOOPBACK, "127.0.0.1")

    def test_godmode_carries_the_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("estate_deception_digested", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("estate_deception_digested", godmode.GROUP)

    def test_trace_gap_carries_g16(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertIn("G16", rules)
        self.assertEqual(rules["G16"], ("G16", "engine_state/estate_deception_events.jsonl",
                                        "engine_state/estate_deception.json",
                                        "Core.recomposition.deception", "estate_deception_digested"))

    def test_cli_exposes_deception_status(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["deception", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), dc.ENGINE)

    def test_hud_finding_and_block_exist(self):
        hud = (REPO / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def deception_finding", hud)
        self.assertIn("deception_finding()", hud)
        self.assertIn('"deception": {', hud)
        self.assertIn("ESTATE-DECEPTION-UNDIGESTED", hud)


if __name__ == "__main__":
    unittest.main()
