from pathlib import Path

from projectmind.code_intelligence.service import CodeIntelligenceService


def test_file_summary_handles_deleted_file(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()

    source = root / "sample.py"
    source.write_text(
        "def hello():\n    return 'hello'\n",
        encoding="utf-8",
    )

    service = CodeIntelligenceService(root)
    service.index_project(str(root))

    source.unlink()

    summary = service.get_file_summary("sample.py")

    assert summary.path == "sample.py"
    assert summary.language == "python"
    assert summary.last_modified is None
    assert "hello" in summary.functions


def test_related_code_uses_indexed_source_snapshot(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()

    source = root / "sample.py"
    source.write_text(
        "def original_function():\n    return 'original'\n",
        encoding="utf-8",
    )

    service = CodeIntelligenceService(root)
    service.index_project(str(root))

    # Change the disk file without re-indexing.
    source.write_text(
        "def completely_different_function():\n    return 'changed'\n",
        encoding="utf-8",
    )

    results = service.get_related_code("original_function")

    assert len(results) == 1
    assert "original" in results[0].content
    assert "changed" not in results[0].content


def test_related_code_returns_empty_for_nonpositive_limit(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()

    service = CodeIntelligenceService(root)

    assert service.get_related_code("anything", limit=0) == []
    assert service.get_related_code("anything", limit=-1) == []
