from datetime import datetime, timedelta, timezone

from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind, EvidenceStatus
from projectmind.memory.knowledge_extraction import MemoryCandidate
from projectmind.memory.memory_auditor import AuditKind, MemoryAuditor
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def add_memory(
    repository,
    memory_id,
    value,
    *,
    status=MemoryStatus.ACTIVE,
    valid_from=NOW,
    valid_until=None,
    content=None,
):
    return repository.create_memory(
        Memory(
            id=memory_id,
            type=MemoryType.FACT,
            content=content or f"Database = {value}",
            subject="Database",
            value=value,
            importance=0.5,
            confidence=0.9,
            status=status,
            created_at=NOW,
            updated_at=NOW,
            valid_from=valid_from,
            valid_until=valid_until,
        )
    )


def make_candidate(memory_id, value):
    evidence = Evidence(
        id=f"E-{memory_id}",
        kind=EvidenceKind.CONFIGURATION,
        file_path="config/settings.toml",
        description="Extracted from the current configuration.",
    )
    memory = Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=f"Database = {value}",
        subject="Database",
        value=value,
        importance=0.5,
        confidence=0.95,
        created_at=NOW,
        updated_at=NOW,
        evidence=[evidence.id],
    )
    return MemoryCandidate(memory=memory, evidence=evidence)


def test_reports_contradiction_for_overlapping_active_values(tmp_path):
    with MemoryRepository(tmp_path / "conflict.db") as repository:
        add_memory(repository, "M001", "PostgreSQL")
        add_memory(repository, "M002", "MongoDB")

        report = MemoryAuditor(repository).audit(now=NOW)

        finding = next(
            item for item in report.findings
            if item.kind == AuditKind.CONTRADICTED
        )
        assert finding.memory_ids == ("M001", "M002")


def test_reports_duplicates_but_does_not_delete_or_merge(tmp_path):
    with MemoryRepository(tmp_path / "duplicates.db") as repository:
        add_memory(repository, "M001", "PostgreSQL")
        add_memory(
            repository,
            "M002",
            "postgresql",
            content="  Database   = PostgreSQL ",
        )

        auditor = MemoryAuditor(repository)
        report = auditor.audit(now=NOW)

        assert any(item.kind == AuditKind.DUPLICATE for item in report.findings)
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE
        assert repository.get_memory("M002").status == MemoryStatus.ACTIVE


def test_reports_stale_only_with_current_evidence_backed_replacement(tmp_path):
    with MemoryRepository(tmp_path / "stale.db") as repository:
        add_memory(repository, "M001", "MongoDB")
        auditor = MemoryAuditor(repository)

        no_current_evidence = auditor.audit(now=NOW)
        assert not any(
            item.kind == AuditKind.STALE for item in no_current_evidence.findings
        )

        report = auditor.audit(
            current_candidates=[make_candidate("NEW1", "PostgreSQL")],
            now=NOW,
        )
        stale = [item for item in report.findings if item.kind == AuditKind.STALE]
        assert len(stale) == 1
        assert stale[0].memory_ids == ("M001",)


def test_reports_expired_active_memory_as_obsolete(tmp_path):
    with MemoryRepository(tmp_path / "obsolete.db") as repository:
        add_memory(
            repository,
            "M001",
            "MongoDB",
            valid_from=NOW - timedelta(days=2),
            valid_until=NOW - timedelta(days=1),
        )

        report = MemoryAuditor(repository).audit(now=NOW)

        assert any(item.kind == AuditKind.OBSOLETE for item in report.findings)
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE


def test_changed_evidence_is_review_not_stale(tmp_path):
    with MemoryRepository(tmp_path / "review.db") as repository:
        add_memory(repository, "M001", "MongoDB")

        report = MemoryAuditor(repository).audit(
            evidence_status_by_memory={"M001": EvidenceStatus.BROKEN},
            now=NOW,
        )

        assert any(
            item.kind == AuditKind.NEEDS_REVIEW
            for item in report.findings
        )
        assert not any(item.kind == AuditKind.STALE for item in report.findings)


def test_applying_contradiction_marks_both_and_logs_transitions(tmp_path):
    with MemoryRepository(tmp_path / "apply.db") as repository:
        add_memory(repository, "M001", "PostgreSQL")
        add_memory(repository, "M002", "MongoDB")
        auditor = MemoryAuditor(repository)

        report = auditor.audit(now=NOW)
        outcomes = auditor.apply_lifecycle_findings(report)

        assert outcomes == {
            "M001": "CONTRADICTED",
            "M002": "CONTRADICTED",
        }
        assert repository.get_memory("M001").status == MemoryStatus.CONTRADICTED
        assert repository.get_memory("M002").status == MemoryStatus.CONTRADICTED
        assert repository.list_transition_logs("M001")[0]["new_status"] == "CONTRADICTED"


def test_unverified_or_missing_evidence_does_not_change_status(tmp_path):
    with MemoryRepository(tmp_path / "missing-evidence.db") as repository:
        add_memory(repository, "M001", "MongoDB")
        auditor = MemoryAuditor(repository)

        report = auditor.audit(
            evidence_status_by_memory={"M001": EvidenceStatus.UNVERIFIED},
            now=NOW,
        )
        outcomes = auditor.apply_lifecycle_findings(report)

        assert outcomes == {}
        assert repository.get_memory("M001").status == MemoryStatus.ACTIVE


def test_results_are_deterministic(tmp_path):
    with MemoryRepository(tmp_path / "deterministic.db") as repository:
        add_memory(repository, "M003", "MySQL")
        add_memory(repository, "M002", "MongoDB")
        add_memory(repository, "M001", "PostgreSQL")

        auditor = MemoryAuditor(repository)
        assert auditor.audit(now=NOW) == auditor.audit(now=NOW)