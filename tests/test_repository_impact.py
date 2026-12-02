
from datetime import datetime, timezone

import pytest

from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository


@pytest.fixture
def repository(tmp_path):
    repo = MemoryRepository(tmp_path / "test_projectmind.db")
    try:
        yield repo
    finally:
        repo.close()


def add_evidenced_memory(
    repository,
    memory_id,
    evidence_id,
    file_path,
    status=MemoryStatus.ACTIVE,
):
    repository.create_evidence(
        Evidence(
            id=evidence_id,
            kind=EvidenceKind.CODE,
            file_path=file_path,
            description=f"Evidence for {memory_id}",
        )
    )
    now = datetime.now(timezone.utc)
    repository.create_memory(
        Memory(
            id=memory_id,
            type=MemoryType.FACT,
            content=f"Evidence-backed memory {memory_id}",
            importance=0.5,
            confidence=0.9,
            status=status,
            created_at=now,
            updated_at=now,
            evidence=[evidence_id],
        )
    )


def test_repoint_evidence_path_moves_file_and_preserves_memory_status(
    repository,
):
    add_evidenced_memory(
        repository,
        memory_id="M_REPOINT",
        evidence_id="E_REPOINT",
        file_path="src/auth.py",
        status=MemoryStatus.STALE,
    )

    changed_ids = repository.repoint_evidence_paths(
        "src/auth.py",
        "src/security.py",
    )

    assert changed_ids == ["E_REPOINT"]

    evidence = repository.get_evidence("E_REPOINT")
    memory = repository.get_memory("M_REPOINT")

    assert evidence.file_path == "src/security.py"
    assert memory.status == MemoryStatus.STALE

    # Lookup should now find the memory at the new path.
    results = repository.find_memories_by_exact_file(
        "src/security.py"
    )

    assert results == [
        ("M_REPOINT", "E_REPOINT", "src/security.py")
    ]


def test_repoint_evidence_paths_moves_directory_contents(
    repository,
):
    add_evidenced_memory(
        repository,
        "M_DIR",
        "E_DIR",
        "src/auth",
    )

    add_evidenced_memory(
        repository,
        "M_FILE",
        "E_FILE",
        "src/auth/login.py",
    )

    add_evidenced_memory(
        repository,
        "M_NESTED",
        "E_NESTED",
        "src/auth/services/token.py",
    )

    add_evidenced_memory(
        repository,
        "M_OTHER",
        "E_OTHER",
        "src/authentication/login.py",
    )

    changed_ids = repository.repoint_evidence_paths(
        "src/auth",
        "src/security",
    )

    assert changed_ids == [
        "E_DIR",
        "E_FILE",
        "E_NESTED",
    ]

    assert (
        repository.get_evidence("E_DIR").file_path
        == "src/security"
    )

    assert (
        repository.get_evidence("E_FILE").file_path
        == "src/security/login.py"
    )

    assert (
        repository.get_evidence("E_NESTED").file_path
        == "src/security/services/token.py"
    )

    # Similar directory names must not be changed.
    assert (
        repository.get_evidence("E_OTHER").file_path
        == "src/authentication/login.py"
    )


def test_repoint_evidence_paths_allows_path_collisions(
    repository,
):
    add_evidenced_memory(
        repository,
        "M_OLD",
        "E_OLD",
        "src/auth.py",
    )

    add_evidenced_memory(
        repository,
        "M_EXISTING",
        "E_EXISTING",
        "src/security.py",
    )

    changed_ids = repository.repoint_evidence_paths(
        "src/auth.py",
        "src/security.py",
    )

    assert changed_ids == ["E_OLD"]

    assert (
        repository.get_evidence("E_OLD").file_path
        == "src/security.py"
    )

    assert (
        repository.get_evidence("E_EXISTING").file_path
        == "src/security.py"
    )


def test_repoint_evidence_paths_returns_empty_when_no_match(
    repository,
):
    changed_ids = repository.repoint_evidence_paths(
        "src/missing.py",
        "src/new.py",
    )

    assert changed_ids == []
