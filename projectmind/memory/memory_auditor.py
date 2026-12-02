"""Audit project memories for stale, conflicting, duplicate, and obsolete data."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
import re
from collections.abc import Iterable, Mapping

from projectmind.memory.enums import MemoryStatus
from projectmind.memory.evidence import EvidenceStatus
from projectmind.memory.knowledge_extraction import MemoryCandidate
from projectmind.memory.lifecycle import LifecycleTransitionError
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository
from projectmind.memory.transition_service import MemoryTransitionService


class AuditKind(StrEnum):
    STALE = "STALE"
    CONTRADICTED = "CONTRADICTED"
    DUPLICATE = "DUPLICATE"
    OBSOLETE = "OBSOLETE"
    NEEDS_REVIEW = "NEEDS_REVIEW"


@dataclass(frozen=True)
class AuditFinding:
    """One deterministic auditor finding."""

    kind: AuditKind
    memory_ids: tuple[str, ...]
    subject: str | None
    reason: str


@dataclass(frozen=True)
class MemoryAuditReport:
    """Read-only audit results, ordered deterministically."""

    findings: tuple[AuditFinding, ...]


class MemoryAuditor:
    """Detect memory issues and apply only supported lifecycle transitions."""

    def __init__(
        self,
        repository: MemoryRepository,
        transition_service: MemoryTransitionService | None = None,
    ) -> None:
        self.repository = repository
        self.transition_service = (
            transition_service or MemoryTransitionService(repository)
        )

    @staticmethod
    def _normalize(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().casefold()

    @staticmethod
    def _intervals_overlap(left: Memory, right: Memory) -> bool:
        """Validity intervals are treated as [start, end)."""
        left_start = left.valid_from or left.created_at
        right_start = right.valid_from or right.created_at
        left_end = left.valid_until
        right_end = right.valid_until

        if left_end is not None and left_end <= right_start:
            return False
        if right_end is not None and right_end <= left_start:
            return False
        return True

    @classmethod
    def _same_claim(cls, left: Memory, right: Memory) -> bool:
        if left.type != right.type:
            return False

        if left.subject and right.subject and left.value and right.value:
            return (
                cls._normalize(left.subject) == cls._normalize(right.subject)
                and cls._normalize(left.value) == cls._normalize(right.value)
            )

        return cls._normalize(left.content) == cls._normalize(right.content)

    @classmethod
    def _same_subject(cls, left: Memory, right: Memory) -> bool:
        return bool(
            left.subject
            and right.subject
            and left.type == right.type
            and cls._normalize(left.subject) == cls._normalize(right.subject)
        )

    def audit(
        self,
        *,
        current_candidates: Iterable[MemoryCandidate] = (),
        evidence_status_by_memory: Mapping[str, EvidenceStatus] | None = None,
        now: datetime | None = None,
    ) -> MemoryAuditReport:
        """Find issues without changing stored memories.

        `current_candidates` must come from extraction against the current
        project snapshot. A different extracted value is positive evidence
        for a stale finding only when its evidence is linked and file-backed.
        """
        checked_at = now or datetime.now(timezone.utc)
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")

        memories = self.repository.list_memories()
        active = sorted(
            (memory for memory in memories if memory.status == MemoryStatus.ACTIVE),
            key=lambda memory: memory.id,
        )
        candidates = sorted(
            current_candidates,
            key=lambda candidate: (
                candidate.memory.subject or "",
                candidate.memory.id,
                candidate.evidence.id,
            ),
        )
        findings: list[AuditFinding] = []

        # Conflicts and duplicates between currently active stored memories.
        for index, left in enumerate(active):
            for right in active[index + 1:]:
                if not self._intervals_overlap(left, right):
                    continue

                if self._same_claim(left, right):
                    findings.append(
                        AuditFinding(
                            kind=AuditKind.DUPLICATE,
                            memory_ids=(left.id, right.id),
                            subject=left.subject or right.subject,
                            reason="Active memories contain the same claim.",
                        )
                    )
                elif (
                    self._same_subject(left, right)
                    and left.value
                    and right.value
                    and self._normalize(left.value) != self._normalize(right.value)
                ):
                    findings.append(
                        AuditFinding(
                            kind=AuditKind.CONTRADICTED,
                            memory_ids=(left.id, right.id),
                            subject=left.subject,
                            reason=(
                                "Active memories have different values for "
                                "the same subject during overlapping validity."
                            ),
                        )
                    )

        # A fresh, evidence-backed extracted claim can establish that an
        # existing active claim is stale. Missing evidence cannot.
        for memory in active:
            if not memory.subject or not memory.value:
                continue

            for candidate in candidates:
                current = candidate.memory
                if (
                    not candidate.evidence.file_path
                    or candidate.evidence.id not in current.evidence
                    or not self._same_subject(memory, current)
                    or not current.value
                    or self._normalize(memory.value)
                    == self._normalize(current.value)
                ):
                    continue

                findings.append(
                    AuditFinding(
                        kind=AuditKind.STALE,
                        memory_ids=(memory.id,),
                        subject=memory.subject,
                        reason=(
                            "A current evidence-backed extraction reports a "
                            "different value for this subject."
                        ),
                    )
                )
                break

        # Explicit expiry/supersession metadata identifies an active record
        # that should no longer be treated as current. Report it for review;
        # reconciliation belongs to Memory Evolution.
        active_by_id = {memory.id: memory for memory in active}
        for memory in active:
            expired = (
                memory.valid_until is not None
                and memory.valid_until <= checked_at
            )
            successor_is_active = False
            if memory.superseded_by:
                successor = active_by_id.get(memory.superseded_by)
                successor_is_active = successor is not None

            if expired or successor_is_active:
                findings.append(
                    AuditFinding(
                        kind=AuditKind.OBSOLETE,
                        memory_ids=(memory.id,),
                        subject=memory.subject,
                        reason=(
                            "Active memory has expired validity or an active "
                            "successor reference."
                        ),
                    )
                )

        # Changed/broken evidence signals review, not proof of staleness.
        for memory_id, status in sorted(
            (evidence_status_by_memory or {}).items()
        ):
            if status not in {EvidenceStatus.CHANGED, EvidenceStatus.BROKEN}:
                continue
            try:
                memory = self.repository.get_memory(memory_id)
            except KeyError:
                continue

            findings.append(
                AuditFinding(
                    kind=AuditKind.NEEDS_REVIEW,
                    memory_ids=(memory_id,),
                    subject=memory.subject,
                    reason=(
                        "Linked evidence changed or broke; verify the memory "
                        "before deciding whether it is stale."
                    ),
                )
            )

        findings.sort(
            key=lambda finding: (
                finding.kind.value,
                tuple(item.casefold() for item in finding.memory_ids),
                (finding.subject or "").casefold(),
                finding.reason,
            )
        )
        return MemoryAuditReport(findings=tuple(findings))

    def apply_lifecycle_findings(
        self,
        report: MemoryAuditReport,
    ) -> dict[str, str]:
        """Apply supported status findings, one memory per transaction.

        Duplicate and obsolete findings remain report-only so this auditor
        never deletes, merges, or prematurely historicizes a memory.
        """
        targets: dict[str, set[MemoryStatus]] = defaultdict(set)

        for finding in report.findings:
            if finding.kind == AuditKind.STALE:
                target = MemoryStatus.STALE
            elif finding.kind == AuditKind.CONTRADICTED:
                target = MemoryStatus.CONTRADICTED
            elif finding.kind == AuditKind.NEEDS_REVIEW:
                target = MemoryStatus.NEEDS_REVIEW
            else:
                continue

            for memory_id in finding.memory_ids:
                targets[memory_id].add(target)

        outcomes: dict[str, str] = {}

        for memory_id in sorted(targets):
            try:
                memory = self.repository.get_memory(memory_id)
            except Exception:
                outcomes[memory_id] = "FAILED"
                continue

            requested = targets[memory_id]
            # A direct contradiction is the clearest finding when multiple
            # findings apply. Otherwise stale outranks a review prompt.
            if MemoryStatus.CONTRADICTED in requested:
                target = MemoryStatus.CONTRADICTED
            elif MemoryStatus.STALE in requested:
                target = MemoryStatus.STALE
            else:
                target = MemoryStatus.NEEDS_REVIEW

            if memory.status == target:
                outcomes[memory_id] = "UNCHANGED"
                continue

            # Never weaken an existing finding automatically.
            if memory.status in {
                MemoryStatus.STALE,
                MemoryStatus.CONTRADICTED,
            } and target == MemoryStatus.NEEDS_REVIEW:
                outcomes[memory_id] = "UNCHANGED"
                continue

            lifecycle = self.transition_service.lifecycle_engine
            if not lifecycle.can_transition(memory.status, target):
                outcomes[memory_id] = "TRANSITION_NOT_ALLOWED"
                continue

            reason = (
                f"Memory audit found {target.value.lower()} evidence."
            )
            try:
                self.transition_service.transition(memory_id, target, reason)
            except LifecycleTransitionError:
                outcomes[memory_id] = "TRANSITION_REJECTED"
            except Exception:
                outcomes[memory_id] = "FAILED"
            else:
                outcomes[memory_id] = target.value

        return outcomes