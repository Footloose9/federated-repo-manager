"""R322.3 client for external runners: ask the FU gate before acting.  Fail-closed: if the gate
service is unreachable the answer is DENY (so an external agent with no FU gate cannot act).
API:  from fu_gate_client import authorize; d = authorize("terminal", {"command": "git push origin main"})
CLI:  python -B Scripts/arm/fu_gate_client.py check --tool read_file --args '{"path":"X"}' [--url http://127.0.0.1:18095]
Exit: 0 allow, 2 deny."""
import argparse, json, os, sys, urllib.request, urllib.error
URL = os.environ.get("FU_GATE_URL", "http://127.0.0.1:18095")
def authorize(tool, args=None, session="default", caller="external", url=None):
    payload = json.dumps({"tool": tool, "args": args or {}, "session": session}).encode()
    req = urllib.request.Request((url or URL).rstrip("/") + "/gate/authorize", data=payload,
                                 headers={"Content-Type": "application/json", "X-FU-Caller": caller}, method="POST")
    try:
        try:
            r = urllib.request.urlopen(req, timeout=15); return json.loads(r.read().decode())
        except urllib.error.HTTPError as he:
            return json.loads(he.read().decode() or "{}")
    except Exception as exc:
        return {"allow": False, "reason": "gate_service_unreachable", "detail": type(exc).__name__}
def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check"); c.add_argument("--tool", required=True); c.add_argument("--args", default="{}"); c.add_argument("--session", default="default"); c.add_argument("--url")
    n = ap.parse_args(argv)
    if n.cmd == "check":
        try: a = json.loads(n.args)
        except ValueError: print(json.dumps({"allow": False, "reason": "bad_args_json"})); return 2
        d = authorize(n.tool, a, session=n.session, url=n.url); print(json.dumps(d)); return 0 if d.get("allow") else 2
    ap.print_help(); return 2
if __name__ == "__main__":
    raise SystemExit(main())
