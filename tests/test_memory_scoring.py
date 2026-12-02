from datetime import datetime, timedelta, timezone

import pytest

from projectmind.memory.enums import MemoryType
from projectmind.memory.models import Memory
from projectmind.memory.scoring import (
    MIN_FRESHNESS,
    compute_freshness,
    effective_score,
    score_memory,
)


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_memory(*, created_at=NOW, last_verified_at=None):
    return Memory(
        id="memory-1",
        type=MemoryType.FACT,
        content="The application uses PostgreSQL.",
        importance=0.8,
        confidence=0.75,
        created_at=created_at,
        updated_at=created_at,
        last_verified_at=last_verified_at,
        evidence=["evidence-1"],
    )


def test_freshness_is_one_at_reference_time():
    assert compute_freshness(make_memory(), NOW) == 1.0


def test_freshness_uses_ninety_day_half_life():
    memory = make_memory()
    assert compute_freshness(memory, NOW + timedelta(days=90)) == pytest.approx(0.5)
    assert compute_freshness(memory, NOW + timedelta(days=180)) == pytest.approx(0.25)


def test_freshness_has_floor_and_clamps_future_reference():
    old = make_memory(created_at=NOW - timedelta(days=5000))
    future = make_memory(created_at=NOW + timedelta(days=10))

    assert compute_freshness(old, NOW) == MIN_FRESHNESS
    assert compute_freshness(future, NOW) == 1.0


def test_last_verified_at_takes_precedence_over_created_at():
    memory = make_memory(
        created_at=NOW - timedelta(days=300),
        last_verified_at=NOW - timedelta(days=30),
    )

    assert compute_freshness(memory, NOW) == pytest.approx(2 ** (-30 / 90))


def test_effective_score_combines_existing_importance_and_confidence():
    memory = make_memory()
    score = score_memory(memory, NOW)

    assert score.importance == 0.8
    assert score.confidence == 0.75
    assert score.freshness == 1.0
    assert score.effective == pytest.approx(0.8 * 0.75)
    assert effective_score(memory, NOW) == score.effective


def test_score_is_computed_at_read_time_and_requires_aware_now():
    memory = make_memory()
    recent = score_memory(memory, NOW + timedelta(days=1))
    older = score_memory(memory, NOW + timedelta(days=180))

    assert recent.freshness > older.freshness
    with pytest.raises(ValueError, match="timezone-aware"):
        compute_freshness(memory, datetime(2026, 1, 1))
