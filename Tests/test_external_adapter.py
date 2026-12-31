"""Tests for the R322.3 external gate adapter + fail-closed client."""
import importlib.util, json, threading, urllib.request, urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(n, rel):
    s = importlib.util.spec_from_file_location(n, ROOT / rel); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
ea = _load("ext_adapter_t", "Core/external_adapter.py"); cl = _load("fu_gate_client_t", "Scripts/arm/fu_gate_client.py")

def _srv():
    s = ea.make_server(0, "127.0.0.1"); threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, "http://127.0.0.1:%d" % s.server_address[1]

def test_health_and_allow(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "LEDGER", tmp_path / "l.jsonl")
    s, url = _srv()
    try:
        assert json.loads(urllib.request.urlopen(url + "/gate/health").read())["ok"] is True
        d = cl.authorize("read_file", {"path": str(ROOT / "SPARTAN_300_AGENTS.md")}, url=url)
        assert d["allow"] is True and d["reason"] == "ordinary_use_unaffected"
        rows = [json.loads(x) for x in (tmp_path / "l.jsonl").read_text().splitlines()]
        assert rows[-1]["allow"] is True and rows[-1]["tool"] == "read_file"
    finally: s.shutdown()

def test_protected_denied_with_403(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "LEDGER", tmp_path / "l.jsonl")
    s, url = _srv()
    try:
        d = cl.authorize("terminal", {"command": "git push origin main"}, url=url)
        assert d["allow"] is False and d["reason"] in ("protected_requires_approval", "prompt_integrity_kill_switch")
    finally: s.shutdown()

def test_unknown_tool_denied(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "LEDGER", tmp_path / "l.jsonl"); s, url = _srv()
    try: assert cl.authorize("evil_tool", {}, url=url)["allow"] is False
    finally: s.shutdown()

def test_client_fails_closed_when_gate_down():
    d = cl.authorize("read_file", {"path": "x"}, url="http://127.0.0.1:9")
    assert d["allow"] is False and d["reason"] == "gate_service_unreachable"
