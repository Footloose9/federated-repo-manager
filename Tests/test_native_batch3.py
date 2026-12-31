"""R322.7 tests: native cron/process/kanban/skill_manage + parity."""
import importlib.util, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(n, rel):
    s = importlib.util.spec_from_file_location(n, ROOT / rel); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
nt = _load("nt_b3", "Core/native_tools.py"); np_ = _load("np_b3", "Core/native_parity.py")
sys.path.insert(0, str(ROOT / "engine_state")); import prompt_integrity as pi

def test_cron_store(tmp_path, monkeypatch):
    monkeypatch.setattr(nt, "_JOBS", tmp_path / "jobs.json")
    r = nt._t_cronjob_manage("create", name="t", schedule="daily", script="x.py"); jid = r["jobs"][-1]["job_id"]
    assert any(j["job_id"] == jid for j in nt._t_cronjob_manage("list")["jobs"])
    nt._t_cronjob_manage("pause", job_id=jid); assert nt._t_cronjob_manage("list")["jobs"][-1]["enabled"] is False

def test_process_list():
    r = nt._t_process_manage("list"); assert r["ok"] is True and isinstance(r["processes"], list)

def test_kanban_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(nt, "_KAN", tmp_path / "k.json")
    tid = nt._t_kanban_create(title="t1", body="b")["task_id"]
    assert nt._t_kanban_list()["tasks"][0]["id"] == tid
    assert nt._t_kanban_comment(task_id=tid, body="note")["ok"] is True
    assert nt._t_kanban_complete(task_id=tid, summary="done")["ok"] is True
    assert nt._t_kanban_show(task_id=tid)["task"]["comments"][0]["body"] == "note"

def test_skill_manage_create(tmp_path, monkeypatch):
    monkeypatch.setattr(nt, "_SKROOT", tmp_path / "Skills")
    r = nt._t_skill_manage("create", name="Demo Skill", content="# demo\n"); assert r["ok"] is True and Path(r["path"]).is_file()
    assert "demo" in Path(r["path"]).read_text()
    assert nt._t_skill_manage("write_file", name="demo-skill", file_path="refs/a.md", content="x")["ok"] is True

def test_parity_native_counts():
    m = np_.matrix(pi.TOOL_ALLOWLIST)
    for t in ("cronjob_manage", "process_manage", "kanban_list", "kanban_show", "kanban_create", "kanban_comment", "kanban_complete", "skill_manage"):
        assert m[t]["status"] == "native" and callable(nt.NATIVE_TOOLS.get(t)), t
    assert np_.summary(pi.TOOL_ALLOWLIST)["native_pct"] >= 60
