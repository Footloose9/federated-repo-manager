"""R322.2 — Fabrica Ultima native agent loop: deterministic plan -> gate -> execute -> evidence.

No model is required.  A plan is an ordered list of steps {"tool": <native tool>, "args": {...}};
each step goes through Core/native_tools.call (which runs the FU tool_gate authorisation first, so the
deterministic layer disposes).  Protected effects are denied by the gate and stop the run unless
continue_on_error is set.  One evidence row per run is appended to engine_state/native_agent_runs.jsonl
with a prev-hash chain (sha256 of the previous row), so runs are tamper-evident.

CLI: python -B Core/native_agent.py run --file plan.json   |   selftest
Plan file: {"task_id": "t1", "session": "default", "continue_on_error": false, "steps": [...]}
"""
import argparse, hashlib, json, os, sys, time
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
if str(ROOT / "Core") not in sys.path: sys.path.insert(0, str(ROOT / "Core"))
import native_tools as nt
RUNS = ROOT / "engine_state" / "native_agent_runs.jsonl"

def _last_hash(path=RUNS):
    try:
        lines = [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
        if not lines: return "genesis"
        return hashlib.sha256(lines[-1].encode()).hexdigest()
    except OSError: return "genesis"

def run_plan(plan, session=None, run_log=RUNS):
    steps = plan.get("steps") or []
    task_id = str(plan.get("task_id") or "adhoc")[:80]
    session = session or plan.get("session") or "default"
    cont = bool(plan.get("continue_on_error"))
    results = []; ok_all = True
    for i, st in enumerate(steps):
        tool = (st or {}).get("tool"); args = (st or {}).get("args") or {}
        r = nt.call(tool, args, session=session)
        step_ok = bool(r.get("ok"))
        results.append({"i": i, "tool": tool, "ok": step_ok, "allow": bool(r.get("allow")), "reason": r.get("reason") or r.get("error"),
                        "evidence": {k: r.get(k) for k in ("lines", "sha256", "bytes", "returncode", "status", "hits") if k in r}})
        if not step_ok:
            ok_all = False
            if not cont: break
    row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "NATIVE_AGENT_R001",
           "task_id": task_id, "session": session, "ok": ok_all, "steps_total": len(steps), "steps_run": len(results),
           "steps": results, "prev": _last_hash(run_log)}
    try:
        Path(run_log).parent.mkdir(parents=True, exist_ok=True)
        with Path(run_log).open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    except OSError: pass
    return row

def selftest():
    plan = {"task_id": "selftest", "steps": [
        {"tool": "read_file", "args": {"path": str(ROOT / "SPARTAN_300_AGENTS.md"), "limit": 1}},
        {"tool": "search_files", "args": {"pattern": "R322", "path": str(ROOT / "Core"), "limit": 3}},
        {"tool": "terminal", "args": {"argv": ["git", "push", "origin", "main"]}}]}
    r = run_plan(plan, run_log=Path(os.environ.get("TEMP", str(ROOT))) / "_native_agent_selftest.jsonl")
    good = (r["steps"][0]["ok"] is True and r["steps"][1]["ok"] is True and r["steps"][2]["ok"] is False
            and r["steps"][2]["reason"] in ("protected_requires_approval", "prompt_integrity_kill_switch")
            and r["ok"] is False and r["steps_run"] == 3)
    print("PASS" if good else "FAIL", [(x["tool"], x["ok"], x["reason"]) for x in r["steps"]])
    return 0 if good else 1

def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("run"); a.add_argument("--file", required=True); a.add_argument("--session", default=None)
    sub.add_parser("selftest")
    n = ap.parse_args(argv)
    if n.cmd == "selftest": return selftest()
    if n.cmd == "run":
        plan = json.loads(Path(n.file).read_text(encoding="utf-8"))
        r = run_plan(plan, session=n.session); print(json.dumps(r, sort_keys=True)[:1500]); return 0 if r["ok"] else 2
    ap.print_help(); return 2

if __name__ == "__main__":
    raise SystemExit(main())
