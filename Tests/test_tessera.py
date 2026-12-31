"""Tests for the Tessera clue-category layer (Core/recomposition/tessera.py) — R295.

Synthetic event snapshots only (no Pi contact). Pins: the six obligations (each failing on its
own violation class), per-facet profiles, digest determinism, status honesty (absent / current /
drift after an event change / drift after a deception re-digest / tampered digest), the append-only
reversible adaptation ledger (propose -> apply -> revert and its invalid transitions), trace-gap
G17 (missing and drift predictions), and wiring: godmode criterion, CLI, HUD.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import deception as dc
from Core.recomposition import tessera as ts

REPO = Path(__file__).resolve().parents[1]


def _ev(host, path="/", ts_=1000, ip="127.0.0.1", sid="s1", method="GET", status=200, bytes_=100,
        auth=False, reveals=None, leaks=None, theme=None, ua="trapman-sim/1", params=None, **extra):
    e = {"rid": f"r-{host}-{ts_}", "fp": "06617c76", "ts": ts_, "sid": sid, "ip": ip, "ua": ua,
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


BASE = [
    _ev("www", "/", ts_=1000, reveals=["api"]),
    _ev("api", "/developers", ts_=1200, bytes_=400, reveals=["api", "vault-a-01"], leaks=["vault-a-01"]),
    _ev("vault-a-01", "/v1/x", ts_=1400, bytes_=500, theme="cards", reveals=["vault-b-02"]),
    _ev("vault-b-02", "/v1/y", ts_=1600, bytes_=300, theme="cards", reveals=["git-c-01"]),
]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.es = self.root / "engine_state"
        self.es.mkdir()
        self.ep = self.es / dc.EVENTS_NAME
        self.cp = self.es / dc.CONFIG_NAME
        self.write(BASE)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, events):
        self.ep.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        sha = hashlib.sha256(self.ep.read_bytes()).hexdigest()
        cfg = {"schema": "fu_estate_deception_config_v1", "pulled_utc": "2026-12-31T14:40:00Z",
               "host": "g2-witness", "phase": 1, "mode": "loopback-only",
               "trapman": {"commit": "f2c06ce", "version": "1.0.4", "license": "Apache-2.0"},
               "unit_sha256": "u" * 64, "env_sha256": "e" * 64,
               "env": {"TRAP_COMPACT": "1"}, "events": {"sha256": sha, "lines": len(events)}}
        self.cp.write_text(json.dumps(cfg), encoding="utf-8")

    def digest(self):
        d = dc.run(self.root)
        self.assertTrue(d["ok"], d.get("error"))
        return d

    def tessera(self):
        self.digest()
        return ts.run(self.root)


class Categories(Fixture):
    def test_run_passes_all_six_obligations(self):
        doc = self.tessera()
        self.assertTrue(doc["ok"], doc.get("stage"))
        self.assertEqual(doc["engine"], ts.ENGINE)
        self.assertEqual(doc["schema"], ts.SCHEMA)
        self.assertEqual(doc["obligations_total"], 6)
        self.assertEqual(doc["obligations_passed"], 6)
        self.assertTrue(doc["obligations_ok"])
        self.assertEqual([o["id"] for o in doc["obligations"]], list(ts.OBLIGATIONS))
        self.assertEqual(ts.body_digest(doc), doc["digest"])

    def test_clue_category_counts(self):
        doc = self.tessera()
        cc = doc["clue_category"]
        self.assertEqual(cc["root"], "www")
        self.assertEqual(cc["objects_observed"], 4)      # www, api, vault-a-01, vault-b-02
        self.assertEqual(cc["objects_in_closure"], 5)    # + git-c-01
        # www->api; api->api (self); api->vault-a-01 (reveal + leak); vault-a-01->vault-b-02; vault-b-02->git-c-01
        self.assertEqual(cc["morphisms"], 6)
        self.assertEqual(cc["morphisms_by_predicate"], {"reveals": 5, "leaks": 1})
        self.assertEqual(cc["self_loops"], 1)
        self.assertEqual(cc["predicate_vocabulary"], ["reveals", "leaks"])
        self.assertEqual(cc["host_kinds"], {"api": 1, "git": 1, "vault": 2, "www": 1})

    def test_per_facet_profile(self):
        doc = self.tessera()
        f = doc["facets"]
        self.assertEqual(set(f), {"cards", "unthemed"})
        self.assertEqual(f["cards"], {"requests": 2, "bytes": 800, "hosts": 2, "depth_min": 2, "depth_max": 3})
        self.assertEqual(f["unthemed"], {"requests": 2, "bytes": 500, "hosts": 2, "depth_min": 0, "depth_max": 1})

    def test_deterministic_digest_across_runs(self):
        a = self.tessera()
        b = ts.run(self.root)
        self.assertEqual(a["digest"], b["digest"])
        self.assertEqual(a["clue_category"], b["clue_category"])


class ObligationViolations(Fixture):
    def _failed(self, events):
        self.write(events)
        dc.run(self.root)  # tidy digest; obligation violations may also fail deception invariants
        doc = ts.run(self.root)
        return doc, [o["id"] for o in doc["obligations"] if not o["ok"]]

    def test_t1_visit_without_reveal(self):
        doc, bad = self._failed([_ev("www", ts_=1000), _ev("api", ts_=1200)])
        self.assertIn("T1_reveal_before_visit", bad)

    def test_t2_leak_not_in_reveals(self):
        doc, bad = self._failed([_ev("www", ts_=1000, reveals=["api"]),
                                 _ev("api", ts_=1200, leaks=["hidden-host-01"])])
        self.assertIn("T2_leak_is_also_revealed", bad)

    def test_t3_host_with_two_themes(self):
        doc, bad = self._failed([_ev("www", ts_=1000, reveals=["api"]),
                                 _ev("api", ts_=1200, theme="cards"),
                                 _ev("api", ts_=1300, theme="mail")])
        self.assertIn("T3_single_facet_per_host", bad)

    def test_t4_bad_target_label(self):
        doc, bad = self._failed([_ev("www", ts_=1000, reveals=["api"]),
                                 _ev("api", ts_=1200, reveals=["Not A Host"])])
        self.assertIn("T4_target_grammar", bad)

    def test_t5_root_revealed_as_target(self):
        doc, bad = self._failed([_ev("www", ts_=1000, reveals=["www"])])
        self.assertIn("T5_root_first", bad)

    def test_t6_revealed_only_by_self_at_first_sight(self):
        doc, bad = self._failed([_ev("www", ts_=1000), _ev("api", ts_=1200, reveals=["api"])])
        self.assertIn("T6_revealed_by_observed", bad)
        self.assertNotIn("T1_reveal_before_visit", bad)  # T1 allows same-index; T6 is the stricter one


class Honesty(Fixture):
    def test_status_absent_then_ok(self):
        self.assertFalse(ts.status(self.root)["present"])
        self.tessera()
        st = ts.status(self.root)
        self.assertTrue(st["present"] and st["ok"] and st["current"])
        self.assertTrue(st["digest_recomputed"] and st["events_current"] and st["deception_current"])
        self.assertEqual(st["objects_observed"], 4)
        self.assertEqual(st["self_loops"], 1)
        self.assertEqual(st["adaptation"]["rules"], 0)

    def test_event_change_gives_tessera_drift_and_g17(self):
        self.tessera()
        from Core.recomposition import trace_gap
        self.assertEqual([g for g in trace_gap.detect(self.root) if g.get("id") == "G17"], [])
        self.write(BASE + [_ev("vault-b-02", ts_=1800, theme="cards")])
        st = ts.status(self.root)
        self.assertTrue(st["present"])
        self.assertFalse(st["events_current"])
        self.assertFalse(st["current"])
        self.assertFalse(st["ok"])
        gaps = [g for g in trace_gap.detect(self.root) if g.get("id") == "G17"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["kind"], "tessera_drift")
        self.assertEqual(gaps[0]["predicted_criterion"], "tessera_clue_category_proven")

    def test_deception_redigest_gives_drift(self):
        self.tessera()
        cfg = json.loads(self.cp.read_text(encoding="utf-8"))
        cfg["pulled_utc"] = "2026-12-31T14:41:00Z"
        self.cp.write_text(json.dumps(cfg), encoding="utf-8")
        self.assertTrue(dc.run(self.root)["ok"])
        st = ts.status(self.root)
        self.assertFalse(st["deception_current"])
        self.assertFalse(st["current"])

    def test_tampered_digest_detected(self):
        self.tessera()
        p = self.es / ts.OUT_NAME
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["clue_category"]["morphisms"] = 999
        p.write_text(json.dumps(doc), encoding="utf-8")
        st = ts.status(self.root)
        self.assertFalse(st["digest_recomputed"])
        self.assertFalse(st["current"])

    def test_g17_snapshot_missing(self):
        self.digest()
        from Core.recomposition import trace_gap
        gaps = [g for g in trace_gap.detect(self.root) if g.get("id") == "G17"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["kind"], "snapshot_missing")

    def test_run_without_deception_digest(self):
        doc = ts.run(self.root)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["stage"], "deception")


class AdaptationLedger(Fixture):
    def test_propose_apply_revert_lifecycle(self):
        r1 = ts.propose(self.root, {"facet": "payroll", "lead": "fresh"}, scope="facet:payroll",
                        rationale="test rule", provenance={"digest": "x"})
        self.assertTrue(r1["id"].startswith("trule-"))
        cur = ts.rules(self.root)
        self.assertEqual(cur[r1["id"]]["state"], "proposed")
        ts.apply(self.root, r1["id"])
        self.assertEqual(ts.rules(self.root)[r1["id"]]["state"], "applied")
        self.assertTrue(ts.rules(self.root)[r1["id"]]["applied_utc"])
        ts.revert(self.root, r1["id"], reason="drifted")
        cur = ts.rules(self.root)[r1["id"]]
        self.assertEqual(cur["state"], "reverted")
        self.assertEqual(cur["revert_reason"], "drifted")
        a = ts.adaptation(self.root)
        self.assertEqual((a["rules"], a["applied"], a["reverted"], a["proposed"]), (1, 0, 1, 0))
        self.assertEqual(a["rows"], 3)  # append-only: propose + apply + revert

    def test_invalid_transitions_raise(self):
        r = ts.propose(self.root, {"facet": "cards"}, rationale="r")
        ts.apply(self.root, r["id"])
        with self.assertRaises(ValueError):
            ts.apply(self.root, r["id"])          # cannot apply twice
        ts.revert(self.root, r["id"], reason="x")
        with self.assertRaises(ValueError):
            ts.revert(self.root, r["id"])         # cannot revert twice
        with self.assertRaises(KeyError):
            ts.apply(self.root, "trule-nope")
        with self.assertRaises(ValueError):
            ts.propose(self.root, {"facet": "cards"}, rationale="   ")   # rationale required
        with self.assertRaises(ValueError):
            ts.propose(self.root, {}, rationale="empty rule")

    def test_ledger_is_append_only_and_ids_unique(self):
        r1 = ts.propose(self.root, {"facet": "cards"}, rationale="first")
        r2 = ts.propose(self.root, {"facet": "cards"}, rationale="second")
        self.assertNotEqual(r1["id"], r2["id"])
        p = self.es / ts.ADAPT_NAME
        lines = p.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        ts.apply(self.root, r1["id"])
        self.assertEqual(len(p.read_text(encoding="utf-8").splitlines()), 3)

    def test_status_reports_adaptation(self):
        self.tessera()
        r = ts.propose(self.root, {"facet": "mail"}, scope="facet:mail", rationale="x")
        ts.apply(self.root, r["id"])
        st = ts.status(self.root)
        self.assertEqual(st["adaptation"], {"present": True, "rules": 1, "proposed": 0, "applied": 1, "reverted": 0})


class Wiring(unittest.TestCase):
    def test_module_contract(self):
        self.assertEqual(ts.ENGINE, "TESSERA_CLUE_CATEGORY_R001")
        self.assertEqual(ts.SCHEMA, "fu_tessera_v1")
        self.assertEqual(ts.PREDICATES, ("reveals", "leaks"))
        self.assertEqual(len(ts.OBLIGATIONS), 6)

    def test_godmode_carries_the_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("tessera_clue_category_proven", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("tessera_clue_category_proven", godmode.GROUP)

    def test_trace_gap_carries_g17(self):
        from Core.recomposition import trace_gap
        rules = {r[0]: r for r in trace_gap.RULES}
        self.assertEqual(rules["G17"], ("G17", "engine_state/estate_deception.json",
                                        "engine_state/tessera.json", "Core.recomposition.tessera",
                                        "tessera_clue_category_proven"))

    def test_cli_exposes_tessera_status(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["tessera", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), ts.ENGINE)

    def test_hud_finding_and_block_exist(self):
        hud = (REPO / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def tessera_finding", hud)
        self.assertIn("tessera_finding()", hud)
        self.assertIn('"tessera": {', hud)
        self.assertIn("TESSERA-UNPROVEN", hud)


if __name__ == "__main__":
    unittest.main()
