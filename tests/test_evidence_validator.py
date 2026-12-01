import pytest
from datetime import datetime, timezone

from projectmind.memory.enums import MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.evidence_validator import EvidenceValidator
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository


def create_memory(memory_id: str, evidence_ids: list[str]) -> Memory:
    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content="The project uses SQLite.",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        evidence=evidence_ids,
    )


def create_evidence(evidence_id: str) -> Evidence:
    return Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path="memory/repository.py",
        description="Repository implementation.",
    )


def test_memory_with_existing_evidence_is_valid(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        evidence = create_evidence("E001")
        repository.create_evidence(evidence)

        memory = create_memory("M001", ["E001"])

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is True
        assert result.missing_evidence == []
        assert result.messages == []


def test_memory_with_missing_evidence_is_invalid(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        memory = create_memory("M001", ["E999"])

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is False
        assert result.missing_evidence == ["E999"]
        assert len(result.messages) == 1


def test_memory_with_multiple_evidence_records(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(create_evidence("E001"))
        repository.create_evidence(create_evidence("E002"))

        memory = create_memory(
            "M001",
            ["E001", "E002"],
        )

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is True
        assert result.missing_evidence == []


def test_memory_with_partially_missing_evidence(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(create_evidence("E001"))

        memory = create_memory(
            "M001",
            ["E001", "E999"],
        )

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is False
        assert result.missing_evidence == ["E999"]
        assert len(result.messages) == 1


def test_important_memory_without_evidence_is_invalid(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        with pytest.raises(
            ValueError,
            match="Important memories must have at least one evidence reference.",
        ):
            Memory(
                id="M_IMPORTANT",
                type=MemoryType.FACT,
                content="The project uses SQLite.",
                importance=0.7,
                evidence=[],
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )


def test_normal_memory_without_evidence_is_valid(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        memory = Memory(
            id="M_NORMAL",
            type=MemoryType.FACT,
            content="The project uses SQLite.",
            importance=0.6,
            evidence=[],
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is True
        assert result.missing_evidence == []
        assert result.messages == []

@pytest.mark.parametrize(
    "memory_type",
    [
        MemoryType.DECISION,
        MemoryType.ARCHITECTURE,
        MemoryType.CONSTRAINT,
        MemoryType.REQUIREMENT,
    ],
)
def test_critical_memory_type_without_evidence_is_invalid(
    tmp_path,
    memory_type,
):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        memory = Memory(
            id="M_CRITICAL",
            type=memory_type,
            content="Important project information.",
            importance=0.5,
            evidence=[],
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is False
        assert result.missing_evidence == []
        assert len(result.messages) == 1
        assert "requires evidence" in result.messages[0]


def test_important_memory_with_evidence_is_valid(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        evidence = create_evidence("E001")
        repository.create_evidence(evidence)

        memory = Memory(
            id="M_IMPORTANT",
            type=MemoryType.FACT,
            content="The project uses SQLite.",
            importance=0.9,
            evidence=["E001"],
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        validator = EvidenceValidator(repository)

        result = validator.validate_memory(memory)

        assert result.valid is True
        assert result.missing_evidence == []
        assert result.messages == []
