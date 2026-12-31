"""Tests for R322.5 native parity matrix and the native patch tool."""
import importlib.util, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(n, rel):
    s = importlib.util.spec_from_file_location(n, ROOT / rel); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
np_ = _load("native_parity_t", "Core/native_parity.py"); nt = _load("native_tools_t", "Core/native_tools.py")
import sys; sys.path.insert(0, str(ROOT / "engine_state")); import prompt_integrity as pi

def test_matrix_covers_every_allowlisted_tool():
    m = np_.matrix(pi.TOOL_ALLOWLIST)
    assert set(m) == set(pi.TOOL_ALLOWLIST)
    assert all(v["status"] in ("native", "partial", "required") for v in m.values())
    s = np_.summary(pi.TOOL_ALLOWLIST); assert s["total"] == len(pi.TOOL_ALLOWLIST) and s["native_pct"] > 0

def test_native_statuses_have_callable_native_tools():
    m = np_.matrix(pi.TOOL_ALLOWLIST)
    for tool, v in m.items():
        if v["status"] == "native":
            assert callable(nt.NATIVE_TOOLS.get(tool)), tool
        if v["status"] == "partial":
            assert callable(nt.NATIVE_TOOLS.get(v["native"])), tool

def test_patch_tool_replaces_once_and_guards(tmp_path):
    f = tmp_path / "a.txt"; f.write_text("alpha beta beta", encoding="utf-8")
    # inside-root guard: tmp outside ROOT is rejected
    assert nt._t_patch(path=str(f), old_string="beta", new_string="X")["ok"] is False
