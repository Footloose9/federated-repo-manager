"""Tests for the R322.2 native agent loop."""
import importlib.util, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(name, rel):
    s = importlib.util.spec_from_file_location(name, ROOT / rel); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
na = _load("native_agent_t", "Core/native_agent.py"); nt = _load("native_tools_t", "Core/native_tools.py")

def test_plan_runs_gated_steps_and_chains_evidence(tmp_path):
    log = tmp_path / "runs.jsonl"
    r1 = na.run_plan({"task_id": "t1", "steps": [{"tool": "read_file", "args": {"path": str(ROOT / "SPARTAN_300_AGENTS.md"), "limit": 1}}]}, run_log=log)
    assert r1["ok"] is True and r1["prev"] == "genesis"
    r2 = na.run_plan({"task_id": "t2", "steps": [{"tool": "search_files", "args": {"pattern": "R322", "path": str(ROOT / "Core"), "limit": 2}}]}, run_log=log)
    lines = [json.loads(l) for l in log.read_text().splitlines()]
    assert len(lines) == 2 and lines[1]["prev"] != "genesis" and lines[0]["prev"] == "genesis"

def test_protected_step_denied_and_stops(tmp_path):
    log = tmp_path / "runs.jsonl"
    r = na.run_plan({"task_id": "t3", "steps": [
        {"tool": "terminal", "args": {"argv": ["git", "push", "origin", "main"]}},
        {"tool": "read_file", "args": {"path": str(ROOT / "SPARTAN_300_AGENTS.md"), "limit": 1}}]}, run_log=log)
    assert r["ok"] is False and r["steps_run"] == 1 and r["steps"][0]["allow"] is False
    assert r["steps"][0]["reason"] in ("protected_requires_approval", "prompt_integrity_kill_switch")

def test_continue_on_error_runs_rest(tmp_path):
    log = tmp_path / "runs.jsonl"
    r = na.run_plan({"task_id": "t4", "continue_on_error": True, "steps": [
        {"tool": "not_a_tool", "args": {}},
        {"tool": "read_file", "args": {"path": str(ROOT / "SPARTAN_300_AGENTS.md"), "limit": 1}}]}, run_log=log)
    assert r["ok"] is False and r["steps_run"] == 2 and r["steps"][1]["ok"] is True

def test_selftest_passes(monkeypatch, tmp_path):
    monkeypatch.setenv("TEMP", str(tmp_path)); assert na.selftest() == 0
