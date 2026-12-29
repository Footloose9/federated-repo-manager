"""Batch progress is cumulative across resumable chunks, not per-run."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Scripts"))

import run_estate_batch  # noqa: E402


def test_progress_roundtrip_and_cumulative(tmp_path):
    path = str(tmp_path / "progress.json")
    run_estate_batch._write_progress(path, "batch_test", "cursor-a", 128657)

    state = run_estate_batch._read_progress(path)
    assert state["batch"] == "batch_test"
    assert state["cursor"] == "cursor-a"
    assert state["registered_total"] == 128657

    # A resumed 5,000-file chunk must carry the baseline forward.
    cumulative = state["registered_total"] + 5000
    run_estate_batch._write_progress(path, "batch_test", "cursor-b", cumulative)

    assert run_estate_batch._read_progress(path)["registered_total"] == 133657