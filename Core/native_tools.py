"""R322.1 — Fabrica Ultima native tool registry (stdlib only; equal-or-better than external runner tools).

Every native tool: (1) passes tool_gate.authorize (prompt_integrity allowlist + protected-effect
classification + taint/approval + kill switch), (2) appends a credential-free row to
engine_state/native_tool_ledger.jsonl, (3) executes without any third-party runtime.
Tools: read_file, write_file, search_files, terminal (argv list only, no shell string), http_get,
self_status.  Registry: NATIVE_TOOLS maps the external tool name -> native implementation.
"""
import hashlib, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path
ROOT = Path(os.environ.get("FU_ROOT") or r"C:\Users\iamhu\FabricaUltima")
if str(ROOT / "Scripts" / "arm") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts" / "arm"))
import tool_gate
LEDGER = ROOT / "engine_state" / "native_tool_ledger.jsonl"

def _log(tool, args, out):
    row = {"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "NATIVE_TOOLS_R001",
           "tool": tool, "args_sha256": hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:16],
           "ok": bool(out.get("ok")), "allow": out.get("allow"), "reason": out.get("reason")}
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8", newline="\n") as f: f.write(json.dumps(row, sort_keys=True) + "\n")
    except OSError: pass

def _within(p):
    try: rp = Path(p).resolve(); return str(rp).lower().startswith(str(ROOT.resolve()).lower())
    except Exception: return False

def _t_read_file(path=None, limit=2000):
    p = Path(path)
    if not _within(p): return {"ok": False, "error": "outside_root"}
    t = p.read_text(encoding="utf-8", errors="replace").splitlines()[:int(limit)]
    return {"ok": True, "lines": len(t), "text": "\n".join(t)}

def _t_write_file(path=None, content="", **_):
    p = Path(path)
    if not _within(p): return {"ok": False, "error": "outside_root"}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp_native")
    tmp.write_text(content, encoding="utf-8", newline="\n"); os.replace(tmp, p)
    return {"ok": True, "sha256": hashlib.sha256(content.encode()).hexdigest()[:16], "bytes": len(content)}

def _t_search_files(pattern="", path=".", limit=50):
    rx = re.compile(pattern); base = Path(path); hits = []
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d not in (".git", "node_modules", "__pycache__")]
        for f in fn:
            fp = Path(dp) / f
            try:
                for i, line in enumerate(fp.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if rx.search(line):
                        hits.append({"path": str(fp), "line": i, "text": line[:200]})
                        if len(hits) >= limit: return {"ok": True, "hits": hits, "truncated": True}
            except Exception: continue
    return {"ok": True, "hits": hits, "truncated": False}

def _t_patch(path=None, old_string="", new_string="", replace_all=False, **_):
    p = Path(path)
    if not _within(p): return {"ok": False, "error": "outside_root"}
    t = p.read_text(encoding="utf-8")
    n = t.count(old_string) if old_string else 0
    if not old_string or n == 0: return {"ok": False, "error": "old_string_not_found"}
    if n > 1 and not replace_all: return {"ok": False, "error": "old_string_not_unique", "count": n}
    t2 = t.replace(old_string, new_string) if replace_all else t.replace(old_string, new_string, 1)
    tmp = p.with_suffix(p.suffix + ".tmp_native"); tmp.write_text(t2, encoding="utf-8", newline="\n"); os.replace(tmp, p)
    return {"ok": True, "replaced": n if replace_all else 1, "bytes": len(t2)}

def _t_terminal(argv=None, cwd=None, timeout=120):
    if not argv or not isinstance(argv, list): return {"ok": False, "error": "argv_list_required_no_shell"}
    c = cwd or str(ROOT)
    if not _within(c): c = str(ROOT)
    r = subprocess.run(argv, cwd=c, capture_output=True, text=True, timeout=min(int(timeout), 600))
    return {"ok": r.returncode == 0, "returncode": r.returncode, "stdout": (r.stdout or "")[-4000:], "stderr": (r.stderr or "")[-1000:]}

def _t_http_get(url="", limit=65536):
    if not str(url).startswith(("https://", "http://")): return {"ok": False, "error": "bad_url"}
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "FU-native/1"}), timeout=25)
    b = r.read(int(limit)); return {"ok": True, "status": r.status, "bytes": len(b), "text": b.decode("utf-8", "replace")[:4000]}

