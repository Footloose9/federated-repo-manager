"""Tests for the deception pull loop (Core/recomposition/deception_pull.py) — R298.

No network: an injected runner returns synthetic event bytes. Covers: first changed pull
(snapshot rewrite, pin update, digests re-run, new_visitor alert), unchanged pull (no work, no
alert), activity alert on the same session, SSH failure and parse failure (snapshot untouched),
status honesty, append-only alerts, CLI actions and godmode/HUD wiring.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import deception as dc
from Core.recomposition import deception_pull as dp
from Core.recomposition import tessera as ts

REPO = Path(__file__).resolve().parents[1]


def _ev(host, ts_, sid="s1", reveals=None, leaks=None, theme=None, bytes_=100, status=200, path="/"):
    e = {"rid": f"r-{host}-{ts_}-{sid}", "fp": "06617c76", "ts": ts_, "sid": sid, "ip": "127.0.0.1",
         "ua": "trapman-sim/1", "method": "GET", "host": host, "path": path, "status": status,
         "bytes": bytes_, "auth": False}
    if reveals is not None:
        e["reveals"] = reveals
    if leaks is not None:
        e["leaks"] = leaks
    if theme is not None:
        e["theme"] = theme
    return e


S1 = [_ev("www", 1000, reveals=["api"]),
      _ev("api", 1200, reveals=["vault-a-01"]),
      _ev("vault-a-01", 1400, theme="cards", reveals=["vault-b-02"])]
S2 = S1 + [_ev("www", 5000, sid="s2", reveals=["api"]),
           _ev("api", 5200, sid="s2")]
S3 = S2 + [_ev("api", 5400, sid="s2", path="/v1/more")]


def _bytes(events):
    return "".join(json.dumps(e) + "\n" for e in events).encode("utf-8")


class FakeRunner:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def __call__(self, cmd, timeout=60):
        self.calls.append(cmd)
        return self.payload


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        es = self.root / "engine_state"
        es.mkdir()
        (es / dc.EVENTS_NAME).write_bytes(_bytes(S1))
        sha = hashlib.sha256((es / dc.EVENTS_NAME).read_bytes()).hexdigest()
        cfg = {"schema": "fu_estate_deception_config_v1", "pulled_utc": "2026-12-31T14:40:00Z",
               "host": "g2-witness", "phase": 1, "mode": "loopback-only",
               "trapman": {"commit": "f2c06ce", "version": "1.0.4", "license": "Apache-2.0"},
               "unit_sha256": "u" * 64, "env_sha256": "e" * 64,
               "env": {"TRAP_COMPACT": "1"},
               "events": {"sha256": sha, "lines": len(S1)}}
        (es / dc.CONFIG_NAME).write_text(json.dumps(cfg), encoding="utf-8")
        self.assertTrue(dc.run(self.root)["ok"])
        self.assertTrue(ts.run(self.root)["ok"])

    def tearDown(self):
        self.tmp.cleanup()


class Pull(Fixture):
    def test_new_visitor_pull_redigests_and_alerts(self):
        r = dp.pull(self.root, runner=FakeRunner((0, _bytes(S2), "")))
        self.assertTrue(r["ok"], r.get("stage"))
        self.assertTrue(r["changed"])
        self.assertEqual(r["sha256_before"], hashlib.sha256(_bytes(S1)).hexdigest())
        self.assertEqual(r["sha256_after"], hashlib.sha256(_bytes(S2)).hexdigest())
        self.assertEqual(r["lines"], len(S2))
        self.assertEqual((r["before"]["sessions"], r["after"]["sessions"]), (1, 2))
        self.assertEqual(r["after"]["requests"], 5)
        self.assertEqual(r["before"]["requests"], 3)
        self.assertEqual(r["alert"]["kind"], "new_visitor")
        self.assertEqual(r["alert"]["sessions_before"], 1)
        self.assertEqual(r["alert"]["sessions_after"], 2)
        self.assertEqual(r["alert"]["requests_delta"], 2)
        # snapshot + pin rewritten, digests current
        es = self.root / "engine_state"
        self.assertEqual((es / dc.EVENTS_NAME).read_bytes(), _bytes(S2))
        cfg = json.loads((es / dc.CONFIG_NAME).read_text(encoding="utf-8"))
        self.assertEqual(cfg["events"]["sha256"], r["sha256_after"])
        self.assertEqual(cfg["events"]["lines"], len(S2))
        self.assertEqual(cfg["pulled_utc"], r["ts_utc"])
        self.assertTrue(r["deception"]["ok"])
        self.assertTrue(r["tessera"]["ok"])
        self.assertEqual(r["tessera"]["obligations_passed"], 6)
        self.assertEqual(len(dp.alerts(self.root)), 1)

    def test_unchanged_pull_is_quiet(self):
        r = dp.pull(self.root, runner=FakeRunner((0, _bytes(S1), "")))
        self.assertTrue(r["ok"])
        self.assertFalse(r["changed"])
        self.assertIsNone(r["alert"])
        self.assertEqual(dp.alerts(self.root), [])
        self.assertEqual(r["before"]["sessions"], r["after"]["sessions"])

    def test_activity_on_same_session_alerts(self):
        dp.pull(self.root, runner=FakeRunner((0, _bytes(S2), "")))
        r = dp.pull(self.root, runner=FakeRunner((0, _bytes(S3), "")))
        self.assertTrue(r["ok"])
        self.assertTrue(r["changed"])
        self.assertEqual(r["alert"]["kind"], "visitor_activity")
        self.assertEqual(r["alert"]["sessions_before"], 2)
        self.assertEqual(r["alert"]["requests_delta"], 1)
        kinds = [a["kind"] for a in dp.alerts(self.root)]
        self.assertEqual(kinds, ["new_visitor", "visitor_activity"])

    def test_ssh_failure_reports_stage_and_leaves_snapshot(self):
        es = self.root / "engine_state"
        before = (es / dc.EVENTS_NAME).read_bytes()
        r = dp.pull(self.root, runner=FakeRunner((255, b"", "ssh: connect to host failed")))
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "ssh")
        self.assertIn("failed", r["error"])
        self.assertEqual((es / dc.EVENTS_NAME).read_bytes(), before)
        st = dp.status(self.root)
        self.assertFalse(st["ok"])
        self.assertEqual(st["stage"], "ssh")

    def test_parse_failure_keeps_snapshot(self):
        es = self.root / "engine_state"
        before = (es / dc.EVENTS_NAME).read_bytes()
        r = dp.pull(self.root, runner=FakeRunner((0, b"{not json}\n", "")))
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "parse")
        self.assertEqual((es / dc.EVENTS_NAME).read_bytes(), before)
        self.assertTrue(dc.status(self.root)["ok"])

    def test_runner_exception_is_handled(self):
        def boom(cmd, timeout=60):
            raise OSError("no ssh binary")
        r = dp.pull(self.root, runner=boom)
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "ssh")
        self.assertIn("OSError", r["error"])

    def test_status_absent_then_ok(self):
        self.assertFalse(dp.status(self.root)["present"])
        dp.pull(self.root, runner=FakeRunner((0, _bytes(S1), "")))
        st = dp.status(self.root)
        self.assertTrue(st["present"] and st["ok"] and st["snapshot_current"])
        self.assertEqual(st["sessions"], 1)
        self.assertEqual(st["requests"], 3)
        self.assertEqual(st["max_depth"], 3)
        self.assertEqual(st["alerts_total"], 0)

    def test_runner_receives_the_readonly_command(self):
        fr = FakeRunner((0, _bytes(S1), ""))
        dp.pull(self.root, runner=fr)
        self.assertEqual(fr.calls, [dp.REMOTE_CMD])
        self.assertIn("sudo -u trapman cat", dp.REMOTE_CMD)
        self.assertIn("/var/lib/trapman/data/events.jsonl", dp.REMOTE_CMD)


class Wiring(unittest.TestCase):
    def test_godmode_carries_the_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("deception_pull_current", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("deception_pull_current", godmode.GROUP)

    def test_cli_status_and_alerts(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["deception-pull", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), dp.ENGINE)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["deception-pull", "--action", "alerts"])
        self.assertEqual(rc, 0)
        self.assertIn("alerts", json.loads(buf.getvalue()))

    def test_hud_finding_and_block_exist(self):
        hud = (REPO / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def deception_pull_finding", hud)
        self.assertIn("deception_pull_finding()", hud)
        self.assertIn('"deception_pull": {', hud)
        self.assertIn("DECEPTION-PULL-UNREAD", hud)


if __name__ == "__main__":
    unittest.main()
