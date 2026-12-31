"""Ingress reachability prover (R297): prove from outside that an armed ingress answers with the maze.

Run from the laptop (or anywhere outside):
    python -B Scripts/ingress_probe.py --domain <decoy-domain> --port 443 --tls --marker Tarnwick
    python -B Scripts/ingress_probe.py --domain tarnwick.test --port 80 --plain \
        --connect-host 127.0.0.1 --connect-port 18090 --marker Tarnwick

Checks, all unauthenticated (a visitor's view):
  * dns_wildcard        a random label under the domain resolves to the same addresses as the root;
  * root                GET / with Host <domain> answers 200 containing the maze marker;
  * wildcard_host       GET / with Host probe-<token>.<domain> answers the maze marker;
  * foreign_host        GET / with a Host that is not ours answers the maze marker (cloak default);
  * never_refused       none of those answers is a 401/403/407 (the edge never reveals a real service).
Writes engine_state/ingress_probe.json (or --out).  HTTP(S) only; stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import secrets
import socket
import ssl
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = "INGRESS_PROBE_R001"
SCHEMA = "fu_ingress_probe_v1"
OUT_NAME = "ingress_probe.json"
REFUSED = {401, 403, 407}


def _utc(now=None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now))


def _default_resolver(name: str, port=None):
    infos = socket.getaddrinfo(name, port or 0, proto=socket.IPPROTO_TCP)
    return {i[4][0] for i in infos}


def _fetch(host_header: str, path: str = "/", connect_host: str | None = None, connect_port: int = 80,
           tls: bool = False, timeout: float = 10.0, ua: str = "ingress-probe/1"):
    """One GET as an uninvited visitor. Returns (status, body_text)."""
    if tls:
        ctx = ssl.create_default_context()
        raw = socket.create_connection((connect_host or host_header, connect_port), timeout=timeout)
        sock = ctx.wrap_socket(raw, server_hostname=host_header)
        conn = http.client.HTTPConnection(host_header, connect_port, timeout=timeout)
        conn.sock = sock
    else:
        conn = http.client.HTTPConnection(connect_host or host_header, connect_port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"Host": host_header, "User-Agent": ua,
                                           "Accept": "text/html,*/*"})
        r = conn.getresponse()
        data = r.read(200000)
        return r.status, data.decode("utf-8", "replace")
    finally:
        conn.close()


def probe(domain: str, port: int = 80, *, tls: bool = False, marker: str = "Tarnwick",
          connect_host: str | None = None, connect_port: int | None = None,
          resolver=None, timeout: float = 10.0, token: str | None = None) -> dict:
    """Run the five checks and return the probe record (no file written here)."""
    resolver = resolver or _default_resolver
    connect_port = port if connect_port is None else connect_port
    token = token or secrets.token_hex(4)
    wlabel = f"probe-{token}"
    wname = f"{wlabel}.{domain}"
    checks = []

    def add(cid, ok, detail):
        checks.append({"id": cid, "ok": bool(ok), "detail": str(detail)[:200]})

    try:
        root_ips = set(resolver(domain))
        wild_ips = set(resolver(wname))
        add("dns_wildcard", bool(root_ips) and root_ips == wild_ips,
            f"{wname} -> {sorted(wild_ips)[:3]} vs {domain} -> {sorted(root_ips)[:3]}")
    except Exception as exc:
        add("dns_wildcard", False, f"resolve failed: {type(exc).__name__}: {exc}")

    got = {}
    for cid, hdr in (("root", domain), ("wildcard_host", wname), ("foreign_host", "not-our-domain.invalid")):
        try:
            st, body = _fetch(hdr, "/", connect_host, connect_port, tls, timeout)
            mark = "yes" if marker.lower() in body.lower() else "no"
            ok = (st == 200) and (mark == "yes")
            got[cid] = st
            add(cid, ok, f"Host={hdr} status={st} marker={mark} bytes={len(body)}")
        except Exception as exc:
            got[cid] = None
            add(cid, False, f"Host={hdr} failed: {type(exc).__name__}: {exc}")

    refused = [f"{k}={v}" for k, v in got.items() if v in REFUSED]
    add("never_refused", not refused,
        f"refused responses: {refused}" if refused else f"no 401/403/407 among {sorted(got)}")

    passed = sum(1 for c in checks if c["ok"])
    body = {"engine": ENGINE, "schema": SCHEMA,
            "target": {"domain": domain, "port": port, "tls": bool(tls),
                       "connect_host": connect_host, "connect_port": connect_port, "marker": marker},
            "checks": checks, "checks_total": len(checks), "checks_passed": passed,
            "ok": passed == len(checks)}
    body["digest"] = hashlib.sha256(json.dumps({"target": body["target"], "checks": checks},
                                                sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    body["generated_utc"] = _utc()
    return body


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="prove an armed ingress answers uninvited visitors with the maze")
    ap.add_argument("--domain", required=True)
    ap.add_argument("--port", type=int, default=80)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--tls", action="store_true")
    g.add_argument("--plain", action="store_true")
    ap.add_argument("--marker", default="Tarnwick")
    ap.add_argument("--connect-host", default=None)
    ap.add_argument("--connect-port", type=int, default=None)
    ap.add_argument("--out", default=str(ROOT / "engine_state" / OUT_NAME))
    a = ap.parse_args(argv)
    res = probe(a.domain, a.port, tls=bool(a.tls), marker=a.marker, connect_host=a.connect_host,
                connect_port=a.connect_port)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("engine", "ok", "target", "checks_passed", "checks_total", "digest")}, ensure_ascii=False))
    for c in res["checks"]:
        print(("ok   " if c["ok"] else "FAIL ") + c["id"] + "  " + c["detail"][:140])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
