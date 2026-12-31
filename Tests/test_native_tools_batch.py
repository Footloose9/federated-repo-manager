"""R322.6 tests: native execute_code, skills_list/skill_view, memory, todo_list, session_search, parity."""
import importlib.util, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(n, rel):
    s = importlib.util.spec_from_file_location(n, ROOT / rel); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
nt = _load("native_tools_b", "Core/native_tools.py"); np_ = _load("native_parity_b", "Core/native_parity.py")
sys.path.insert(0, str(ROOT / "engine_state")); import prompt_integrity as pi

def test_execute_code_runs(tmp_path):
    r = nt._t_execute_code("print(6*7)")
    assert r["ok"] is True and "42" in r["stdout"]

def test_skills_list_and_view():
    r = nt._t_skills_list(); assert r["ok"] is True and isinstance(r["skills"], list)
    if r["skills"]:
        v = nt._t_skill_view(name=r["skills"][0]); assert v["ok"] is True and v["text"]

def test_memory_roundtrip_is_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(nt, "_MEM", tmp_path / "mem.json")
    assert nt._t_memory("add", "hello note")["count"] == 1
    assert nt._t_memory("search", query="hello")["entries"][0]["content"] == "hello note"

def test_todo_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(nt, "_TODO", tmp_path / "todo.json")
    nt._t_todo_list("add", "ship R322.6")
    assert nt._t_todo_list("list")["items"][-1]["item"] == "ship R322.6"

def test_session_search_finds_in_estate():
    r = nt._t_session_search(query="R322.6", limit=5); assert r["ok"] is True and isinstance(r["hits"], list)

def test_batch_tools_native_in_parity():
    m = np_.matrix(pi.TOOL_ALLOWLIST)
    for t in ("execute_code", "skills_list", "skill_view", "memory", "todo_list", "session_search"):
        assert m[t]["status"] == "native" and callable(nt.NATIVE_TOOLS.get(t)), t