def _t_self_status(**_):
    gates = tool_gate.authorize("read_file", {"path": "engine_state/attestation.json"}, ledger=False)
    return {"ok": True, "root": str(ROOT), "gate_sample": gates, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

GATE_ALIAS = {"self_status": "read_file", "http_get": "web_extract"}


# ---- R322.6 batch: execute_code, skills_list/skill_view, memory, todo_list, session_search ----
import subprocess as _sp
def _t_execute_code(code="", timeout=30):
    try:
        r = _sp.run([sys.executable, "-B", "-c", str(code)], cwd=str(ROOT), capture_output=True, text=True, timeout=min(int(timeout), 120))
        return {"ok": r.returncode == 0, "returncode": r.returncode, "stdout": (r.stdout or "")[-4000:], "stderr": (r.stderr or "")[-1500:]}
    except Exception as exc: return {"ok": False, "error": type(exc).__name__ + ": " + str(exc)[:120]}

_SK = [Path(os.path.expandvars(r"%APPDATA%\hermes\skills")), Path(os.path.expandvars(r"%APPDATA%\hermes\profiles\default\skills")), ROOT / "Skills"]
def _skill_files():
    out = []
    for b in _SK:
        if b.is_dir():
            for dp, dn, fn in os.walk(b):
                for f in fn:
                    if f.lower() == "skill.md": out.append(Path(dp) / f)
    return sorted(out)
def _t_skills_list(**_):
    return {"ok": True, "skills": [f.parent.name for f in _skill_files()][:300]}
def _t_skill_view(name="", **_):
    for f in _skill_files():
        if f.parent.name == name: return {"ok": True, "name": name, "text": f.read_text(encoding="utf-8", errors="replace")[:6000]}
    return {"ok": False, "error": "skill_not_found"}
_MEM = ROOT / "engine_state" / "native_memory.json"
def _t_memory(action="list", content="", query="", **_):
    try: d = json.loads(_MEM.read_text(encoding="utf-8"))
    except Exception: d = {"entries": []}
    if action == "add" and content:
        d["entries"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "content": str(content)[:800]})
        _MEM.parent.mkdir(parents=True, exist_ok=True); _MEM.write_text(json.dumps(d, indent=1), encoding="utf-8")
    if action in ("list", "search"):
        q = str(query or content or "").lower(); es = d["entries"]
        if q: es = [e for e in es if q in e.get("content", "").lower()]
        return {"ok": True, "entries": es[-40:]}
    return {"ok": True, "count": len(d["entries"])}
_TODO = ROOT / "engine_state" / "native_todos.json"
def _t_todo_list(action="list", item="", **_):
    try: d = json.loads(_TODO.read_text(encoding="utf-8"))
    except Exception: d = {"items": []}
    if action == "add" and item:
        d["items"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "item": str(item)[:300], "done": False})
        _TODO.parent.mkdir(parents=True, exist_ok=True); _TODO.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return {"ok": True, "items": d["items"][-60:]}
def _t_session_search(query="", limit=20, **_):
    rx = re.compile(str(query), re.I) if query else None
    hits = []
    if rx:
        for b in (ROOT / "engine_state", ROOT / "Knowledge"):
            for dp, dn, fn in os.walk(b):
                dn[:] = [d for d in dn if d not in ("logs", "decoy_maze", "mutual_witness")]
                for f in fn:
                    if not f.endswith((".md", ".jsonl", ".json")): continue
                    fp = os.path.join(dp, f)
                    try:
                        for i, l in enumerate(open(fp, encoding="utf-8", errors="replace"), 1):
                            if rx.search(l):
                                hits.append({"path": fp, "line": i, "text": l.strip()[:200]})
                                if len(hits) >= int(limit): return {"ok": True, "hits": hits, "truncated": True}
                    except Exception: continue
    return {"ok": True, "hits": hits, "truncated": False}


# ---- R322.7 batch: cronjob_manage, process_manage, kanban_*, skill_manage ----
import uuid as _uuid
_JOBS = ROOT / "engine_state" / "native_jobs.json"
def _t_cronjob_manage(action="list", name="", schedule="", script="", job_id="", **_):
    try: d = json.loads(_JOBS.read_text(encoding="utf-8"))
    except Exception: d = {"jobs": []}
    if action == "create" and name:
        d["jobs"].append({"job_id": "nj_" + _uuid.uuid4().hex[:10], "name": str(name)[:80], "schedule": str(schedule)[:60], "script": str(script)[:200], "enabled": True,
                          "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        _JOBS.parent.mkdir(parents=True, exist_ok=True); _JOBS.write_text(json.dumps(d, indent=1), encoding="utf-8")
    if action in ("pause", "enable", "disable", "remove") and job_id:
        for j in d["jobs"]:
            if j["job_id"] == job_id:
                if action == "remove": d["jobs"].remove(j)
                elif action == "enable": j["enabled"] = True
                else: j["enabled"] = False
        _JOBS.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return {"ok": True, "jobs": d["jobs"][-50:]}
def _t_process_manage(action="list", pid=None, **_):
    if action == "stop" and pid:
        r = _sp.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, text=True, timeout=20); return {"ok": r.returncode == 0, "out": (r.stdout or r.stderr)[-200:]}
    r = _sp.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=25)
    rows = []
    for line in (r.stdout or "").splitlines():
        c = [x.strip('"') for x in line.split('","')]
        if len(c) >= 5 and c[0].strip('"').lower() in ("python.exe", "pythonw.exe", "node.exe", "wsl.exe"):
            rows.append({"name": c[0].strip('"'), "pid": c[1], "mem": c[4].strip('"')})
    return {"ok": True, "processes": rows[:80]}
_KAN = ROOT / "engine_state" / "native_kanban.json"
def _kan_load():
    try: return json.loads(_KAN.read_text(encoding="utf-8"))
    except Exception: return {"tasks": []}
