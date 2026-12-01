from datetime import datetime, timezone

import pytest

from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository
from projectmind.memory.transition_service import MemoryTransitionService


def create_memory() -> Memory:
    now = datetime.now(timezone.utc)

    return Memory(
        id="M001",
        type=MemoryType.FACT,
        content="The project uses MongoDB.",
        importance=0.5,
        confidence=0.9,
        status=MemoryStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )


def test_transition_is_persisted(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_memory(create_memory())

        service = MemoryTransitionService(repository)

        updated_memory, transition = service.transition(
            "M001",
            MemoryStatus.HISTORICAL,
            "Database technology was replaced.",
        )

        assert updated_memory.status == MemoryStatus.HISTORICAL

        assert (
            updated_memory.valid_until
            == transition.changed_at
        )

    with MemoryRepository(db_path) as repository:
        stored_memory = repository.get_memory("M001")

        assert stored_memory.status == MemoryStatus.HISTORICAL

        assert (
            stored_memory.valid_until
            is not None
        )


def test_transition_is_logged(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_memory(create_memory())

        service = MemoryTransitionService(repository)

        service.transition(
            "M001",
            MemoryStatus.HISTORICAL,
            "Database technology was replaced.",
        )

        logs = repository.list_transition_logs(
            "M001"
        )

        assert len(logs) == 1

        assert logs[0]["memory_id"] == "M001"
        assert logs[0]["old_status"] == "ACTIVE"
        assert logs[0]["new_status"] == "HISTORICAL"
        assert logs[0]["reason"] == (
            "Database technology was replaced."
        )


def test_transition_and_log_are_atomic(
    tmp_path,
    monkeypatch,
):
    """
    If transition logging fails, the memory update must
    also be rolled back.
    """

    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_memory(create_memory())

        service = MemoryTransitionService(repository)

        def failing_transition_log(
            transition,
        ):
            raise RuntimeError(
                "Simulated transition log failure."
            )

        monkeypatch.setattr(
            repository,
            "_create_transition_log_in_transaction",
            failing_transition_log,
        )

        with pytest.raises(RuntimeError):
            service.transition(
                "M001",
                MemoryStatus.HISTORICAL,
                "Database technology was replaced.",
            )

        stored_memory = repository.get_memory(
            "M001"
        )

        assert stored_memory.status == MemoryStatus.ACTIVE
        assert stored_memory.valid_until is None

        logs = repository.list_transition_logs(
            "M001"
        )

        assert logs == []


def test_historical_transition_sets_valid_until(
    tmp_path,
):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_memory(create_memory())

        service = MemoryTransitionService(repository)

        updated_memory, transition = service.transition(
            "M001",
            MemoryStatus.HISTORICAL,
            "Database technology was replaced.",
        )

        assert (
            updated_memory.valid_until
            == transition.changed_at
        )