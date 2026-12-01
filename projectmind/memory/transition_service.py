from .enums import MemoryStatus
from .lifecycle import (
    LifecycleTransition,
    MemoryLifecycleEngine,
)
from .models import Memory, utc_now
from .repository import MemoryRepository


class MemoryTransitionService:
    """
    Coordinates lifecycle decisions with persistent storage.

    The lifecycle engine determines whether a transition is valid.
    The transition service applies temporal semantics.
    The repository atomically persists the resulting state and
    transition history.
    """

    def __init__(
        self,
        repository: MemoryRepository,
        lifecycle_engine: MemoryLifecycleEngine | None = None,
    ) -> None:
        self.repository = repository
        self.lifecycle_engine = (
            lifecycle_engine
            or MemoryLifecycleEngine()
        )

    def transition(
        self,
        memory_id: str,
        new_status: MemoryStatus,
        reason: str,
    ) -> tuple[Memory, LifecycleTransition]:
        """
        Apply and atomically persist a lifecycle transition.
        """

        memory = self.repository.get_memory(
            memory_id
        )

        updated_memory, transition = (
            self.lifecycle_engine.transition(
                memory,
                new_status,
                reason,
            )
        )

        if new_status == MemoryStatus.HISTORICAL:
            updated_memory = updated_memory.model_copy(
                update={"valid_until": transition.changed_at}
            )

        elif (
            new_status == MemoryStatus.ACTIVE
            and memory.status in {
                MemoryStatus.STALE,
                MemoryStatus.NEEDS_REVIEW,
            }
        ):
            updated_memory = updated_memory.model_copy(
                update={"last_verified_at": transition.changed_at}
            )

        self.repository.apply_lifecycle_transition(
            updated_memory,
            transition,
        )

        return updated_memory, transition


    def supersede(
        self,
        old_memory_id: str,
        new_memory: Memory,
    ) -> tuple[Memory, Memory]:

        old_memory = self.repository.get_memory(old_memory_id)

        if new_memory.status != MemoryStatus.ACTIVE:
            raise ValueError(
                "Superseding memory must have ACTIVE status."
            )

        if new_memory.valid_from is None:
            raise ValueError(
                "Superseding memory must have valid_from."
            )

        if old_memory_id == new_memory.id:
            raise ValueError(
                "A memory cannot supersede itself."
            )

        # Build the historical version of the old memory.
        historical_old = old_memory.model_copy(
            update={
                "status": MemoryStatus.HISTORICAL,
                "updated_at": utc_now(),
                "valid_until": new_memory.valid_from,
                "superseded_by": new_memory.id,
            }
        )

        # Build the lifecycle transition using the same timestamp
        # that will be persisted on the historical memory.
        transition = LifecycleTransition(
            memory_id=old_memory.id,
            old_status=old_memory.status,
            new_status=MemoryStatus.HISTORICAL,
            reason=f"superseded by {new_memory.id}",
            changed_at=historical_old.updated_at,
        )

        # Validate the transition through the existing lifecycle engine.
        self.lifecycle_engine.transition(
            old_memory,
            MemoryStatus.HISTORICAL,
            transition.reason,
        )

        # Persist everything atomically.
        self.repository.supersede_memories(
            old_memory=historical_old,
            new_memory=new_memory,
            transition=transition,
        )

        return (
            self.repository.get_memory(old_memory.id),
            self.repository.get_memory(new_memory.id),
        )