def _kan_save(d):
    _KAN.parent.mkdir(parents=True, exist_ok=True); _KAN.write_text(json.dumps(d, indent=1), encoding="utf-8")
def _t_kanban_create(title="", body="", **_):
    d = _kan_load(); tid = "t_" + _uuid.uuid4().hex[:8]
    d["tasks"].append({"id": tid, "title": str(title)[:120], "body": str(body)[:800], "status": "todo", "comments": [], "result": None,
                       "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}); _kan_save(d); return {"ok": True, "task_id": tid}
def _t_kanban_list(status="", **_):
    d = _kan_load(); ts = d["tasks"]
    if status: ts = [t for t in ts if t["status"] == status]
    return {"ok": True, "tasks": [{k: t[k] for k in ("id", "title", "status")} for t in ts][-50:]}
def _t_kanban_show(task_id="", **_):
    for t in _kan_load()["tasks"]:
        if t["id"] == task_id: return {"ok": True, "task": t}
    return {"ok": False, "error": "not_found"}
def _t_kanban_comment(task_id="", body="", **_):
    d = _kan_load()
    for t in d["tasks"]:
        if t["id"] == task_id:
            t["comments"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "body": str(body)[:600]}); _kan_save(d); return {"ok": True}
    return {"ok": False, "error": "not_found"}
def _t_kanban_complete(task_id="", summary="", **_):
    d = _kan_load()
    for t in d["tasks"]:
        if t["id"] == task_id:
            t["status"] = "done"; t["result"] = str(summary)[:600]; _kan_save(d); return {"ok": True}
    return {"ok": False, "error": "not_found"}
_SKROOT = ROOT / "Skills"
def _t_skill_manage(action="create", name="", content="", file_path="", **_):
    nm = re.sub(r"[^a-z0-9_-]", "", str(name).lower())[:64]
    if not nm: return {"ok": False, "error": "bad_name"}
    base = _SKROOT / nm
    if action == "create":
        base.mkdir(parents=True, exist_ok=True); (base / "SKILL.md").write_text(str(content), encoding="utf-8", newline="\n"); return {"ok": True, "path": str(base / "SKILL.md")}
    if action == "patch":
        f = base / "SKILL.md"
        if not f.is_file(): return {"ok": False, "error": "skill_not_found"}
        t = f.read_text(encoding="utf-8")
        if not file_path: return {"ok": False, "error": "need_file_path_unsupported_simple"}
        return {"ok": False, "error": "use write_file"}
    if action == "write_file" and file_path:
        fp = (base / file_path).resolve()
        if not str(fp).lower().startswith(str(base.resolve()).lower()): return {"ok": False, "error": "outside_skill"}
        fp.parent.mkdir(parents=True, exist_ok=True); fp.write_text(str(content), encoding="utf-8", newline="\n"); return {"ok": True, "path": str(fp)}
    return {"ok": True, "skills_dir": str(base)}

NATIVE_TOOLS = {"cronjob_manage": _t_cronjob_manage, "process_manage": _t_process_manage, "kanban_create": _t_kanban_create, "kanban_list": _t_kanban_list, "kanban_show": _t_kanban_show, "kanban_comment": _t_kanban_comment, "kanban_complete": _t_kanban_complete, "skill_manage": _t_skill_manage, "execute_code": _t_execute_code, "skills_list": _t_skills_list, "skill_view": _t_skill_view, "memory": _t_memory, "todo_list": _t_todo_list, "session_search": _t_session_search, "patch": _t_patch, "read_file": _t_read_file, "write_file": _t_write_file, "search_files": _t_search_files,
                "terminal": _t_terminal, "http_get": _t_http_get, "self_status": _t_self_status}

def call(tool, args=None, session="default"):
    args = dict(args or {})
    gate_args = args
    if tool == "terminal" and isinstance(args.get("argv"), list):
        gate_args = dict(args, command=" ".join(str(x) for x in args["argv"]))
    dec = tool_gate.authorize(GATE_ALIAS.get(tool, tool), gate_args, session=session)
    if not dec.get("allow"):
        return {"ok": False, "allow": False, "reason": dec.get("reason"), "tool": tool}
    fn = NATIVE_TOOLS.get(tool)
    if fn is None: return {"ok": False, "allow": True, "reason": "native_tool_missing", "tool": tool}
    try: out = fn(**args)
    except TypeError as exc: out = {"ok": False, "error": "bad_args: " + str(exc)[:120]}
    except Exception as exc: out = {"ok": False, "error": type(exc).__name__ + ": " + str(exc)[:120]}
    out["allow"] = True; out["tool"] = tool; _log(tool, args, out); return out

if __name__ == "__main__":
    ok = call("read_file", {"path": str(ROOT / "SPARTAN_300_AGENTS.md"), "limit": 2})
    print(json.dumps({"ok": ok.get("ok"), "allow": ok.get("allow"), "lines": ok.get("lines"), "reason": ok.get("reason")}))
    st = call("self_status", {}); print(json.dumps({"ok": st.get("ok"), "allow": st.get("allow")}))
    print(json.dumps(call("self_status", {}))[:300])
