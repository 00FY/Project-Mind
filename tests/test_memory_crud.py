from datetime import datetime, timezone

import pytest

from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.models import Memory, utc_now
from projectmind.memory.repository import MemoryRepository


def create_test_memory(
    memory_id: str = "M001",
    evidence_ids: list[str] | None = None,
) -> Memory:
    """
    Create a reusable Memory object for repository tests.
    """

    now = datetime.now(timezone.utc)

    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content="ProjectMind uses SQLite for persistent project memory.",
        importance=0.5,
        confidence=0.95,
        status=MemoryStatus.ACTIVE,
        created_at=now,
        updated_at=now,
        last_verified_at=now,
        observed_at_commit="a81f23c",
        valid_from=now,
        valid_until=None,
        evidence=evidence_ids or [],
        related_entities=["SQLite", "memory"],
    )


def create_test_evidence(
    evidence_id: str = "E001",
) -> Evidence:
    """
    Create a reusable Evidence object for repository tests.
    """

    return Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path="memory/repository.py",
        symbol="MemoryRepository",
        commit="a81f23c",
        line_start=15,
        line_end=32,
        description="SQLite connection and memory persistence implementation.",
    )


# ================================================================
# DATABASE INITIALIZATION
# ================================================================


def test_repository_creates_database(tmp_path):
    """
    The repository should automatically create the SQLite database.
    """

    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        assert db_path.exists()

        tables = repository._connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            ORDER BY name
            """
        ).fetchall()

        table_names = {
            row["name"]
            for row in tables
        }

    assert "memories" in table_names
    assert "evidence" in table_names
    assert "memory_evidence" in table_names


# ================================================================
# MEMORY CREATE / READ
# ================================================================


def test_create_and_get_memory(tmp_path):
    """
    A created memory should be retrievable from SQLite.
    """

    db_path = tmp_path / "projectmind.db"

    memory = create_test_memory()

    with MemoryRepository(db_path) as repository:
        created = repository.create_memory(memory)
        retrieved = repository.get_memory("M001")

    assert created.id == "M001"
    assert retrieved.id == "M001"
    assert retrieved.content == memory.content
    assert retrieved.type == MemoryType.FACT
    assert retrieved.status == MemoryStatus.ACTIVE
    assert retrieved.confidence == 0.95


def test_list_memories(tmp_path):
    """
    The repository should return all stored memories.
    """

    db_path = tmp_path / "projectmind.db"

    memory_one = create_test_memory("M001")
    memory_two = create_test_memory("M002")

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory_one)
        repository.create_memory(memory_two)

        memories = repository.list_memories()

    assert len(memories) == 2
    assert memories[0].id == "M001"
    assert memories[1].id == "M002"


# ================================================================
# MEMORY UPDATE
# ================================================================


def test_update_memory(tmp_path):
    """
    Updating a memory should persist the new values.
    """

    db_path = tmp_path / "projectmind.db"

    memory = create_test_memory()

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)

        updated_memory = memory.model_copy(
            update={
                "content": (
                    "ProjectMind uses PostgreSQL for persistent "
                    "project memory."
                ),
                "status": MemoryStatus.HISTORICAL,
            }
        )

        repository.update_memory(updated_memory)

        retrieved = repository.get_memory("M001")

    assert retrieved.content == (
        "ProjectMind uses PostgreSQL for persistent "
        "project memory."
    )
    assert retrieved.status == MemoryStatus.HISTORICAL


# ================================================================
# MEMORY DELETE
# ================================================================


def test_delete_memory(tmp_path):
    """
    Deleting a memory should remove it from SQLite.
    """

    db_path = tmp_path / "projectmind.db"

    memory = create_test_memory()

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)
        repository.delete_memory("M001")

        with pytest.raises(KeyError):
            repository.get_memory("M001")


# ================================================================
# EVIDENCE CREATE / READ
# ================================================================


def test_create_and_get_evidence(tmp_path):
    """
    Evidence should be persisted and retrievable.
    """

    db_path = tmp_path / "projectmind.db"

    evidence = create_test_evidence()

    with MemoryRepository(db_path) as repository:
        created = repository.create_evidence(evidence)
        retrieved = repository.get_evidence("E001")

    assert created.id == "E001"
    assert retrieved.id == "E001"
    assert retrieved.kind == EvidenceKind.CODE
    assert retrieved.file_path == "memory/repository.py"
    assert retrieved.symbol == "MemoryRepository"
    assert retrieved.commit == "a81f23c"


def test_list_evidence(tmp_path):
    """
    The repository should return all stored evidence records.
    """

    db_path = tmp_path / "projectmind.db"

    evidence_one = create_test_evidence("E001")
    evidence_two = create_test_evidence("E002")

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence_one)
        repository.create_evidence(evidence_two)

        evidence_records = repository.list_evidence()

    assert len(evidence_records) == 2
    assert evidence_records[0].id == "E001"
    assert evidence_records[1].id == "E002"


# ================================================================
# EVIDENCE UPDATE
# ================================================================


def test_update_evidence(tmp_path):
    """
    Updating evidence should persist the new values.
    """

    db_path = tmp_path / "projectmind.db"

    evidence = create_test_evidence()

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence)

        updated_evidence = evidence.model_copy(
            update={
                "file_path": "memory/models.py",
                "symbol": "Memory",
            }
        )

        repository.update_evidence(updated_evidence)

        retrieved = repository.get_evidence("E001")

    assert retrieved.file_path == "memory/models.py"
    assert retrieved.symbol == "Memory"


# ================================================================
# EVIDENCE DELETE
# ================================================================


def test_delete_evidence(tmp_path):
    """
    Deleting evidence should remove it from SQLite.
    """

    db_path = tmp_path / "projectmind.db"

    evidence = create_test_evidence()

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence)
        repository.delete_evidence("E001")

        with pytest.raises(KeyError):
            repository.get_evidence("E001")


# ================================================================
# MEMORY â†” EVIDENCE
# ================================================================


def test_memory_evidence_relationship(tmp_path):
    """
    A memory should preserve its evidence IDs when stored
    and retrieved.
    """

    db_path = tmp_path / "projectmind.db"

    evidence = create_test_evidence("E001")
    memory = create_test_memory(
        "M001",
        evidence_ids=["E001"],
    )

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence)
        repository.create_memory(memory)

        retrieved = repository.get_memory("M001")

    assert retrieved.evidence == ["E001"]


def test_memory_can_have_multiple_evidence_records(tmp_path):
    """
    A memory can be supported by multiple evidence records.
    """

    db_path = tmp_path / "projectmind.db"

    evidence_one = create_test_evidence("E001")
    evidence_two = create_test_evidence("E002")

    memory = create_test_memory(
        "M001",
        evidence_ids=["E001", "E002"],
    )

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence_one)
        repository.create_evidence(evidence_two)
        repository.create_memory(memory)

        retrieved = repository.get_memory("M001")

    assert retrieved.evidence == ["E001", "E002"]


def test_memory_requires_existing_evidence(tmp_path):
    """
    A memory cannot reference evidence that does not exist.
    """

    db_path = tmp_path / "projectmind.db"

    memory = create_test_memory(
        "M001",
        evidence_ids=["E999"],
    )

    with MemoryRepository(db_path) as repository:
        with pytest.raises(ValueError):
            repository.create_memory(memory)


def test_update_memory_evidence_relationship(tmp_path):
    """
    Updating a memory should replace its evidence relationships.
    """

    db_path = tmp_path / "projectmind.db"

    evidence_one = create_test_evidence("E001")
    evidence_two = create_test_evidence("E002")

    memory = create_test_memory(
        "M001",
        evidence_ids=["E001"],
    )

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence_one)
        repository.create_evidence(evidence_two)
        repository.create_memory(memory)

        updated_memory = memory.model_copy(
            update={
                "evidence": ["E001", "E002"],
            }
        )

        repository.update_memory(updated_memory)

        retrieved = repository.get_memory("M001")

    assert retrieved.evidence == ["E001", "E002"]


# ================================================================
# PERSISTENCE ACROSS REPOSITORY INSTANCES
# ================================================================


def test_memory_persists_after_repository_reopens(tmp_path):
    """
    Data must survive closing and reopening the repository.

    This is the most important test proving that the memory is
    actually persistent rather than existing only in Python memory.
    """

    db_path = tmp_path / "projectmind.db"

    memory = create_test_memory()

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)

    with MemoryRepository(db_path) as repository:
        retrieved = repository.get_memory("M001")

    assert retrieved.id == "M001"
    assert retrieved.content == memory.content
    assert retrieved.status == MemoryStatus.ACTIVE


def test_temporal_fields_persist_after_repository_reopens(tmp_path):
    db_path = tmp_path / "projectmind.db"

    created_at = datetime(2026, 9, 20, 10, 0, 0, tzinfo=timezone.utc)
    updated_at = datetime(2026, 9, 20, 11, 0, 0, tzinfo=timezone.utc)
    last_verified_at = datetime(2026, 9, 20, 12, 0, 0, tzinfo=timezone.utc)
    valid_from = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    valid_until = datetime(2026, 9, 30, 23, 59, 59, tzinfo=timezone.utc)

    memory = Memory(
        id="M_TEMPORAL",
        type=MemoryType.FACT,
        content="The project uses SQLite.",
        created_at=created_at,
        updated_at=updated_at,
        last_verified_at=last_verified_at,
        observed_at_commit="abc123",
        valid_from=valid_from,
        valid_until=valid_until,
    )

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)

    with MemoryRepository(db_path) as repository:
        retrieved = repository.get_memory("M_TEMPORAL")

    assert retrieved.created_at == created_at
    assert retrieved.updated_at == updated_at
    assert retrieved.last_verified_at == last_verified_at
    assert retrieved.observed_at_commit == "abc123"
    assert retrieved.valid_from == valid_from
    assert retrieved.valid_until == valid_until

def test_create_memory_rejects_missing_evidence(tmp_path):
    now = utc_now()

    memory = Memory(
        id="M_INVALID",
        type=MemoryType.FACT,
        content="Project uses SQLite",
        importance=0.5,
        confidence=0.9,
        created_at=now,
        updated_at=now,
        evidence=["E999"],
    )

    with MemoryRepository(tmp_path / "test.db") as repository:
        with pytest.raises(ValueError, match="missing evidence"):
            repository.create_memory(memory)

        with pytest.raises(KeyError):
            repository.get_memory("M_INVALID")

def test_update_memory_rejects_missing_evidence(tmp_path):
    now = utc_now()

    memory = Memory(
        id="M001",
        type=MemoryType.FACT,
        content="Project uses SQLite",
        importance=0.5,
        confidence=0.9,
        created_at=now,
        updated_at=now,
    )

    with MemoryRepository(tmp_path / "test.db") as repository:
        repository.create_memory(memory)

        invalid_update = memory.model_copy(
            update={"evidence": ["E999"]}
        )

        with pytest.raises(ValueError, match="missing evidence"):
            repository.update_memory(invalid_update)

        saved_memory = repository.get_memory("M001")
        assert saved_memory.evidence == []