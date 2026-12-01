from datetime import datetime, timezone

import pytest

from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.lifecycle import (
    LifecycleTransitionError,
    MemoryLifecycleEngine,
)
from projectmind.memory.models import Memory


def create_memory(
    memory_id: str = "M001",
    status: MemoryStatus = MemoryStatus.ACTIVE,
) -> Memory:
    now = datetime.now(timezone.utc)

    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content="The project uses SQLite.",
        status=status,
        created_at=now,
        updated_at=now,
    )


def test_active_to_historical_transition():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    updated_memory, transition = engine.transition(
        memory,
        MemoryStatus.HISTORICAL,
        "Replaced by a newer database decision.",
    )

    assert memory.status == MemoryStatus.ACTIVE
    assert updated_memory.status == MemoryStatus.HISTORICAL

    assert transition.memory_id == "M001"
    assert transition.old_status == MemoryStatus.ACTIVE
    assert transition.new_status == MemoryStatus.HISTORICAL
    assert transition.reason == (
        "Replaced by a newer database decision."
    )


def test_active_to_stale_transition():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    updated_memory, transition = engine.transition(
        memory,
        MemoryStatus.STALE,
        "Supporting source file changed.",
    )

    assert updated_memory.status == MemoryStatus.STALE
    assert transition.old_status == MemoryStatus.ACTIVE
    assert transition.new_status == MemoryStatus.STALE


def test_active_to_contradicted_transition():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    updated_memory, transition = engine.transition(
        memory,
        MemoryStatus.CONTRADICTED,
        "A conflicting active fact was discovered.",
    )

    assert updated_memory.status == MemoryStatus.CONTRADICTED
    assert transition.new_status == MemoryStatus.CONTRADICTED


def test_active_to_needs_review_transition():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    updated_memory, transition = engine.transition(
        memory,
        MemoryStatus.NEEDS_REVIEW,
        "Evidence is insufficient to determine current validity.",
    )

    assert updated_memory.status == MemoryStatus.NEEDS_REVIEW
    assert transition.new_status == MemoryStatus.NEEDS_REVIEW


def test_invalid_historical_to_stale_transition():
    engine = MemoryLifecycleEngine()
    memory = create_memory(
        status=MemoryStatus.HISTORICAL
    )

    with pytest.raises(LifecycleTransitionError):
        engine.transition(
            memory,
            MemoryStatus.STALE,
            "Invalid transition.",
        )


def test_empty_transition_reason_is_rejected():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    with pytest.raises(LifecycleTransitionError):
        engine.transition(
            memory,
            MemoryStatus.STALE,
            "",
        )


def test_whitespace_transition_reason_is_rejected():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    with pytest.raises(LifecycleTransitionError):
        engine.transition(
            memory,
            MemoryStatus.STALE,
            "   ",
        )


def test_historical_can_be_reactivated():
    engine = MemoryLifecycleEngine()

    memory = create_memory(
        status=MemoryStatus.HISTORICAL
    )

    updated_memory, transition = engine.transition(
        memory,
        MemoryStatus.ACTIVE,
        "New evidence confirms the fact is current again.",
    )

    assert updated_memory.status == MemoryStatus.ACTIVE
    assert transition.old_status == MemoryStatus.HISTORICAL
    assert transition.new_status == MemoryStatus.ACTIVE


def test_transition_updates_updated_at():
    engine = MemoryLifecycleEngine()
    memory = create_memory()

    old_updated_at = memory.updated_at

    updated_memory, _ = engine.transition(
        memory,
        MemoryStatus.STALE,
        "Supporting evidence changed.",
    )

    assert updated_memory.updated_at >= old_updated_at
