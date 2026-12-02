"""Tests for the Code Intelligence service."""

import subprocess
from pathlib import Path

import pytest
from projectmind.code_intelligence.service import CodeIntelligenceService


def git(root: Path, *args: str) -> str:
    """Run Git commands for test repository setup."""
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def create_git_repo(tmp_path: Path) -> Path:
    """Create a temporary Git repository with an initial commit."""
    root = tmp_path / "project"
    root.mkdir()

    git(root, "init")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test User")

    (root / "existing.py").write_text(
        "def original():\n    return True\n",
        encoding="utf-8",
    )
    (root / "deleted.py").write_text(
        "def remove_me():\n    pass\n",
        encoding="utf-8",
    )
    (root / "rename_source.py").write_text(
        "def rename_me():\n    return 10\n",
        encoding="utf-8",
    )

    git(root, "add", ".")
    git(root, "commit", "-m", "Initial commit")

    return root


def test_detects_added_modified_deleted_and_renamed_files(
    tmp_path: Path,
) -> None:
    root = create_git_repo(tmp_path)
    baseline = git(root, "rev-parse", "HEAD")

    (root / "existing.py").write_text(
        "def updated():\n    return False\n",
        encoding="utf-8",
    )

    (root / "new_file.py").write_text(
        "def new_function():\n    pass\n",
        encoding="utf-8",
    )

    (root / "deleted.py").unlink()

    (root / "rename_source.py").rename(root / "renamed_file.py")

    git(root, "add", "-A")
    git(root, "commit", "-m", "Update project files")

    service = CodeIntelligenceService(root)
    changes = service.get_git_changes(baseline)

    changes_by_path = {change.file_path: change for change in changes}

    assert changes_by_path["existing.py"].change_type == "modified"
    assert changes_by_path["new_file.py"].change_type == "added"
    assert changes_by_path["deleted.py"].change_type == "deleted"
    assert changes_by_path["renamed_file.py"].change_type == "renamed"

    assert changes_by_path["existing.py"].additions >= 1
    assert changes_by_path["existing.py"].deletions >= 1

    for change in changes:
        assert change.commit_hash
        assert change.commit_message == "Update project files"
        assert change.timestamp is not None


def test_returns_empty_list_when_no_changes_exist(
    tmp_path: Path,
) -> None:
    root = create_git_repo(tmp_path)
    baseline = git(root, "rev-parse", "HEAD")

    service = CodeIntelligenceService(root)

    assert service.get_git_changes(baseline) == []


def test_invalid_commit_reference_raises_runtime_error(
    tmp_path: Path,
) -> None:
    root = create_git_repo(tmp_path)
    service = CodeIntelligenceService(root)

    with pytest.raises(RuntimeError):
        service.get_git_changes("invalid-commit-reference")


def test_git_changes_include_commit_metadata(
    tmp_path: Path,
) -> None:
    root = create_git_repo(tmp_path)
    baseline = git(root, "rev-parse", "HEAD")

    (root / "existing.py").write_text(
        "def changed():\n    return 123\n",
        encoding="utf-8",
    )

    git(root, "add", "existing.py")
    git(root, "commit", "-m", "Change existing function")

    service = CodeIntelligenceService(root)
    changes = service.get_git_changes(baseline)

    assert len(changes) == 1
    assert changes[0].file_path == "existing.py"
    assert changes[0].commit_message == "Change existing function"
    assert changes[0].commit_hash == git(root, "rev-parse", "HEAD")
