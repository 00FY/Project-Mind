
"""Read current repository file contents for evidence verification."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CodeSnapshot:
    """Immutable snapshot of a file at the time it was read."""

    file_path: str
    content: str


class CodeSnapshotProvider(ABC):
    """Contract for retrieving the current contents of a repository file."""

    @abstractmethod
    def get_snapshot(self, file_path: str) -> CodeSnapshot | None:
        """
        Return a snapshot for a repository-relative path.

        Return None when the file does not exist.
        """
        ...


class FileSystemCodeSnapshotProvider(CodeSnapshotProvider):
    """Reads current file contents from the local project directory."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).resolve()

        if not self.project_root.is_dir():
            raise NotADirectoryError(
                f"Project root is not a directory: {self.project_root}"
            )

    def get_snapshot(self, file_path: str) -> CodeSnapshot | None:
        relative_path = Path(file_path)

        # Only repository-relative paths are accepted.
        if relative_path.is_absolute():
            return None

        try:
            resolved_path = (self.project_root / relative_path).resolve()
            resolved_path.relative_to(self.project_root)
        except (ValueError, OSError):
            # Reject paths that escape the project root.
            return None

        if not resolved_path.is_file():
            return None

        content = resolved_path.read_text(encoding="utf-8")

        return CodeSnapshot(
            file_path=resolved_path.relative_to(self.project_root).as_posix(),
            content=content,
        )


class FakeCodeSnapshotProvider(CodeSnapshotProvider):
    """In-memory snapshot provider for unit tests."""

    def __init__(self, files: dict[str, str] | None = None):
        self.files = dict(files or {})

    def get_snapshot(self, file_path: str) -> CodeSnapshot | None:
        content = self.files.get(file_path)

        if content is None:
            return None

        return CodeSnapshot(
            file_path=file_path,
            content=content,
        )
