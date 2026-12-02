
"""Memory-level, impact-aware evidence verification and integrity reporting."""

from collections import defaultdict
from dataclasses import dataclass

from projectmind.memory.evidence import EvidenceStatus
from projectmind.memory.evidence_verifier import (
    EvidenceVerification,
    EvidenceVerifier,
)
from projectmind.memory.repository import MemoryRepository
from projectmind.memory.impact import ImpactReport

from projectmind.memory.evidence_verification_contracts import (
    EvidenceIntegritySummary,
    ImpactVerificationItem,
    ImpactVerificationReport,
    IntegrityOffender,
    MemoryEvidenceVerificationContract,
)

from projectmind.memory.enums import MemoryStatus
from projectmind.memory.lifecycle import LifecycleTransitionError
from projectmind.memory.transition_service import MemoryTransitionService


@dataclass(frozen=True)
class MemoryEvidenceVerification:
    """Aggregated verification result for one memory."""

    memory_id: str
    status: EvidenceStatus
    evidence_results: tuple[EvidenceVerification, ...]
    reason: str


class EvidenceVerificationService:
    """Coordinates evidence verification and repository persistence."""

    STATUS_PRIORITY = {
        EvidenceStatus.VALID: 0,
        EvidenceStatus.UNVERIFIED: 1,
        EvidenceStatus.CHANGED: 2,
        EvidenceStatus.BROKEN: 3,
    }

    def __init__(
        self,
        repository: MemoryRepository,
        verifier: EvidenceVerifier,
        transition_service: MemoryTransitionService | None = None,
    ):
        self.repository = repository
        self.verifier = verifier
        self.transition_service = (
            transition_service or MemoryTransitionService(repository)
        )

    def verify_memory(
        self,
        memory_id: str,
    ) -> MemoryEvidenceVerification:
        """Verify and aggregate all evidence linked to one memory."""

        return self.verify_memories([memory_id])[memory_id]

    def verify_memories(
        self,
        memory_ids: list[str],
    ) -> dict[str, MemoryEvidenceVerification]:
        """Verify evidence for multiple memories and persist atomically."""

        unique_memory_ids = list(dict.fromkeys(memory_ids))

        if not unique_memory_ids:
            return {}

        evidence_by_memory = (
            self.repository.list_evidence_for_memories(
                unique_memory_ids
            )
        )

        # Shared evidence is verified only once.
        verification_by_evidence: dict[
            str, EvidenceVerification
        ] = {}

        for evidence_list in evidence_by_memory.values():
            for evidence in evidence_list:
                if evidence.id not in verification_by_evidence:
                    verification_by_evidence[evidence.id] = (
                        self.verifier.verify(evidence)
                    )

        updates = [
            {
                "evidence_id": result.evidence_id,
                "status": result.status,
                "last_checked_at": result.last_checked_at,
                "content_hash": result.content_hash,
            }
            for result in verification_by_evidence.values()
        ]

        if updates:
            self.repository.apply_evidence_verifications(updates)

        aggregated = {}

        for memory_id in unique_memory_ids:
            evidence_list = evidence_by_memory.get(memory_id, [])

            results = tuple(
                verification_by_evidence[evidence.id]
                for evidence in evidence_list
            )

            if not results:
                aggregated[memory_id] = MemoryEvidenceVerification(
                    memory_id=memory_id,
                    status=EvidenceStatus.UNVERIFIED,
                    evidence_results=(),
                    reason="Memory has no linked evidence.",
                )
                continue

            overall_status = max(
                (result.status for result in results),
                key=self.STATUS_PRIORITY.__getitem__,
            )

            aggregated[memory_id] = MemoryEvidenceVerification(
                memory_id=memory_id,
                status=overall_status,
                evidence_results=results,
                reason=(
                    f"Aggregated from {len(results)} evidence record(s)."
                ),
            )

        return aggregated

    def verify_impacted(
        self,
        impact_report: ImpactReport,
    ) -> ImpactVerificationReport:
        """
        Verify only memories marked for verification in an impact report.

        Unaffected memories are never passed to verify_memories().
        """

        impacted_items = [
            item
            for item in impact_report.impacted
            if item.requires_verification
        ]

        memory_ids = list(dict.fromkeys(
            item.memory_id for item in impacted_items
        ))

        verification_results = self.verify_memories(memory_ids)

        paired_results = []

        for item in impacted_items:
            verification = verification_results[item.memory_id]

            verification_contract = (
                MemoryEvidenceVerificationContract(
                    memory_id=verification.memory_id,
                    status=verification.status,
                    evidence_results=[
                        result.__dict__
                        for result in verification.evidence_results
                    ],
                    reason=verification.reason,
                )
            )

            paired_results.append(
                ImpactVerificationItem(
                    memory_id=item.memory_id,
                    severity=str(item.severity),
                    reasons=[
                        reason.model_dump(mode="json")
                        for reason in item.reasons
                    ],
                    is_indirect=item.is_indirect,
                    verification=verification_contract,
                )
            )

        return ImpactVerificationReport(
            commit=impact_report.commit,
            file=impact_report.file,
            results=paired_results,
        )

    def integrity_summary(self) -> EvidenceIntegritySummary:
        """
        Summarize persisted evidence status without re-verifying anything.
        """

        evidence_records = self.repository.list_evidence()

        status_counts = {
            status.value: 0
            for status in EvidenceStatus
        }

        memory_stats = defaultdict(
            lambda: {
                "broken": 0,
                "changed": 0,
                "no_baseline": 0,
            }
        )

        oldest_checked = None

        # Read evidence and its linked memories.
        all_memories = self.repository.list_memories()
        evidence_by_memory = self.repository.list_evidence_for_memories(
            [memory.id for memory in all_memories]
        )

        for evidence in evidence_records:
            status_counts[evidence.status.value] += 1

            if evidence.last_checked_at is not None:
                if (
                    oldest_checked is None
                    or evidence.last_checked_at < oldest_checked
                ):
                    oldest_checked = evidence.last_checked_at

        for memory_id, linked_evidence in evidence_by_memory.items():
            for evidence in linked_evidence:
                stats = memory_stats[memory_id]

                if evidence.status == EvidenceStatus.BROKEN:
                    stats["broken"] += 1

                elif evidence.status == EvidenceStatus.CHANGED:
                    stats["changed"] += 1

                if evidence.content_hash is None:
                    stats["no_baseline"] += 1

        broken_memories = sum(
            stats["broken"] > 0
            for stats in memory_stats.values()
        )

        changed_memories = sum(
            stats["changed"] > 0
            for stats in memory_stats.values()
        )

        memories_without_baseline = sum(
            stats["no_baseline"] > 0
            for stats in memory_stats.values()
        )

        offenders = []

        for memory_id, stats in memory_stats.items():
            if (
                stats["broken"]
                or stats["changed"]
                or stats["no_baseline"]
            ):
                offenders.append(
                    IntegrityOffender(
                        memory_id=memory_id,
                        broken_evidence=stats["broken"],
                        changed_evidence=stats["changed"],
                        evidence_without_baseline=stats["no_baseline"],
                    )
                )

        offenders.sort(
            key=lambda offender: (
                -offender.broken_evidence,
                -offender.changed_evidence,
                -offender.evidence_without_baseline,
                offender.memory_id,
            )
        )

        return EvidenceIntegritySummary(
            evidence_by_status=status_counts,
            memories_with_broken_evidence=broken_memories,
            memories_with_changed_evidence=changed_memories,
            memories_without_baseline=memories_without_baseline,
            oldest_last_checked_at=oldest_checked,
            worst_offenders=offenders[:10],
        )

    def apply_memory_review_findings(
        self,
        verifications: dict[str, MemoryEvidenceVerification],
        *,
        auto_reactivate: bool = False,
    ) -> dict[str, str]:
        """Apply conservative lifecycle actions for verified evidence findings.

        Changed or broken evidence prompts review; it does not prove a memory
        false. Missing or unverified evidence never changes memory status.
        Each transition is persisted separately so one failure does not stop
        the remaining memories.
        """
        outcomes: dict[str, str] = {}

        for memory_id in sorted(verifications):
            verification = verifications[memory_id]

            try:
                memory = self.repository.get_memory(memory_id)
            except Exception:
                outcomes[memory_id] = "FAILED"
                continue

            target_status: MemoryStatus | None = None

            if (
                verification.status
                in {EvidenceStatus.CHANGED, EvidenceStatus.BROKEN}
                and memory.status == MemoryStatus.ACTIVE
            ):
                target_status = MemoryStatus.NEEDS_REVIEW
            elif (
                verification.status == EvidenceStatus.VALID
                and auto_reactivate
                and memory.status
                in {MemoryStatus.STALE, MemoryStatus.NEEDS_REVIEW}
            ):
                target_status = MemoryStatus.ACTIVE

            if target_status is None:
                outcomes[memory_id] = "UNCHANGED"
                continue

            lifecycle = self.transition_service.lifecycle_engine
            if not lifecycle.can_transition(memory.status, target_status):
                outcomes[memory_id] = "TRANSITION_NOT_ALLOWED"
                continue

            reason = (
                "Linked evidence changed or broke; verify whether the memory "
                "is still correct."
                if target_status == MemoryStatus.NEEDS_REVIEW
                else "Evidence was verified and automatic reactivation was enabled."
            )

            try:
                self.transition_service.transition(
                    memory_id,
                    target_status,
                    reason,
                )
            except LifecycleTransitionError:
                outcomes[memory_id] = "TRANSITION_REJECTED"
            except Exception:
                outcomes[memory_id] = "FAILED"
            else:
                outcomes[memory_id] = target_status.value

        return outcomes
