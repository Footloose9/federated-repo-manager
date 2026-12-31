"""Deception-first ingress proxy — the cloak edge (R296).

Run:  python -B Scripts/deception_cloak.py --listen 127.0.0.1:18090 \
          --maze 127.0.0.1:8088 --maze-domain tarnwick.test \
          --backend 127.0.0.1:18091 --ingress ingress:laptop

Every request is adjudicated by Core/recomposition/cloak.py:
  * allow   — carries a live, in-scope admission token (Authorization: Bearer or
              X-FU-Admission): forwarded to the real backend unchanged;
  * deceive — anything else: forwarded to the Trapman maze with Host rewritten to
              www.<maze-domain> (the maze website), admission headers stripped, and the
              client address passed as X-Forwarded-For (maze must run with
              TRAP_TRUST_PROXY=1 behind this proxy to keep per-visitor telemetry).

Each decision is appended to engine_state/cloak_ledger.jsonl by the adjudicator's record().
The proxy never writes the credential anywhere and never answers 401/403: an uninvited
visitor only ever sees the maze.
"""
from __future__ import annotations

import argparse
import http.client
import http.server
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core.recomposition import cloak  # noqa: E402

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
              "trailers", "transfer-encoding", "upgrade", "content-length"}
STRIP_BEFORE_MAZE = {"authorization", "x-fu-admission"}


def _forward(host, port, method, path, headers, body, timeout=20):
    c = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        return r.status, list(r.getheaders()), data
    finally:
        c.close()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # a normal modern edge; Content-Length is always set below

    def log_message(self, fmt, *args):  # quiet: the cloak ledger is the record
        return

    def send_response(self, code, message=None):
        # never add BaseHTTP's own "Server: BaseHTTP/0.6 Python/..." or a second Date line:
        # the maze's upstream headers are passed through untouched (Server: nginx, Date, ...).
        self.send_response_only(code, message)

    def _handle(self):
        cfg = self.server.cfg
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        body = self.rfile.read(n) if n > 0 else None
        client = self.client_address[0]
        hdrs = {k: v for k, v in self.headers.items()}
        decision = cloak.adjudicate(cfg["repo"], headers=hdrs, ingress=cfg["ingress"])
        try:
            cloak.record(cfg["repo"], decision, ingress=cfg["ingress"], method=self.command,
                         host=self.headers.get("Host", ""), path=self.path, client=client)
        except Exception:
            pass  # a ledger write failure must not take the edge down
        base_h = {k: v for k, v in hdrs.items() if k.lower() not in HOP_BY_HOP and k.lower() != "host"}
        orig_host = self.headers.get("Host", "")
        if decision["decision"] == "allow":
            target = cfg["backend"]
            out_h = dict(base_h)
            if orig_host:
                out_h["Host"] = orig_host
            out_h["X-Forwarded-For"] = client
        else:
            target = cfg["maze"]
            out_h = {k: v for k, v in base_h.items() if k.lower() not in STRIP_BEFORE_MAZE}
            out_h["Host"] = "www." + cfg["maze_domain"] if cfg["maze_domain"] else "localhost"
            out_h["X-Forwarded-For"] = client
        try:
            status, rhdrs, data = _forward(target[0], target[1], self.command, self.path, out_h, body)
        except Exception as exc:  # upstream down
            msg = f"upstream error: {type(exc).__name__}\n".encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        self.send_response(status)
        for k, v in rhdrs:
            if k.lower() in HOP_BY_HOP:
                continue
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _handle
    # unknown methods (PROPFIND, TRACE, CONNECT, WebDAV, ...) must not fall into BaseHTTP's own
    # "501 Unsupported method" page: everything goes through the same adjudication and the maze.
    do_TRACE = do_CONNECT = do_PROPFIND = do_PROPPATCH = do_MKCOL = do_COPY = do_MOVE = _handle
    do_LOCK = do_UNLOCK = do_REPORT = do_MERGE = do_SEARCH = do_PURGE = do_LINK = do_UNLINK = _handle


class CloakServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(listen=("127.0.0.1", 18090), maze=("127.0.0.1", 8088), maze_domain="tarnwick.test",
                backend=("127.0.0.1", 18091), ingress="ingress:local", repo=None):
    srv = CloakServer(tuple(listen), Handler)
    srv.cfg = {"maze": tuple(maze), "maze_domain": maze_domain, "backend": tuple(backend),
               "ingress": ingress, "repo": repo}
    return srv


def parse_hostport(s: str):
    host, port = s.rsplit(":", 1)
    return host, int(port)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="deception-first ingress proxy (cloak edge)")
    ap.add_argument("--listen", default="127.0.0.1:18090")
    ap.add_argument("--maze", default="127.0.0.1:8088", help="Trapman address (host:port)")
    ap.add_argument("--maze-domain", default="tarnwick.test", help="Trapman TRAP_DOMAIN")
    ap.add_argument("--backend", required=True, help="real service to protect (host:port)")
    ap.add_argument("--ingress", default="ingress:local", help="admission scope this edge enforces")
    ap.add_argument("--repo", default=str(ROOT), help="repository root holding engine_state/")
    a = ap.parse_args(argv)
    srv = make_server(parse_hostport(a.listen), parse_hostport(a.maze), a.maze_domain,
                      parse_hostport(a.backend), a.ingress, a.repo)
    host, port = srv.server_address[:2]
    print(f"cloak  listening on http://{host}:{port}  ->  maze {a.maze} (Host www.{a.maze_domain})  |  backend {a.backend}  |  ingress {a.ingress}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
