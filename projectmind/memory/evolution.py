"""Compare incoming memory candidates with existing project knowledge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
import re

from projectmind.memory.enums import MemoryStatus
from projectmind.memory.knowledge_extraction import MemoryCandidate
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository
from projectmind.memory.transition_service import MemoryTransitionService


class EvolutionAction(StrEnum):
    ADD = "ADD"
    UPDATE = "UPDATE"
    SUPERSEDE = "SUPERSEDE"
    NOOP = "NOOP"


@dataclass(frozen=True)
class EvolutionResult:
    """Outcome of evaluating one incoming memory candidate."""

    action: EvolutionAction
    memory_id: str | None
    related_memory_ids: tuple[str, ...]
    reason: str
    requires_review: bool = False


class MemoryEvolutionService:
    """Apply idempotent ADD, UPDATE, SUPERSEDE, or NOOP decisions."""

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
    def _normalize(value: str | None) -> str:
        return re.sub(r"\s+", " ", value or "").strip().casefold()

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

    def _ensure_candidate_evidence(self, candidate: MemoryCandidate) -> None:
        """Persist the candidate's single provenance record if it is new."""
        memory = candidate.memory
        evidence = candidate.evidence

        if memory.status != MemoryStatus.ACTIVE:
            raise ValueError("Incoming memory candidates must be ACTIVE.")

        if memory.evidence != [evidence.id]:
            raise ValueError(
                "Candidate memory must reference exactly its paired evidence ID."
            )

        try:
            stored = self.repository.get_evidence(evidence.id)
        except KeyError:
            self.repository.create_evidence(evidence)
            return

        # A reused evidence ID must not silently point to a different source.
        if (
            stored.kind != evidence.kind
            or stored.file_path != evidence.file_path
            or stored.symbol != evidence.symbol
            or stored.description != evidence.description
            or stored.claim_pattern != evidence.claim_pattern
        ):
            raise ValueError(
                f"Evidence ID {evidence.id!r} already refers to another source."
            )

    def _prepare_new_memory(
        self,
        candidate: MemoryCandidate,
        now: datetime,
    ) -> Memory:
        memory = candidate.memory
        return memory.model_copy(
            update={
                "created_at": memory.created_at,
                "updated_at": now,
                "valid_from": memory.valid_from or memory.created_at,
                "status": MemoryStatus.ACTIVE,
            }
        )

    def evolve_many(
        self,
        candidates: list[MemoryCandidate] | tuple[MemoryCandidate, ...],
        *,
        confirm_replacement: bool = False,
        now: datetime | None = None,
    ) -> list[EvolutionResult]:
        """Evolve candidates in deterministic order through the same policy."""
        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")

        ordered = sorted(
            candidates,
            key=lambda candidate: (
                (candidate.memory.subject or "").casefold(),
                candidate.memory.id,
            ),
        )

        return [
            self.evolve(
                candidate,
                confirm_replacement=confirm_replacement,
                now=timestamp,
            )
            for candidate in ordered
        ]

    def evolve(
        self,
        candidate: MemoryCandidate,
        *,
        confirm_replacement: bool = False,
        now: datetime | None = None,
    ) -> EvolutionResult:
        """Compare a candidate with current knowledge and persist its action.

        Different values for the same subject are left untouched unless
        `confirm_replacement=True`. Duplicates are never deleted or merged.
        """
        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")

        incoming = candidate.memory
        if not incoming.id.strip():
            raise ValueError("Candidate memory ID cannot be blank.")

        try:
            stored_by_id = self.repository.get_memory(incoming.id)
        except KeyError:
            stored_by_id = None

        if stored_by_id is not None:
            if self._same_claim(stored_by_id, incoming):
                return EvolutionResult(
                    action=EvolutionAction.NOOP,
                    memory_id=stored_by_id.id,
                    related_memory_ids=(stored_by_id.id,),
                    reason="This candidate is already stored.",
                )
            raise ValueError(
                f"Memory ID {incoming.id!r} already belongs to another claim."
            )

        all_memories = self.repository.list_memories()
        subject_memories = [
            memory
            for memory in all_memories
            if memory.status != MemoryStatus.HISTORICAL
            and self._same_subject(memory, incoming)
        ]
        subject_memories.sort(key=lambda memory: memory.id)

        if len(subject_memories) > 1:
            return EvolutionResult(
                action=EvolutionAction.NOOP,
                memory_id=None,
                related_memory_ids=tuple(
                    memory.id for memory in subject_memories
                ),
                reason="Multiple current memories share this subject; review them first.",
                requires_review=True,
            )

        existing = subject_memories[0] if subject_memories else None

        if existing is None:
            # Catch exact active duplicates even when the candidate has no
            # structured subject/value fields.
            duplicate = next(
                (
                    memory
                    for memory in all_memories
                    if memory.status == MemoryStatus.ACTIVE
                    and memory.type == incoming.type
                    and self._normalize(memory.content)
                    == self._normalize(incoming.content)
                ),
                None,
            )
            if duplicate is not None:
                return EvolutionResult(
                    action=EvolutionAction.NOOP,
                    memory_id=duplicate.id,
                    related_memory_ids=(duplicate.id,),
                    reason="An equivalent active memory already exists.",
                )

            self._ensure_candidate_evidence(candidate)
            new_memory = self._prepare_new_memory(candidate, timestamp)
            self.repository.create_memory(new_memory)
            return EvolutionResult(
                action=EvolutionAction.ADD,
                memory_id=new_memory.id,
                related_memory_ids=(),
                reason="No equivalent current memory exists.",
            )

        same_claim = self._same_claim(existing, incoming)

        # Do not silently reactivate stale, contradicted, or review-required
        # memories by updating their status to ACTIVE.
        if existing.status != MemoryStatus.ACTIVE:
            if not confirm_replacement:
                return EvolutionResult(
                    action=EvolutionAction.NOOP,
                    memory_id=existing.id,
                    related_memory_ids=(existing.id,),
                    reason=(
                        "The matching memory is not ACTIVE; explicit "
                        "replacement confirmation is required."
                    ),
                    requires_review=True,
                )

        if same_claim and existing.status == MemoryStatus.ACTIVE:
            new_evidence_ids = sorted(
                set(incoming.evidence) - set(existing.evidence)
            )
            content_changed = incoming.content != existing.content
            scores_improved = (
                incoming.importance > existing.importance
                or incoming.confidence > existing.confidence
            )

            if not new_evidence_ids and not content_changed and not scores_improved:
                return EvolutionResult(
                    action=EvolutionAction.NOOP,
                    memory_id=existing.id,
                    related_memory_ids=(existing.id,),
                    reason="The existing memory already has this claim and evidence.",
                )

            self._ensure_candidate_evidence(candidate)
            updated = existing.model_copy(
                update={
                    "content": incoming.content,
                    "importance": max(existing.importance, incoming.importance),
                    "confidence": max(existing.confidence, incoming.confidence),
                    "updated_at": timestamp,
                    "evidence": sorted(
                        set(existing.evidence) | set(incoming.evidence)
                    ),
                    "related_entities": sorted(
                        set(existing.related_entities)
                        | set(incoming.related_entities)
                    ),
                }
            )
            self.repository.update_memory(updated)
            return EvolutionResult(
                action=EvolutionAction.UPDATE,
                memory_id=existing.id,
                related_memory_ids=(existing.id,),
                reason="The same claim gained content, evidence, or confidence.",
            )

        if not confirm_replacement:
            return EvolutionResult(
                action=EvolutionAction.NOOP,
                memory_id=existing.id,
                related_memory_ids=(existing.id,),
                reason=(
                    "A different value exists for this subject; "
                    "replacement was not confirmed."
                ),
                requires_review=True,
            )

        new_memory = self._prepare_new_memory(candidate, timestamp)
        if (
            existing.valid_from is not None
            and new_memory.valid_from is not None
            and new_memory.valid_from < existing.valid_from
        ):
            raise ValueError(
                "A replacement cannot begin before the existing memory."
            )

        self._ensure_candidate_evidence(candidate)
        old_memory, stored_new_memory = self.transition_service.supersede(
            existing.id,
            new_memory,
        )
        return EvolutionResult(
            action=EvolutionAction.SUPERSEDE,
            memory_id=stored_new_memory.id,
            related_memory_ids=(old_memory.id, stored_new_memory.id),
            reason="The replacement was explicitly confirmed.",
        )