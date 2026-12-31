"""Tests for the journalist canary-document kit and alert push (R316/R317)."""
import importlib.util, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
ck = _load("canary_kit_t", "Scripts/arm/canary_kit.py")

def test_issue_and_list(tmp_path):
    d1 = ck.issue("embargo draft", note="to source A", base=tmp_path)
    d2 = ck.issue("expense sheet", note="to B", base=tmp_path)
    assert d1["token"].startswith("FU-DOC-") and d1["id"] != d2["id"]
    assert len(ck.list_docs(base=tmp_path)) == 2

def test_embed_and_scan_text(tmp_path):
    d = ck.issue("draft", base=tmp_path)
    wm = ck.embed("SECRET DRAFT BODY", d["token"])
    assert "SECRET DRAFT BODY" in wm and d["token"] in wm
    hits = ck.scan_text(wm, base=tmp_path)
    assert [h["id"] for h in hits] == [d["id"]]
    assert ck.scan_text("unrelated text", base=tmp_path) == []

def test_embed_hidden_zero_width_code(tmp_path):
    d = ck.issue("draft", base=tmp_path)
    zw = ck.embed("body", d["token"]).split("Ref: ")[1].split("\n")[1]
    assert set(zw) <= {"\u200b", "\u200c"} and len(zw) == 64

def test_scan_paths_records_detections(tmp_path):
    d = ck.issue("leak bait", base=tmp_path)
    p = tmp_path / "ledger.jsonl"; p.write_text('{"path":"/x?ref=' + d["token"] + '"}\n', encoding="utf-8")
    hits = ck.scan_paths([p], base=tmp_path)
    assert len(hits) == 1 and hits[0]["id"] == d["id"] and hits[0]["kind"] == "token_in_file"
    rows = [json.loads(l) for l in (tmp_path / "detections.jsonl").read_text().splitlines()]
    assert rows[0]["id"] == d["id"]

def test_scan_paths_no_record_option(tmp_path):
    d = ck.issue("t", base=tmp_path)
    p = tmp_path / "f.txt"; p.write_text(d["token"], encoding="utf-8")
    hits = ck.scan_paths([p], base=tmp_path, record=False)
    assert len(hits) == 1 and not (tmp_path / "detections.jsonl").exists()

def test_issue_requires_label(tmp_path):
    try:
        ck.issue("", base=tmp_path); assert False
    except ValueError:
        pass
