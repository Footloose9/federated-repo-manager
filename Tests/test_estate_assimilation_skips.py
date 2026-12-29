"""Assimilation enumeration must not ingest generated/tool directories."""

from Core.recomposition.estate_assimilation import Batch, enumerate_batch


def test_enumerate_skips_generated_tool_dirs(tmp_path):
    (tmp_path / "keep.md").write_text("x", encoding="utf-8")
    for name, child in (
        (".gradle", "build.gradle"),
        (".pytest_cache", "CACHE"),
        (".m2", "store"),
        (".npm", "cache"),
        (".idea", "workspace.xml"),
    ):
        directory = tmp_path / name
        directory.mkdir()
        (directory / child).write_text("x", encoding="utf-8")

    paths, stats = enumerate_batch(
        Batch("test_skip", (str(tmp_path),), max_files=100, max_bytes=10**9)
    )

    assert str(tmp_path / "keep.md") in paths
    assert all(
        not any(part in p for part in (".gradle", ".pytest_cache", ".m2", ".npm", ".idea"))
        for p in paths
    )
    assert stats["invisible_dir"] >= 5