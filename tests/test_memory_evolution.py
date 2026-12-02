from datetime import datetime, timedelta, timezone

import pytest

from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.evolution import (
    EvolutionAction,
    MemoryEvolutionService,
)
from projectmind.memory.knowledge_extraction import MemoryCandidate
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def candidate(
    memory_id,
    value,
    *,
    subject="Database",
    content=None,
    importance=0.6,
    confidence=0.8,
    created_at=NOW,
):
    evidence = Evidence(
        id=f"E-{memory_id}",
        kind=EvidenceKind.CONFIGURATION,
        file_path="config/settings.toml",
        description=f"Evidence for {value}.",
        claim_pattern=f"{subject.casefold()} = {value}",
    )
    memory = Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=content or f"{subject} = {value}",
        subject=subject,
        value=value,
        importance=importance,
        confidence=confidence,
        status=MemoryStatus.ACTIVE,
        created_at=created_at,
        updated_at=created_at,
        valid_from=created_at,
        evidence=[evidence.id],
    )
    return MemoryCandidate(memory=memory, evidence=evidence)


def test_adds_new_memory_with_its_evidence(tmp_path):
    with MemoryRepository(tmp_path / "add.db") as repository:
        result = MemoryEvolutionService(repository).evolve(
            candidate("M001", "PostgreSQL"),
            now=NOW,
        )

        assert result.action == EvolutionAction.ADD
        assert repository.get_memory("M001").value == "PostgreSQL"
        assert repository.get_evidence("E-M001").file_path == "config/settings.toml"


def test_repeated_candidate_is_noop(tmp_path):
    with MemoryRepository(tmp_path / "noop.db") as repository:
        service = MemoryEvolutionService(repository)
        incoming = candidate("M001", "PostgreSQL")

        first = service.evolve(incoming, now=NOW)
        second = service.evolve(incoming, now=NOW)

        assert first.action == EvolutionAction.ADD
        assert second.action == EvolutionAction.NOOP
        assert len(repository.list_memories()) == 1


def test_updates_same_claim_and_keeps_both_evidence_links(tmp_path):
    with MemoryRepository(tmp_path / "update.db") as repository:
        service = MemoryEvolutionService(repository)
        service.evolve(candidate("M001", "PostgreSQL"), now=NOW)

        incoming = candidate(
            "M002",
            "PostgreSQL",
            content="Database uses PostgreSQL for persistence.",
            confidence=0.95,
            created_at=NOW + timedelta(days=1),
        )
        result = service.evolve(incoming, now=NOW + timedelta(days=1))

        stored = repository.get_memory("M001")
        assert result.action == EvolutionAction.UPDATE
        assert stored.content == "Database uses PostgreSQL for persistence."
        assert stored.confidence == 0.95
        assert stored.evidence == ["E-M001", "E-M002"]
        assert len(repository.list_memories()) == 1


def test_conflict_is_noop_until_replacement_is_confirmed(tmp_path):
    with MemoryRepository(tmp_path / "conflict.db") as repository:
        service = MemoryEvolutionService(repository)
        service.evolve(candidate("M001", "PostgreSQL"), now=NOW)

        result = service.evolve(
            candidate("M002", "MongoDB", created_at=NOW + timedelta(days=1)),
            now=NOW + timedelta(days=1),
        )

        assert result.action == EvolutionAction.NOOP
        assert result.requires_review is True
        assert repository.get_current("Database").value == "PostgreSQL"
        assert len(repository.list_memories()) == 1


def test_confirmed_replacement_supersedes_and_preserves_history(tmp_path):
    with MemoryRepository(tmp_path / "supersede.db") as repository:
        service = MemoryEvolutionService(repository)
        service.evolve(candidate("M001", "PostgreSQL"), now=NOW)

        replacement_time = NOW + timedelta(days=1)
        result = service.evolve(
            candidate("M002", "MongoDB", created_at=replacement_time),
            confirm_replacement=True,
            now=replacement_time,
        )

        old = repository.get_memory("M001")
        current = repository.get_current("Database")

        assert result.action == EvolutionAction.SUPERSEDE
        assert old.status == MemoryStatus.HISTORICAL
        assert old.superseded_by == "M002"
        assert old.valid_until == replacement_time
        assert current is not None
        assert current.id == "M002"
        assert current.value == "MongoDB"
        assert len(repository.list_transition_logs("M001")) == 1


def test_same_claim_without_new_evidence_is_noop(tmp_path):
    with MemoryRepository(tmp_path / "same-claim.db") as repository:
        service = MemoryEvolutionService(repository)
        service.evolve(candidate("M001", "PostgreSQL"), now=NOW)

        same_evidence = candidate("M001", "PostgreSQL")
        # Reuse the stored memory's evidence identity for a second candidate.
        same_evidence = MemoryCandidate(
            memory=same_evidence.memory.model_copy(
                update={"id": "M002", "evidence": ["E-M001"]}
            ),
            evidence=repository.get_evidence("E-M001"),
        )

        result = service.evolve(same_evidence, now=NOW)

        assert result.action == EvolutionAction.NOOP
        assert len(repository.list_memories()) == 1


def test_stale_existing_memory_is_not_reactivated_by_update(tmp_path):
    with MemoryRepository(tmp_path / "stale.db") as repository:
        service = MemoryEvolutionService(repository)
        service.evolve(candidate("M001", "PostgreSQL"), now=NOW)

        stale = repository.get_memory("M001").model_copy(
            update={"status": MemoryStatus.STALE}
        )
        repository.update_memory(stale)

        result = service.evolve(
            candidate("M002", "PostgreSQL", confidence=0.99),
            now=NOW + timedelta(days=1),
        )

        assert result.action == EvolutionAction.NOOP
        assert result.requires_review is True
        assert repository.get_memory("M001").status == MemoryStatus.STALE


def test_rejects_naive_now(tmp_path):
    with MemoryRepository(tmp_path / "naive.db") as repository:
        with pytest.raises(ValueError, match="timezone-aware"):
            MemoryEvolutionService(repository).evolve(
                candidate("M001", "PostgreSQL"),
                now=datetime(2026, 1, 1),
            )


def test_evolve_many_processes_candidates_in_deterministic_order(tmp_path):
    with MemoryRepository(tmp_path / "batch.db") as repository:
        service = MemoryEvolutionService(repository)

        results = service.evolve_many(
            [
                candidate("M002", "Redis", subject="Cache"),
                candidate("M001", "PostgreSQL", subject="Database"),
            ],
            now=NOW,
        )

        assert [result.action for result in results] == [
            EvolutionAction.ADD,
            EvolutionAction.ADD,
        ]
        assert [result.memory_id for result in results] == ["M002", "M001"]
        assert sorted(
            memory.subject for memory in repository.list_memories()
        ) == ["Cache", "Database"]