"""Tests for the deception-first ingress cloak (Core/recomposition/cloak.py + Scripts/deception_cloak.py) — R296.

Covers the admission store and adjudication matrix (issue / allow / deceive reasons), the
ledger guarantees (no credential, no query string), the in-process selftest, and the runnable
edge proxy end-to-end against in-process fake maze and backend servers (no Pi, no Trapman).
"""
import http.client
import http.server
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from Core.recomposition import cloak as ck

ROOT = Path(__file__).resolve().parents[1]


def _load_proxy():
    spec = importlib.util.spec_from_file_location("deception_cloak_mod", ROOT / "Scripts" / "deception_cloak.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "engine_state").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_issue_stores_hash_only(self):
        a = ck.issue(self.root, label="laptop", scope="ingress:laptop", ttl_s=600)
        self.assertTrue(a["id"].startswith("adm-"))
        self.assertGreaterEqual(len(a["token"]), 24)
        raw = (self.root / "engine_state" / ck.ADM_NAME).read_text(encoding="utf-8")
        self.assertNotIn(a["token"], raw)
        self.assertIn(a["token_fp"], raw)
        st = ck.load_admissions(self.root)
        self.assertTrue(ck._valid_store(st))
        self.assertEqual(st["admissions"][0]["scope"], "ingress:laptop")
        self.assertFalse(st["admissions"][0]["revoked"])

    def test_issue_validation(self):
        for kwargs in ({"label": ""}, {"scope": ""}, {"ttl_s": 0}, {"ttl_s": -5}):
            with self.assertRaises(ValueError):
                ck.issue(self.root, **kwargs)

    def test_revoke_and_unknown(self):
        a = ck.issue(self.root, label="x", scope="ingress:a", ttl_s=60)
        r = ck.revoke(self.root, a["id"])
        self.assertTrue(r["revoked"])
        r2 = ck.revoke(self.root, a["id"])
        self.assertTrue(r2.get("already_revoked"))
        with self.assertRaises(KeyError):
            ck.revoke(self.root, "adm-nope")


class Adjudicate(Store):
    def test_no_credential_deceives(self):
        d = ck.adjudicate(self.root, {}, ingress="ingress:a")
        self.assertEqual((d["decision"], d["reason"]), ("deceive", "no_credential"))

    def test_unknown_token_deceives_with_fingerprint(self):
        tok = "not-a-real-token"
        d = ck.adjudicate(self.root, {"Authorization": "Bearer " + tok}, ingress="ingress:a")
        self.assertEqual((d["decision"], d["reason"]), ("deceive", "unknown_token"))
        self.assertEqual(d["token_fp"], ck._sha(tok)[:12])
        self.assertNotIn(tok, json.dumps(d))

    def test_valid_token_allows_both_header_forms(self):
        a = ck.issue(self.root, label="l", scope="ingress:a", ttl_s=600)
        d1 = ck.adjudicate(self.root, {"Authorization": "Bearer " + a["token"]}, ingress="ingress:a")
        d2 = ck.adjudicate(self.root, {"x-fu-admission": a["token"]}, ingress="ingress:a")
        d3 = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:a")
        for d in (d1, d2, d3):
            self.assertEqual((d["decision"], d["reason"]), ("allow", "admission_valid"))
            self.assertEqual(d["admission_id"], a["id"])
            self.assertEqual(d["token_fp"], a["token_fp"])

    def test_scope_mismatch_deceives(self):
        a = ck.issue(self.root, label="l", scope="ingress:a", ttl_s=600)
        d = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:other")
        self.assertEqual((d["decision"], d["reason"]), ("deceive", "scope_mismatch"))
        self.assertEqual(d["admission_id"], a["id"])

    def test_wildcard_scope_allows_any_ingress(self):
        a = ck.issue(self.root, label="owner", scope="*", ttl_s=600)
        d = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:whatever")
        self.assertEqual(d["decision"], "allow")

    def test_expired_deceives(self):
        a = ck.issue(self.root, label="l", scope="ingress:a", ttl_s=10)
        d = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:a", now=time.time() + 60)
        self.assertEqual((d["decision"], d["reason"]), ("deceive", "expired"))

    def test_revoked_deceives(self):
        a = ck.issue(self.root, label="l", scope="ingress:a", ttl_s=600)
        ck.revoke(self.root, a["id"])
        d = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:a")
        self.assertEqual((d["decision"], d["reason"]), ("deceive", "revoked"))

    def test_unreadable_store_deceives(self):
        (self.root / "engine_state" / ck.ADM_NAME).write_text("{broken", encoding="utf-8")
        d = ck.adjudicate(self.root, {"X-FU-Admission": "whatever"}, ingress="ingress:a")
        self.assertEqual(d["decision"], "deceive")
        self.assertEqual(d["reason"], "store_invalid")


class Ledger(Store):
    def test_record_strips_query_and_keeps_no_token(self):
        a = ck.issue(self.root, label="l", scope="ingress:a", ttl_s=600)
        d = ck.adjudicate(self.root, {"X-FU-Admission": a["token"]}, ingress="ingress:a")
        row = ck.record(self.root, d, ingress="ingress:a", method="GET", host="x.test",
                        path="/p?secret=1&b=2", client="10.0.0.9")
        self.assertEqual(row["path"], "/p")
        self.assertEqual(row["decision"], "allow")
        self.assertEqual(row["admission_id"], a["id"])
        raw = (self.root / "engine_state" / ck.LEDGER_NAME).read_text(encoding="utf-8")
        self.assertNotIn(a["token"], raw)
        self.assertNotIn("secret", raw)

    def test_record_rejects_bad_decision(self):
        with self.assertRaises(ValueError):
            ck.record(self.root, {"decision": "maybe", "reason": "no_credential"})
        with self.assertRaises(ValueError):
            ck.record(self.root, {"decision": "allow", "reason": "no_credential"})

    def test_ledger_rows_roundtrip(self):
        d = {"decision": "deceive", "reason": "no_credential", "admission_id": None, "token_fp": None}
        ck.record(self.root, d, ingress="ingress:a", method="GET", host="h", path="/", client="c")
        ck.record(self.root, d, ingress="ingress:a", method="POST", host="h", path="/x", client="c")
        rows = ck.ledger_rows(self.root)
        self.assertEqual([r["method"] for r in rows], ["GET", "POST"])


class SelftestAndStatus(Store):
    def test_selftest_passes_and_status_ok(self):
        res = ck.selftest(self.root)
        self.assertTrue(res["ok"])
        self.assertEqual(res["checks"], res["passed"])
        self.assertGreaterEqual(res["checks"], 10)
        self.assertTrue((self.root / "engine_state" / ck.SELFTEST_NAME).is_file())
        st = ck.status(self.root)
        self.assertTrue(st["ok"])
        self.assertEqual(st["default_decision"], "deceive")
        self.assertTrue(st["selftest"]["ok"])
        self.assertEqual(st["admissions"]["total"], 0)

    def test_status_without_selftest_not_ok(self):
        st = ck.status(self.root)
        self.assertFalse(st["present"])
        self.assertFalse(st["ok"])

    def test_status_counts_admissions(self):
        ck.issue(self.root, label="live", scope="ingress:a", ttl_s=600)
        a = ck.issue(self.root, label="rev", scope="ingress:a", ttl_s=600)
        ck.revoke(self.root, a["id"])
        ck.selftest(self.root)
        st = ck.status(self.root)
        self.assertEqual((st["admissions"]["active"], st["admissions"]["revoked"], st["admissions"]["total"]),
                         (1, 1, 2))
        self.assertTrue(st["ok"])


class _Recorder(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _h(self):
        srv = self.server
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        srv.seen.append({"method": self.command, "path": self.path, "host": self.headers.get("Host"),
                         "authorization": self.headers.get("Authorization"),
                         "admission": self.headers.get("X-FU-Admission"),
                         "xff": self.headers.get("X-Forwarded-For"), "body": body.decode("utf-8", "replace")})
        out = srv.kind.encode() if isinstance(srv.kind, str) else srv.kind
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if srv.kind == "MAZE" else "text/plain")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PROPFIND = do_TRACE = do_PATCH = _h


class Proxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        (cls.root / "engine_state").mkdir()
        cls.maze = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
        cls.maze.kind = "<html>Tarnwick maze</html>"
        cls.maze.seen = []
        cls.backend = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
        cls.backend.kind = "REAL BACKEND"
        cls.backend.seen = []
        for s in (cls.maze, cls.backend):
            s.daemon_threads = True
            threading.Thread(target=s.serve_forever, daemon=True).start()
        mod = _load_proxy()
        cls.proxy = mod.make_server(("127.0.0.1", 0), ("127.0.0.1", cls.maze.server_address[1]), "tarnwick.test",
                                    ("127.0.0.1", cls.backend.server_address[1]), "ingress:demo", str(cls.root))
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()
        cls.port = cls.proxy.server_address[1]
        cls.good = ck.issue(cls.root, label="good", scope="ingress:demo", ttl_s=3600)
        cls.wrong = ck.issue(cls.root, label="wrong", scope="ingress:other", ttl_s=3600)
        cls.rev = ck.issue(cls.root, label="rev", scope="ingress:demo", ttl_s=3600)
        ck.revoke(cls.root, cls.rev["id"])
        cls.exp = ck.issue(cls.root, label="exp", scope="ingress:demo", ttl_s=1)
        time.sleep(1.1)

    @classmethod
    def tearDownClass(cls):
        for s in (cls.proxy, cls.maze, cls.backend):
            s.shutdown()
            s.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.maze.seen.clear()
        self.backend.seen.clear()

    def call(self, method, path, host, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        h = {"Host": host}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read().decode("utf-8", "replace")
        st = r.status
        c.close()
        return st, data

    def test_no_credential_gets_maze_with_rewritten_host(self):
        st, data = self.call("GET", "/hello?x=1", "evil.example.com")
        self.assertEqual(st, 200)
        self.assertIn("Tarnwick maze", data)
        self.assertEqual(len(self.maze.seen), 1)
        self.assertEqual(self.maze.seen[0]["path"], "/hello?x=1")
        self.assertEqual(self.maze.seen[0]["host"], "www.tarnwick.test")
        self.assertIsNone(self.maze.seen[0]["authorization"])
        self.assertEqual(self.backend.seen, [])

    def test_bad_token_gets_maze_not_401(self):
        st, data = self.call("GET", "/", "evil.example.com", {"X-FU-Admission": "bogus"})
        self.assertEqual(st, 200)
        self.assertIn("Tarnwick maze", data)
        self.assertEqual(self.backend.seen, [])
        # the bogus credential never reaches the maze
        self.assertIsNone(self.maze.seen[0]["admission"])
        self.assertIsNone(self.maze.seen[0]["authorization"])

    def test_valid_token_reaches_the_real_backend(self):
        st, data = self.call("GET", "/real?x=1", "real.example.local",
                             {"Authorization": "Bearer " + self.good["token"]})
        self.assertEqual(st, 200)
        self.assertIn("REAL BACKEND", data)
        self.assertEqual(len(self.backend.seen), 1)
        self.assertEqual(self.backend.seen[0]["path"], "/real?x=1")
        self.assertEqual(self.backend.seen[0]["host"], "real.example.local")
        self.assertEqual(self.backend.seen[0]["authorization"], "Bearer " + self.good["token"])
        self.assertEqual(self.maze.seen, [])

    def test_post_body_forwarded_for_admitted_request(self):
        st, data = self.call("POST", "/api/data", "real.example.local",
                             {"Authorization": "Bearer " + self.good["token"]}, body="a=1&b=2")
        self.assertEqual(st, 200)
        self.assertEqual(self.backend.seen[0]["method"], "POST")
        self.assertEqual(self.backend.seen[0]["body"], "a=1&b=2")

    def test_revoked_expired_wrongscope_all_go_to_maze(self):
        for hdr in ({"X-FU-Admission": self.rev["token"]},
                    {"X-FU-Admission": self.exp["token"]},
                    {"X-FU-Admission": self.wrong["token"]}):
            st, data = self.call("GET", "/", "real.example.local", hdr)
            self.assertEqual(st, 200)
            self.assertIn("Tarnwick maze", data)
        self.assertEqual(self.backend.seen, [])
        self.assertEqual(len(self.maze.seen), 3)

    def test_ledger_records_decisions_without_credentials(self):
        self.call("GET", "/q?secret=1", "evil.example.com")
        self.call("GET", "/real", "real.example.local", {"Authorization": "Bearer " + self.good["token"]})
        rows = ck.ledger_rows(self.root)
        my = [r for r in rows if r.get("ingress") == "ingress:demo"]
        self.assertTrue(any(r["decision"] == "deceive" and r["reason"] == "no_credential" for r in my))
        self.assertTrue(any(r["decision"] == "allow" and r["reason"] == "admission_valid" for r in my))
        raw = (self.root / "engine_state" / ck.LEDGER_NAME).read_text(encoding="utf-8")
        self.assertNotIn(self.good["token"], raw)
        self.assertNotIn("secret", raw)


    def test_unknown_method_forwarded_not_501(self):
        st, data = self.call("PROPFIND", "/dav", "evil.example.com")
        self.assertEqual(st, 200)
        self.assertIn("Tarnwick maze", data)
        self.assertEqual(self.maze.seen[0]["method"], "PROPFIND")

    def test_edge_headers_http11_no_python_fingerprint(self):
        import socket
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        s.sendall(b"GET / HTTP/1.1\r\nHost: evil.example.com\r\nConnection: close\r\n\r\n")
        buf = b""
        while True:
            ch = s.recv(4096)
            if not ch:
                break
            buf += ch
        s.close()
        head = buf.split(b"\r\n\r\n", 1)[0]
        self.assertTrue(head.startswith(b"HTTP/1.1 200"), head[:40])
        # the fake maze (a BaseHTTP test server) contributes one Server/Date; the cloak must add none
        self.assertEqual(head.lower().count(b"\r\nserver:"), 1)
        self.assertEqual(head.lower().count(b"\r\ndate:"), 1)
        self.assertEqual(head.count(b"Server: BaseHTTP"), 1)


class Wiring(unittest.TestCase):
    def test_godmode_carries_the_criterion(self):
        from Core.recomposition import godmode
        ids = [c[0] for c in godmode.CRITERIA]
        self.assertIn("ingress_cloak_default_deceive", ids)
        self.assertEqual(len(ids), len(set(ids)))
        members = [cid for _, _, _, ms in godmode.LEVELS for cid in ms]
        for cid in ids:
            self.assertIn(cid, members, f"{cid} missing from LEVELS")
        self.assertIn("ingress_cloak_default_deceive", godmode.GROUP)

    def test_cli_exposes_cloak_status_and_list(self):
        import contextlib
        import io
        from Core.recomposition import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["cloak", "--action", "status"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out.get("engine"), ck.ENGINE)
        self.assertEqual(out.get("default_decision"), "deceive")

    def test_hud_finding_and_block_exist(self):
        hud = (ROOT / "engine_state" / "estate_operating_hud.py").read_text(encoding="utf-8")
        self.assertIn("def cloak_finding", hud)
        self.assertIn("cloak_finding()", hud)
        self.assertIn('"cloak": {', hud)
        self.assertIn("INGRESS-CLOAK-UNARMED", hud)


if __name__ == "__main__":
    unittest.main()
