"""R322.3 — FU gate adapter service: the single loopback door external runners (Hermes, OpenClaw, etc.)
must call before causing any tool effect.  POST /gate/authorize {"tool","args","session"} -> the
FU tool_gate decision (prompt_integrity allowlist/classification/taint/kill-switch); GET /gate/health.
Every call is written to engine_state/external_gate_ledger.jsonl (caller, tool, args sha, allow, reason).
CLI: python -B Core/external_adapter.py serve --port 18095
"""
import argparse, hashlib, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
if str(ROOT / "Scripts" / "arm") not in sys.path: sys.path.insert(0, str(ROOT / "Scripts" / "arm"))
import tool_gate
LEDGER = ROOT / "engine_state" / "external_gate_ledger.jsonl"

def _log(caller, tool, args, out):
    row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "EXTERNAL_ADAPTER_R001",
           "caller": str(caller)[:60], "tool": str(tool)[:60],
           "args_sha256": hashlib.sha256(json.dumps(args or {}, sort_keys=True, default=str).encode()).hexdigest()[:16],
           "allow": bool(out.get("allow")), "reason": out.get("reason"), "effect": out.get("effect")}
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8", newline="\n") as f: f.write(json.dumps(row, sort_keys=True) + "\n")
    except OSError: pass

def decide(payload, caller="external"):
    tool = payload.get("tool"); args = payload.get("args") or {}; session = payload.get("session") or "default"
    if not tool: return {"allow": False, "reason": "missing_tool"}
    if not isinstance(args, dict): return {"allow": False, "reason": "bad_args"}
    out = tool_gate.authorize(tool, args, session=session)
    _log(caller, tool, args, out); return out

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/gate/health": self._send(200, {"ok": True, "engine": "EXTERNAL_ADAPTER_R001"})
        else: self._send(404, {"ok": False})
    def do_POST(self):
        if self.path != "/gate/authorize": return self._send(404, {"ok": False})
        try:
            n = int(self.headers.get("Content-Length") or 0); payload = json.loads(self.rfile.read(min(n, 200000)) or b"{}")
        except Exception: return self._send(400, {"allow": False, "reason": "bad_json"})
        caller = self.headers.get("X-FU-Caller") or "external"
        out = decide(payload, caller=caller)
        self._send(200 if out.get("allow") else 403, out)

class GateServer(ThreadingHTTPServer):
    daemon_threads = True; allow_reuse_address = True

def make_server(port=18095, host="127.0.0.1"):
    return GateServer((host, int(port)), H)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("serve"); a.add_argument("--port", type=int, default=18095)
    n = ap.parse_args()
    if n.cmd == "serve":
        srv_ = make_server(n.port); print("FU gate adapter on 127.0.0.1:%d" % n.port, flush=True); srv_.serve_forever()
