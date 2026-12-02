from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from projectmind.code_intelligence.indexer import CodeIndexer
from projectmind.core.interfaces import (
    AuditReport,
    KnowledgeItem,
    ProjectMemory,
    ProjectSummary,
    ValidationStatus,
)
from projectmind.core.interfaces import (
    MemoryStatus as CoreMemoryStatus,
)
from projectmind.memory.code_snapshot import FileSystemCodeSnapshotProvider
from projectmind.memory.evidence import EvidenceKind
from projectmind.memory.evidence_verification_service import EvidenceVerificationService
from projectmind.memory.evidence_verifier import EvidenceVerifier
from projectmind.memory.knowledge_extraction import KnowledgeExtractor, SourceArtifact
from projectmind.memory.memory_auditor import AuditKind, MemoryAuditor

from .enums import MemoryStatus, MemoryType
from .models import Memory
from .repository import MemoryRepository
from .scoring import effective_score


class SQLiteProjectMemory(ProjectMemory):
    """
    Member 2 implementation of Member 4's ProjectMemory interface.

    Exposes the persistent SQLite memory engine through the shared
    ProjectMind core contract.
    """

    _STATUS_MAP = {
        MemoryStatus.ACTIVE: ValidationStatus.CURRENT,
        MemoryStatus.STALE: ValidationStatus.STALE,
        MemoryStatus.HISTORICAL: ValidationStatus.HISTORICAL,
        MemoryStatus.CONTRADICTED: ValidationStatus.CONTRADICTED,
        MemoryStatus.NEEDS_REVIEW: ValidationStatus.STALE,
    }

    _CATEGORY_MAP = {
        MemoryType.GOAL: "goal",
        MemoryType.ARCHITECTURE: "architecture",
        MemoryType.DECISION: "decision",
        MemoryType.CONSTRAINT: "constraint",
        MemoryType.HISTORY: "history",
        MemoryType.REQUIREMENT: "constraint",
        MemoryType.NON_GOAL: "constraint",
        MemoryType.FACT: "history",
        MemoryType.RATIONALE: "decision",
        MemoryType.ISSUE: "history",
        MemoryType.RELATIONSHIP: "history",
    }

    def __init__(
        self,
        repository: MemoryRepository,
        project_root: str | Path | None = None,
    ) -> None:
        self.repository = repository
        self.project_root = Path(project_root or Path.cwd()).resolve()

    def _to_knowledge_item(self, memory: Memory) -> KnowledgeItem:
        return KnowledgeItem(
            id=memory.id,
            category=self._CATEGORY_MAP[memory.type],
            title=self._build_title(memory),
            content=memory.content,
            status=self._STATUS_MAP[memory.status],
            evidence=list(memory.evidence),
            created_at=memory.created_at,
            updated_at=memory.updated_at,
            relevance_score=effective_score(memory),
        )

    @staticmethod
    def _build_title(memory: Memory) -> str:
        if memory.subject:
            return memory.subject

        words = memory.content.strip().split()

        if not words:
            return memory.type.value

        title = " ".join(words[:10])

        if len(words) > 10:
            title += "..."

        return title

    def get_project_summary(self) -> ProjectSummary:
        memories = self.repository.list_memories()

        goals = [
            memory.content
            for memory in memories
            if memory.type == MemoryType.GOAL and memory.status == MemoryStatus.ACTIVE
        ]

        key_decisions = [
            memory.content
            for memory in memories
            if memory.type == MemoryType.DECISION and memory.status == MemoryStatus.ACTIVE
        ]

        active_constraints = [
            memory.content
            for memory in memories
            if memory.type == MemoryType.CONSTRAINT and memory.status == MemoryStatus.ACTIVE
        ]

        try:
            constitution = self.repository.get_constitution()
        except KeyError:
            constitution = None
        if constitution is not None:
            goals = list(dict.fromkeys([constitution.goal, *goals]))
            key_decisions = list(dict.fromkeys([*constitution.decisions, *key_decisions]))
            active_constraints = list(
                dict.fromkeys(
                    [*constitution.constraints, *constitution.requirements, *active_constraints]
                )
            )

        return ProjectSummary(
            name=self.project_root.name,
            description="Persistent project knowledge and memory system.",
            goals=goals,
            tech_stack=[],
            key_decisions=key_decisions,
            active_constraints=active_constraints,
            last_updated=self._latest_update(memories),
        )

    @staticmethod
    def _latest_update(memories: list[Memory]) -> datetime:
        if not memories:
            return datetime.now(UTC)

        return max(memory.updated_at for memory in memories)

    def search_knowledge(
        self,
        query: str,
        limit: int = 10,
        categories: list[str] | None = None,
    ) -> list[KnowledgeItem]:

        query_terms = [term.lower() for term in query.split() if term.strip()]

        memories = self.repository.list_memories()

        if categories:
            allowed_types = {
                memory_type
                for memory_type, category in self._CATEGORY_MAP.items()
                if category in categories
            }

            memories = [memory for memory in memories if memory.type in allowed_types]

        scored: list[tuple[float, Memory]] = []

        for memory in memories:
            searchable = " ".join(
                filter(
                    None,
                    [
                        memory.content,
                        memory.subject,
                        memory.value,
                        memory.type.value,
                    ],
                )
            ).lower()

            if not query_terms:
                score = memory.importance
            else:
                matched = sum(1 for term in query_terms if term in searchable)

                if matched == 0:
                    continue

                score = matched / len(query_terms)

                # Importance is used as a deterministic tie-breaker.
                score += memory.importance * 0.01

            scored.append((score, memory))

        scored.sort(
            key=lambda item: (
                item[0],
                item[1].updated_at,
            ),
            reverse=True,
        )

        return [self._to_knowledge_item(memory) for _, memory in scored[:limit]]

    def audit_memory(self) -> AuditReport:
        now = datetime.now(UTC)
        memories = self.repository.list_memories()

        # Check evidence only for memories where an automatic status update
        # could be relevant. Historical and already-contradicted memories remain
        # untouched.
        checkable_statuses = {
            MemoryStatus.ACTIVE,
            MemoryStatus.STALE,
            MemoryStatus.NEEDS_REVIEW,
        }
        memory_ids = [memory.id for memory in memories if memory.status in checkable_statuses]

        snapshots = FileSystemCodeSnapshotProvider(self.project_root)
        evidence_service = EvidenceVerificationService(
            self.repository,
            EvidenceVerifier(snapshots),
        )
        verified = evidence_service.verify_memories(memory_ids)

        evidence_statuses = {memory_id: result.status for memory_id, result in verified.items()}

        # Re-index the current repository. These are current code facts, not
        # guesses based on a missing file or missing evidence.
        indexer = CodeIndexer(self.project_root)
        entities = indexer.index()

        # Extract current configuration facts from configuration files already
        # referenced by stored evidence.
        artifacts_by_key = {}
        for evidence in self.repository.list_evidence():
            if evidence.kind != EvidenceKind.CONFIGURATION or not evidence.file_path:
                continue

            snapshot = snapshots.get_snapshot(evidence.file_path)
            if snapshot is None:
                continue

            key = (evidence.file_path, evidence.symbol)
            artifacts_by_key[key] = SourceArtifact(
                kind=EvidenceKind.CONFIGURATION,
                file_path=evidence.file_path,
                content=snapshot.content,
                symbol=evidence.symbol,
            )

        current_candidates = KnowledgeExtractor().extract(
            entities=entities,
            relationships=indexer.relationships,
            artifacts=artifacts_by_key.values(),
            now=now,
        )

        auditor = MemoryAuditor(self.repository)
        findings_report = auditor.audit(
            current_candidates=current_candidates,
            evidence_status_by_memory=evidence_statuses,
            now=now,
        )
        auditor.apply_lifecycle_findings(findings_report)

        # Read again because the audit may have applied supported transitions.
        memories = self.repository.list_memories()

        stale_items = [
            self._to_knowledge_item(memory)
            for memory in memories
            if memory.status
            in {
                MemoryStatus.STALE,
                MemoryStatus.NEEDS_REVIEW,
            }
        ]
        contradicted_items = [
            self._to_knowledge_item(memory)
            for memory in memories
            if memory.status == MemoryStatus.CONTRADICTED
        ]
        missing_evidence = [
            self._to_knowledge_item(memory) for memory in memories if not memory.evidence
        ]

        recommendations = []
        duplicate_count = sum(
            finding.kind == AuditKind.DUPLICATE for finding in findings_report.findings
        )
        obsolete_count = sum(
            finding.kind == AuditKind.OBSOLETE for finding in findings_report.findings
        )

        if stale_items:
            recommendations.append("Review stale or review-required project memories.")
        if contradicted_items:
            recommendations.append("Resolve contradicted project memories.")
        if missing_evidence:
            recommendations.append("Add evidence references to unsupported memories.")
        if duplicate_count:
            recommendations.append(f"Audit found {duplicate_count} duplicate pair(s).")
        if obsolete_count:
            recommendations.append(f"Audit found {obsolete_count} obsolete memory item(s).")

        report = AuditReport(
            stale_items=stale_items,
            contradicted_items=contradicted_items,
            missing_evidence=missing_evidence,
            recommendations=recommendations,
            timestamp=now,
        )
        self.repository.save_audit_run(uuid4().hex, asdict(report))
        return report

    def _last_audit(self) -> datetime | None:
        runs = self.repository.list_audit_runs(limit=1)
        if not runs or not runs[0].get("timestamp"):
            return None
        return datetime.fromisoformat(runs[0]["timestamp"])

    def get_status(self) -> CoreMemoryStatus:
        memories = self.repository.list_memories()

        current_items = sum(memory.status == MemoryStatus.ACTIVE for memory in memories)

        stale_items = sum(
            memory.status
            in {
                MemoryStatus.STALE,
                MemoryStatus.NEEDS_REVIEW,
            }
            for memory in memories
        )

        contradicted_items = sum(memory.status == MemoryStatus.CONTRADICTED for memory in memories)

        healthy = True
        error_message = ""

        try:
            self.repository.list_memories()
        except Exception as exc:
            healthy = False
            error_message = str(exc)

        return CoreMemoryStatus(
            total_items=len(memories),
            current_items=current_items,
            stale_items=stale_items,
            contradicted_items=contradicted_items,
            last_audit=self._last_audit(),
            db_path=str(self.repository.db_path),
            is_healthy=healthy,
            error_message=error_message,
        )

    def is_healthy(self) -> bool:
        try:
            self.repository.list_memories()
            return True
        except Exception:
            return False
