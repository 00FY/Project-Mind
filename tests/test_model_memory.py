from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from projectmind.memory.enums import MemoryStatus, MemoryType, MemoryOrigin
from projectmind.memory.models import Memory


def test_create_memory():
    """
    Test that a complete Memory object can be created.
    """

    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M001",
        type=MemoryType.ARCHITECTURE,
        content="ProjectMind uses SQLite for persistent project memory.",
        importance=0.9,
        confidence=0.95,
        status=MemoryStatus.ACTIVE,
        created_at=now,
        updated_at=now,
        last_verified_at=now,
        observed_at_commit="a81f23c",
        valid_from=now,
        valid_until=None,
        evidence=["E001"],
        related_entities=["SQLite", "memory"],
    )

    assert memory.id == "M001"
    assert memory.type == MemoryType.ARCHITECTURE
    assert memory.status == MemoryStatus.ACTIVE
    assert memory.confidence == 0.95

    assert memory.observed_at_commit == "a81f23c"
    assert memory.valid_from == now
    assert memory.valid_until is None

    assert memory.evidence == ["E001"]
    assert memory.related_entities == ["SQLite", "memory"]


def test_invalid_confidence():
    """
    Test that confidence cannot be greater than 1.0.
    """

    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        Memory(
            id="M002",
            type=MemoryType.FACT,
            content="Some project fact",
            importance=0.5,
            confidence=1.5,
            created_at=now,
            updated_at=now,
        )


def test_invalid_importance():
    """
    Test that importance cannot be greater than 1.0.
    """

    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        Memory(
            id="M003",
            type=MemoryType.FACT,
            content="Some project fact",
            importance=1.5,
            confidence=0.8,
            created_at=now,
            updated_at=now,
        )


def test_memory_defaults():
    """
    Test the default values of a Memory object.
    """

    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M004",
        type=MemoryType.DECISION,
        content="SQLite was selected for the first implementation.",
        created_at=now,
        updated_at=now,
    )

    assert memory.importance == 0.5
    assert memory.confidence == 0.5
    assert memory.status == MemoryStatus.ACTIVE

    assert memory.last_verified_at is None
    assert memory.observed_at_commit is None

    assert memory.valid_from is None
    assert memory.valid_until is None

    assert memory.evidence == []
    assert memory.related_entities == []


def test_historical_memory_with_temporal_range():
    """
    Test a historical memory that has a known validity period.

    Example:
    MongoDB was used from September 10 to September 18.
    """

    valid_from = datetime(
        2026,
        9,
        10,
        tzinfo=timezone.utc,
    )

    valid_until = datetime(
        2026,
        9,
        18,
        tzinfo=timezone.utc,
    )

    memory = Memory(
        id="M005",
        type=MemoryType.FACT,
        content="ProjectMind uses MongoDB as its database.",
        importance=0.9,
        confidence=0.95,
        status=MemoryStatus.HISTORICAL,
        created_at=valid_from,
        updated_at=valid_until,
        valid_from=valid_from,
        valid_until=valid_until,
        observed_at_commit="abc1234",
        evidence=["E005"],
        related_entities=["MongoDB", "database"],
    )

    assert memory.status == MemoryStatus.HISTORICAL
    assert memory.valid_from == valid_from
    assert memory.valid_until == valid_until

    assert memory.valid_from < memory.valid_until


def test_active_memory_without_end_date():
    """
    Test an active memory whose validity is still ongoing.

    valid_until is None because we do not yet know when
    the fact will stop being valid.
    """

    valid_from = datetime(
        2026,
        9,
        18,
        tzinfo=timezone.utc,
    )

    memory = Memory(
        id="M006",
        type=MemoryType.FACT,
        content="ProjectMind uses PostgreSQL as its database.",
        importance=0.9,
        confidence=0.95,
        status=MemoryStatus.ACTIVE,
        created_at=valid_from,
        updated_at=valid_from,
        valid_from=valid_from,
        valid_until=None,
        observed_at_commit="def5678",
        evidence=["E006"],
        related_entities=["PostgreSQL", "database"],
    )

    assert memory.status == MemoryStatus.ACTIVE
    assert memory.valid_from == valid_from
    assert memory.valid_until is None


def test_structured_fact_fields():
    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M_STRUCTURED",
        type=MemoryType.FACT,
        content="The project uses PostgreSQL.",
        subject="database",
        value="PostgreSQL",
        origin=MemoryOrigin.DETERMINISTIC,
        created_at=now,
        updated_at=now,
    )

    assert memory.subject == "database"
    assert memory.value == "PostgreSQL"
    assert memory.origin == MemoryOrigin.DETERMINISTIC


def test_structured_fact_fields_default_to_none():
    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M_DEFAULTS",
        type=MemoryType.FACT,
        content="Some project fact.",
        created_at=now,
        updated_at=now,
    )

    assert memory.subject is None
    assert memory.value is None
    assert memory.origin is None
    assert memory.invalidated_at is None


def test_invalidated_at_accepts_timezone_aware_datetime():
    now = datetime.now(timezone.utc)

    invalidated_at = datetime(
        2026,
        9,
        20,
        12,
        0,
        tzinfo=timezone.utc,
    )

    memory = Memory(
        id="M_INVALIDATED",
        type=MemoryType.FACT,
        content="Historical project fact.",
        created_at=now,
        updated_at=now,
        invalidated_at=invalidated_at,
    )

    assert memory.invalidated_at == invalidated_at


def test_invalidated_at_rejects_naive_datetime():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        Memory(
            id="M_INVALIDATED_NAIVE",
            type=MemoryType.FACT,
            content="Historical project fact.",
            created_at=now,
            updated_at=now,
            invalidated_at=datetime(2026, 9, 20, 12, 0),
        )


def test_important_memory_requires_evidence():
    now = datetime.now(timezone.utc)

    with pytest.raises(
        ValidationError,
        match="Important memories must have at least one evidence reference",
    ):
        Memory(
            id="M_IMPORTANT",
            type=MemoryType.FACT,
            content="Important project fact.",
            importance=0.7,
            confidence=0.9,
            created_at=now,
            updated_at=now,
            evidence=[],
        )


def test_important_memory_with_evidence_is_valid():
    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M_IMPORTANT_VALID",
        type=MemoryType.FACT,
        content="Important project fact.",
        importance=0.7,
        confidence=0.9,
        created_at=now,
        updated_at=now,
        evidence=["E001"],
    )

    assert memory.importance == 0.7
    assert memory.evidence == ["E001"]


def test_memory_below_importance_threshold_can_have_no_evidence():
    now = datetime.now(timezone.utc)

    memory = Memory(
        id="M_NOT_IMPORTANT",
        type=MemoryType.FACT,
        content="Low importance project fact.",
        importance=0.69,
        confidence=0.9,
        created_at=now,
        updated_at=now,
    )

    assert memory.evidence == []