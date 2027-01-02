"""Monster-class detector: arbitrary timeouts, ceilings and blockers.

Doctrine: `Knowledge/ARBITRARY_BOUNDS_RECONCILIATION_G6_5_20261220.md` — every timeout,
ceiling, fence, retry cap and sleep must have a causal justification.  Any total
wall-clock `timeout=<number>` on work that legitimately takes longer is a defect of
this class ("monster").

Scan shapes (AST over first-party Python source):
  * call_timeout     — any call with a literal `timeout=<number>` keyword
  * timeout_default  — a function parameter named *timeout*/*deadline* with a numeric default
  * timeout_constant — a module-level constant named *TIMEOUT*/*DEADLINE* with a numeric value

Sanctioned mechanisms (do not trip the scan):
  * `Core.stream_run.run_stream(..., idle_timeout=N)` — progress-aware idle bound;
  * a parameter/keyword named `idle_timeout` (explicitly an idle bound);
  * `timeout=None` — no bound.

Anything still scanning as a bound must be listed in ARBITRARY_BOUNDS_REGISTRY.json with
a class (transport | db_lock | probe | metadata | cleanup | tool | bounded_work | policy)
and a causal reason.  `evaluate(repo)` reports unregistered bounds, stale registry entries
and open debt; Tests/test_arbitrary_bounds_guard.py and the adaptive godmode criterion
`arbitrary_bounds_slain` both call it, so a new arbitrary bound fails the suite AND the
godmode benchmark.
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

REGISTRY_NAME = "ARBITRARY_BOUNDS_REGISTRY.json"
SKIP_DIRS = {"Tests", "federated-repo-manager", "Brains", "_retired_mirrors", "__pycache__",
             "ExpressionCraft", "engine_state", "Knowledge", ".git", "EstateLibrary",
             "EstateLibrary_C", "EstateLibrary_F", "EstateLibrary_R", "scratch", "patches",
             "ui", "harness", "nul", "sources", "fixtures", "node_modules", "checkpoints"}
NAME_RE = re.compile(r"(timeout|deadline)", re.I)
CLASSES = ("transport", "db_lock", "probe", "metadata", "cleanup", "tool", "bounded_work", "policy")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def scan_source(path: Path, rel: str):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            for kw in n.keywords:
                if kw.arg == "timeout" and isinstance(kw.value, ast.Constant) and _num(kw.value.value):
                    try:
                        callee = ast.unparse(n.func)
                    except Exception:
                        callee = "?"
                    out.append({"kind": "call_timeout", "file": rel, "name": callee,
                                "value": kw.value.value, "line": n.lineno})
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.args.defaults:
            args = n.args.args
            defs = n.args.defaults
            for a, d in zip(args[len(args) - len(defs):], defs):
                if (NAME_RE.search(a.arg) and a.arg != "idle_timeout"
                        and isinstance(d, ast.Constant) and _num(d.value)):
                    out.append({"kind": "timeout_default", "file": rel,
                                "name": f"{n.name}:{a.arg}", "value": d.value, "line": n.lineno})
        if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and _num(n.value.value)):
            for tg in n.targets:
                if isinstance(tg, ast.Name) and NAME_RE.search(tg.id):
                    out.append({"kind": "timeout_constant", "file": rel, "name": tg.id,
                                "value": n.value.value, "line": n.lineno})
    return out


def scan(repo=None):
    root = Path(repo) if repo else Path(__file__).resolve().parents[1]
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            p = Path(dirpath) / fn
            rel = os.path.relpath(p, root).replace("\\", "/")
            if rel.startswith("EstateLibrary"):
                continue
            hits.extend(scan_source(p, rel))
    return hits


def _key(h):
    return (h["kind"], h["file"], h["name"], float(h["value"]))


def load_registry(repo=None) -> dict:
    root = Path(repo) if repo else Path(__file__).resolve().parents[1]
    p = root / REGISTRY_NAME
    if not p.is_file():
        return {"sites": [], "open_debt": 0}
    return json.loads(p.read_text(encoding="utf-8"))


def evaluate(repo=None) -> dict:
    root = Path(repo) if repo else Path(__file__).resolve().parents[1]
    reg = load_registry(root)
    sites = reg.get("sites", [])
    registered = {_key({**s, "value": s.get("value", s.get("timeout"))}) for s in sites}
    hits = scan(root)
    found = {_key(h) for h in hits}
    unregistered = sorted(f"{h['kind']} {h['file']}:{h['line']} {h['name']} {h['value']}"
                          for h in hits if _key(h) not in registered)
    stale = sorted(f"{k[0]} {k[1]} {k[2]} {k[3]:g}" for k in registered if k not in found)
    bad_reason = [s for s in sites if not s.get("reason") or s.get("class") not in CLASSES]
    open_debt = sum(1 for s in sites if s.get("disposition") != "RETAIN")
    ok = not unregistered and not stale and not bad_reason and open_debt == 0
    return {"ok": ok, "hits": len(hits), "sites": len(sites), "unregistered": unregistered,
            "stale": stale, "bad_reason": len(bad_reason), "open_debt": open_debt,
            "authority_effect": "NONE"}
