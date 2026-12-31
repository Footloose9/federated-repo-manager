"""Tests for R323 estate denaming / content index (isolated temp store)."""
import importlib.util, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def _load():
    s = importlib.util.spec_from_file_location("ed_t", ROOT / "Scripts/arm/estate_dename.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
ed = _load()

def _iso(tmp_path, monkeypatch):
    monkeypatch.setattr(ed, "STORE", tmp_path / "obj"); monkeypatch.setattr(ed, "INDEX", tmp_path / "index.jsonl")

def test_index_dedupes_by_hash_and_titles_from_content(tmp_path, monkeypatch):
    _iso(tmp_path, monkeypatch)
    a = tmp_path / "old_dir_a"; b = tmp_path / "old_dir_b"; a.mkdir(); b.mkdir()
    (a / "weird-old-name.md").write_text("# The Real Title\nalpha beta gamma", encoding="utf-8")
    (b / "another_name.md").write_text("# The Real Title\nalpha beta gamma", encoding="utf-8")
    (b / "other.md").write_text("# Different doc\ndelta", encoding="utf-8")
    st = ed.index_roots([str(a), str(b)])
    assert st["new_objects"] == 2 and st["dupes"] == 1 and st["index_rows"] == 2
    hits = ed.search("alpha")
    assert len(hits) == 1 and hits[0]["title"] == "The Real Title"
    d = [json.loads(l) for l in (tmp_path / "index.jsonl").read_text().splitlines()]
    assert len([x for x in d if len(x["paths"]) == 2]) == 1
    assert all((tmp_path / "obj" / x["sha256"][:2] / x["sha256"]).is_file() for x in d)

def test_search_requires_all_words_and_stats(tmp_path, monkeypatch):
    _iso(tmp_path, monkeypatch)
    a = tmp_path / "r"; a.mkdir(); (a / "x.md").write_text("# Foo\nbar baz", encoding="utf-8")
    ed.index_roots([str(a)])
    assert ed.search("foo baz") and not ed.search("foo missingword")
    s = ed.stats(); assert s["objects"] == 1
