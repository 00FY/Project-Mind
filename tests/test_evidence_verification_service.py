import pytest

from projectmind.memory.enums import MemoryStatus
from projectmind.memory.evidence_verification_service import (
    EvidenceVerificationService,
    MemoryEvidenceVerification,
)
from projectmind.memory.transition_service import MemoryTransitionService

from datetime import datetime, timezone

from projectmind.memory.code_snapshot import (
    FakeCodeSnapshotProvider,
)
from projectmind.memory.evidence import (
    Evidence,
    EvidenceKind,
    EvidenceStatus,
)
from projectmind.memory.evidence_hash import compute_hash
from projectmind.memory.evidence_verifier import EvidenceVerifier
from projectmind.memory.evidence_verification_service import (
    EvidenceVerificationService,
)
from projectmind.memory.repository import MemoryRepository

from projectmind.memory.change_event import ChangeKind
from projectmind.memory.impact import (
    ImpactReport,
    ImpactedMemory,
    MatchReason,
)
from projectmind.memory.evidence_verification_contracts import (
    ImpactVerificationReport,
)


def insert_memory(repository, memory_id, status="ACTIVE"):
    timestamp = datetime.now(timezone.utc).isoformat()

    repository._connection.execute(
        """
        INSERT INTO memories (
            id, type, content, importance, confidence,
            status, created_at, updated_at, related_entities
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            memory_id,
            "FACT",
            "Test memory",
            0.5,  # No evidence is linked in these test fixtures.
            1.0,
            status,
            timestamp,
            timestamp,
            "[]",
        ),
    )


def link_evidence(repository, memory_id, evidence_id):
    repository._connection.execute(
        """
        INSERT INTO memory_evidence (memory_id, evidence_id)
        VALUES (?, ?)
        """,
        (memory_id, evidence_id),
    )


def make_evidence(evidence_id, file_path="src/example.py", **kwargs):
    return Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path=file_path,
        description="Test evidence",
        **kwargs,
    )


def make_service(repository, files, transition_service=None):
    provider = FakeCodeSnapshotProvider(files)
    verifier = EvidenceVerifier(provider)

    return EvidenceVerificationService(
        repository,
        verifier,
        transition_service=transition_service,
    )


def test_verify_memory_aggregates_valid_evidence(tmp_path):
    with MemoryRepository(tmp_path / "valid.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            repository.create_evidence(make_evidence("E001"))
            repository.create_evidence(make_evidence("E002"))
            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M001", "E002")

        service = make_service(
            repository,
            {"src/example.py": "print('hello')"},
        )

        result = service.verify_memory("M001")

        assert result.memory_id == "M001"
        assert result.status == EvidenceStatus.VALID
        assert len(result.evidence_results) == 2

        assert repository.get_evidence("E001").status == EvidenceStatus.VALID
        assert repository.get_evidence("E002").status == EvidenceStatus.VALID


def test_broken_evidence_has_priority_over_valid(tmp_path):
    with MemoryRepository(tmp_path / "broken.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            repository.create_evidence(
                make_evidence("E001", "src/existing.py")
            )
            repository.create_evidence(
                make_evidence("E002", "src/missing.py")
            )
            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M001", "E002")

        service = make_service(
            repository,
            {"src/existing.py": "print('hello')"},
        )

        result = service.verify_memory("M001")

        assert result.status == EvidenceStatus.BROKEN
        assert repository.get_evidence("E001").status == EvidenceStatus.VALID
        assert repository.get_evidence("E002").status == EvidenceStatus.BROKEN


def test_changed_evidence_has_priority_over_valid(tmp_path):
    with MemoryRepository(tmp_path / "changed.db") as repository:
        old_hash = compute_hash("old content", "file")

        with repository._connection:
            insert_memory(repository, "M001")
            repository.create_evidence(
                make_evidence("E001", content_hash=old_hash)
            )
            repository.create_evidence(
                make_evidence("E002")
            )
            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M001", "E002")

        service = make_service(
            repository,
            {"src/example.py": "new content"},
        )

        result = service.verify_memory("M001")

        assert result.status == EvidenceStatus.CHANGED


def test_memory_without_evidence_is_unverified(tmp_path):
    with MemoryRepository(tmp_path / "empty.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")

        service = make_service(repository, {})

        result = service.verify_memory("M001")

        assert result.status == EvidenceStatus.UNVERIFIED
        assert result.evidence_results == ()
        assert "no linked evidence" in result.reason.lower()


def test_batch_verifies_multiple_memories(tmp_path):
    with MemoryRepository(tmp_path / "batch.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            insert_memory(repository, "M002")

            repository.create_evidence(
                make_evidence("E001", "src/one.py")
            )
            repository.create_evidence(
                make_evidence("E002", "src/two.py")
            )

            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M002", "E002")

        service = make_service(
            repository,
            {
                "src/one.py": "print('one')",
                "src/two.py": "print('two')",
            },
        )

        results = service.verify_memories(["M001", "M002"])

        assert set(results) == {"M001", "M002"}
        assert results["M001"].status == EvidenceStatus.VALID
        assert results["M002"].status == EvidenceStatus.VALID


def test_shared_evidence_is_verified_for_both_memories(tmp_path):
    with MemoryRepository(tmp_path / "shared.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            insert_memory(repository, "M002")

            repository.create_evidence(make_evidence("E001"))

            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M002", "E001")

        service = make_service(
            repository,
            {"src/example.py": "print('hello')"},
        )

        results = service.verify_memories(["M001", "M002"])

        assert results["M001"].status == EvidenceStatus.VALID
        assert results["M002"].status == EvidenceStatus.VALID
        assert len(results["M001"].evidence_results) == 1
        assert len(results["M002"].evidence_results) == 1


def test_empty_batch_returns_empty_result(tmp_path):
    with MemoryRepository(tmp_path / "empty-batch.db") as repository:
        service = make_service(repository, {})

        assert service.verify_memories([]) == {}


def test_duplicate_memory_ids_are_processed_once(tmp_path):
    with MemoryRepository(tmp_path / "duplicates.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            repository.create_evidence(make_evidence("E001"))
            link_evidence(repository, "M001", "E001")

        service = make_service(
            repository,
            {"src/example.py": "print('hello')"},
        )

        results = service.verify_memories(
            ["M001", "M001"]
        )

        assert list(results) == ["M001"]
        assert results["M001"].status == EvidenceStatus.VALID



def test_verify_impacted_only_verifies_requested_memories(tmp_path):
    with MemoryRepository(tmp_path / "impact.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            insert_memory(repository, "M002")

            repository.create_evidence(make_evidence("E001"))
            repository.create_evidence(make_evidence("E002"))

            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M002", "E002")

        service = make_service(
            repository,
            {"src/example.py": "print('hello')"},
        )

        report = ImpactReport(
            commit="abc123",
            file="src/example.py",
            change=ChangeKind.MODIFIED,
            impacted=[
                ImpactedMemory(
                    memory_id="M001",
                    severity="HIGH",
                    reasons=[
                        MatchReason(
                            kind="FILE",
                            evidence_id="E001",
                            matched_value="src/example.py",
                        )
                    ],
                ),
                ImpactedMemory(
                    memory_id="M002",
                    severity="LOW",
                    requires_verification=False,
                    reasons=[],
                ),
            ],
        )

        result = service.verify_impacted(report)

        assert isinstance(result, ImpactVerificationReport)
        assert len(result.results) == 1
        assert result.results[0].memory_id == "M001"
        assert result.results[0].severity == "HIGH"
        assert result.results[0].verification.status == EvidenceStatus.VALID

        assert repository.get_evidence("E001").status == EvidenceStatus.VALID
        assert repository.get_evidence("E002").status == EvidenceStatus.UNVERIFIED


def test_integrity_summary_reads_stored_statuses(tmp_path):
    with MemoryRepository(tmp_path / "summary.db") as repository:
        with repository._connection:
            insert_memory(repository, "M001")
            insert_memory(repository, "M002")
            insert_memory(repository, "M003")

            repository.create_evidence(
                make_evidence("E001", status=EvidenceStatus.BROKEN)
            )
            repository.create_evidence(
                make_evidence(
                    "E002",
                    status=EvidenceStatus.CHANGED,
                    content_hash=compute_hash("old", "file"),
                )
            )
            repository.create_evidence(
                make_evidence("E003", status=EvidenceStatus.UNVERIFIED)
            )

            link_evidence(repository, "M001", "E001")
            link_evidence(repository, "M002", "E002")
            link_evidence(repository, "M003", "E003")

        service = make_service(repository, {})
        summary = service.integrity_summary()

        assert summary.evidence_by_status["BROKEN"] == 1
        assert summary.evidence_by_status["CHANGED"] == 1
        assert summary.evidence_by_status["UNVERIFIED"] == 1

        assert summary.memories_with_broken_evidence == 1
        assert summary.memories_with_changed_evidence == 1
        assert summary.memories_without_baseline == 2

        assert len(summary.worst_offenders) == 3
        assert summary.worst_offenders[0].memory_id == "M001"


def make_memory_verification(memory_id, status):
    return MemoryEvidenceVerification(
        memory_id=memory_id,
        status=status,
        evidence_results=(),
        reason="Test verification result.",
    )


@pytest.mark.parametrize(
    "evidence_status",
    [EvidenceStatus.CHANGED, EvidenceStatus.BROKEN],
)
def test_changed_or_broken_evidence_moves_active_memory_to_review(
    tmp_path,
    evidence_status,
):
    with MemoryRepository(tmp_path / "review.db") as repository:
        insert_memory(repository, "M001")
        service = make_service(repository, {})

        result = service.apply_memory_review_findings(
            {"M001": make_memory_verification("M001", evidence_status)}
        )

        assert result == {"M001": "NEEDS_REVIEW"}
        assert repository.get_memory("M001").status == MemoryStatus.NEEDS_REVIEW

        logs = repository.list_transition_logs("M001")
        assert len(logs) == 1
        assert logs[0]["new_status"] == "NEEDS_REVIEW"


def test_unverified_evidence_does_not_change_memory_status(tmp_path):
    with MemoryRepository(tmp_path / "unverified.db") as repository:
        insert_memory(repository, "M001")
        service = make_service(repository, {})

        result = service.apply_memory_review_findings(
            {
                "M001": make_memory_verification(
                    "M001",
                    EvidenceStatus.UNVERIFIED,
                )
            }
        )

        assert result == {"M001": "UNCHANGED"}
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE
        assert repository.list_transition_logs("M001") == []


def test_audit_does_not_weaken_stale_memory_to_needs_review(tmp_path):
    with MemoryRepository(tmp_path / "stale.db") as repository:
        insert_memory(repository, "M001", status="STALE")
        service = make_service(repository, {})

        result = service.apply_memory_review_findings(
            {
                "M001": make_memory_verification(
                    "M001",
                    EvidenceStatus.BROKEN,
                )
            }
        )

        assert result == {"M001": "UNCHANGED"}
        assert repository.get_memory("M001").status == MemoryStatus.STALE


def test_reactivation_requires_auto_reactivate_flag(tmp_path):
    with MemoryRepository(tmp_path / "reactivate.db") as repository:
        insert_memory(repository, "M001", status="STALE")
        service = make_service(repository, {})
        valid_result = {
            "M001": make_memory_verification("M001", EvidenceStatus.VALID)
        }

        result_without_flag = service.apply_memory_review_findings(valid_result)
        assert result_without_flag == {"M001": "UNCHANGED"}
        assert repository.get_memory("M001").status == MemoryStatus.STALE

        result_with_flag = service.apply_memory_review_findings(
            valid_result,
            auto_reactivate=True,
        )
        assert result_with_flag == {"M001": "ACTIVE"}
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE


def test_one_transition_failure_does_not_stop_other_memories(
    tmp_path,
    monkeypatch,
):
    with MemoryRepository(tmp_path / "continue.db") as repository:
        insert_memory(repository, "M001")
        insert_memory(repository, "M002")

        transitions = MemoryTransitionService(repository)
        original_transition = transitions.transition

        def fail_first_memory(memory_id, new_status, reason):
            if memory_id == "M001":
                raise RuntimeError("Simulated transition failure.")
            return original_transition(memory_id, new_status, reason)

        monkeypatch.setattr(transitions, "transition", fail_first_memory)
        service = make_service(repository, {}, transition_service=transitions)

        results = {
            memory_id: make_memory_verification(
                memory_id,
                EvidenceStatus.CHANGED,
            )
            for memory_id in ("M001", "M002")
        }

        outcomes = service.apply_memory_review_findings(results)

        assert outcomes == {"M001": "FAILED", "M002": "NEEDS_REVIEW"}
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE
        assert repository.get_memory("M002").status == MemoryStatus.NEEDS_REVIEW