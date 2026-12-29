"""The census must not count generated/tool directories as estate content."""

from Core.recomposition.estate_census import count_dir


def test_count_dir_skips_generated_tool_dirs(tmp_path):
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

    stats = count_dir(tmp_path, budget=10.0, cap=1000)

    assert stats["files"] == 1
    assert stats["bytes"] == 1