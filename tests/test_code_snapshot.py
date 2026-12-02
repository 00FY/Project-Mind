
from projectmind.memory.code_snapshot import (
    CodeSnapshot,
    FakeCodeSnapshotProvider,
    FileSystemCodeSnapshotProvider,
)


def test_fake_provider_returns_snapshot():
    provider = FakeCodeSnapshotProvider({
        "src/main.py": "print('hello')"
    })

    snapshot = provider.get_snapshot("src/main.py")

    assert snapshot == CodeSnapshot(
        file_path="src/main.py",
        content="print('hello')",
    )


def test_fake_provider_returns_none_for_missing_file():
    provider = FakeCodeSnapshotProvider({})

    assert provider.get_snapshot("missing.py") is None


def test_filesystem_provider_reads_file(tmp_path):
    source = tmp_path / "src" / "main.py"
    source.parent.mkdir()
    source.write_text("print('hello')", encoding="utf-8")

    provider = FileSystemCodeSnapshotProvider(tmp_path)

    snapshot = provider.get_snapshot("src/main.py")

    assert snapshot is not None
    assert snapshot.file_path == "src/main.py"
    assert snapshot.content == "print('hello')"


def test_filesystem_provider_returns_none_for_missing_file(tmp_path):
    provider = FileSystemCodeSnapshotProvider(tmp_path)

    assert provider.get_snapshot("missing.py") is None


def test_filesystem_provider_rejects_path_outside_project(tmp_path):
    provider = FileSystemCodeSnapshotProvider(tmp_path)

    assert provider.get_snapshot("../outside.py") is None


def test_filesystem_provider_rejects_absolute_path(tmp_path):
    provider = FileSystemCodeSnapshotProvider(tmp_path)

    outside_file = tmp_path / "outside.py"

    assert provider.get_snapshot(str(outside_file)) is None
