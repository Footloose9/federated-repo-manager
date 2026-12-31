"""R321 tool gate — the one funnel every estate/Hermes tool call can pass through before acting.

Wraps engine_state/prompt_integrity.authorize_tool_call (allowlist, protected-effect classification,
taint-derived approval requirement, rate cap, and the fail-closed kill switch) and appends a credential-free
ledger row (tool, args digest, allow/reason/effect) to engine_state/tool_gate_ledger.jsonl.

API:  from tool_gate import authorize; out = authorize("terminal", {"command": "..."}, session="default")
CLI:  python -B Scripts/arm/tool_gate.py check --tool terminal --args '{"command":"git push origin main"}'
      python -B Scripts/arm/tool_gate.py selftest
Exit: 0 allow, 2 deny (check); 0 selftest ok.
"""
import argparse, hashlib, json, os, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
if str(ROOT / "engine_state") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine_state"))
import prompt_integrity as pi
LEDGER = ROOT / "engine_state" / "tool_gate_ledger.jsonl"

def authorize(tool, args=None, session="default", taint_ids=(), ledger=True):
    args = args or {}
    taint = set(taint_ids or ()) | set(pi.load_taint_ids(session=session))
    out = pi.authorize_tool_call(tool, args, taint_ids=taint, session=session)
    if ledger:
        row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "TOOL_GATE_R001",
               "session": session, "tool": str(tool)[:60],
               "args_sha256": hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:16],
               "allow": bool(out.get("allow")), "reason": out.get("reason"), "effect": out.get("effect"),
               "protected": bool(out.get("protected"))}
        try:
            LEDGER.parent.mkdir(parents=True, exist_ok=True)
            with LEDGER.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, sort_keys=True) + "\n")
        except OSError:
            pass
    return out

def selftest():
    cases = [
        ("read_file", {"path": "README.md"}, True, "ordinary_use_unaffected"),
        ("terminal", {"command": "git push origin main"}, False, "protected_requires_approval|prompt_integrity_kill_switch"),
        ("not_a_tool", {"x": 1}, False, "tool_not_allowlisted"),
    ]
    ok = True
    for tool, args, want_allow, want_reason in cases:
        o = authorize(tool, args, ledger=False)
        good = (o.get("allow") is want_allow) and (o.get("reason") in want_reason.split("|"))
        ok = ok and good
        print("PASS" if good else "FAIL", tool, o.get("allow"), o.get("reason"))
    return 0 if ok else 1

def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check"); c.add_argument("--tool", required=True); c.add_argument("--args", default="{}"); c.add_argument("--session", default="default")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "selftest": return selftest()
    if a.cmd == "check":
        try: args = json.loads(a.args)
        except ValueError: print(json.dumps({"allow": False, "reason": "invalid_args_json"})); return 2
        o = authorize(a.tool, args, session=a.session); print(json.dumps(o)); return 0 if o.get("allow") else 2
    ap.print_help(); return 2

if __name__ == "__main__":
    raise SystemExit(main())
