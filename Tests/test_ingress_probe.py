"""Tests for the ingress reachability prover (Scripts/ingress_probe.py) — R297.

An in-process fake maze answers every Host with the marker; the probe is pointed at it with an
injected resolver (connect_host=127.0.0.1, connect_port=ephemeral). No network.
"""
import http.server
import importlib.util
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("ingress_probe_mod", ROOT / "Scripts" / "ingress_probe.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MAZE_HTML = "<!doctype html><html><title>Tarnwick Freight</title><body>maze</body></html>"


class _Maze(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        srv = self.server
        srv.seen.append(self.headers.get("Host"))
        body = srv.body.encode()
        self.send_response(srv.status)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Maze)
        cls.srv.body = MAZE_HTML
        cls.srv.status = 200
        cls.srv.seen = []
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_address[1]
        cls.p = _load()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.srv.seen.clear()
        self.srv.body = MAZE_HTML
        self.srv.status = 200

    def _probe(self, **kw):
        a = {"domain": "decoy.example.test", "port": 80, "tls": False, "marker": "Tarnwick",
             "connect_host": "127.0.0.1", "connect_port": self.port, "token": "abcd1234",
             "resolver": lambda name: {"203.0.113.7", "2001:db8::7"}}
        a.update(kw)
        return self.p.probe(**a)

    def test_all_checks_pass_against_maze_server(self):
        r = self._probe()
        self.assertTrue(r["ok"], [c for c in r["checks"] if not c["ok"]])
        self.assertEqual(r["engine"], "INGRESS_PROBE_R001")
        self.assertEqual(r["checks_total"], 5)
        self.assertEqual(r["checks_passed"], 5)
        ids = [c["id"] for c in r["checks"]]
        self.assertEqual(ids, ["dns_wildcard", "root", "wildcard_host", "foreign_host", "never_refused"])
        # every probe request carried a different Host, all served by the maze
        self.assertIn("decoy.example.test", self.srv.seen)
        self.assertIn("probe-abcd1234.decoy.example.test", self.srv.seen)
        self.assertIn("not-our-domain.invalid", self.srv.seen)
        self.assertEqual(len(r["digest"]), 64)

    def test_missing_marker_fails_the_three_http_checks(self):
        self.srv.body = "<html>real company intranet</html>"
        r = self._probe()
        self.assertFalse(r["ok"])
        bad = {c["id"] for c in r["checks"] if not c["ok"]}
        self.assertEqual(bad, {"root", "wildcard_host", "foreign_host"})

    def test_refused_status_is_caught(self):
        self.srv.status = 403
        r = self._probe()
        self.srv.status = 200
        self.assertFalse(r["ok"])
        bad = {c["id"] for c in r["checks"] if not c["ok"]}
        self.assertIn("never_refused", bad)
        self.assertEqual(bad, {"root", "wildcard_host", "foreign_host", "never_refused"})

    def test_wildcard_dns_must_match_root(self):
        def resolver(name):
            return {"203.0.113.7"} if name == "decoy.example.test" else {"198.51.100.9"}
        r = self._probe(resolver=resolver)
        self.assertFalse(r["ok"])
        dns = [c for c in r["checks"] if c["id"] == "dns_wildcard"][0]
        self.assertFalse(dns["ok"])

    def test_dns_failure_is_reported(self):
        def resolver(name):
            raise OSError("NXDOMAIN")
        r = self._probe(resolver=resolver)
        self.assertFalse(r["ok"])
        dns = [c for c in r["checks"] if c["id"] == "dns_wildcard"][0]
        self.assertFalse(dns["ok"])
        self.assertIn("resolve failed", dns["detail"])

    def test_digest_is_deterministic(self):
        a = self._probe()
        b = self._probe()
        self.assertEqual(a["digest"], b["digest"])


if __name__ == "__main__":
    unittest.main()
