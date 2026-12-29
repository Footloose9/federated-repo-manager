"""R282 bulk runner: a bounded chunk stops on budget, not on exhaustion."""

from types import SimpleNamespace

from Core.recomposition.estate_assimilation import Batch, run_batch


def _fake_assimilate(engine, roots, candidates=None, verbose=False):
    return {"dup_hash": 0, "empty": 0, "unreadable": 0}


def test_run_batch_stops_on_max_total_files(tmp_path, monkeypatch):
    for name in ("a.md", "b.md", "c.md", "d.md", "e.md"):
        (tmp_path / name).write_text("x", encoding="utf-8")

    calls = []

    def after_slice(entry):
        calls.append(entry["files"])

    monkeypatch.setattr(
        "Core.recomposition.estate_assimilation.assimilate", _fake_assimilate
    )
    engine = SimpleNamespace(_assimilation_store={}, _persistence=None)
    batch = Batch("test_budget", (str(tmp_path),), max_files=2, max_bytes=10**9)

    manifest = run_batch(
        engine, batch, log=lambda *a, **k: None,
        max_slices=10, max_total_files=3, after_slice=after_slice,
    )

    assert manifest["files_seen"] == 3
    assert manifest["budget_stop"] is True
    assert manifest["completed"] is False
    assert calls == [2, 1]