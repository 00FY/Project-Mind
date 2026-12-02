"""Read-time importance, confidence, and freshness scoring for memories."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from projectmind.memory.models import Memory


# Initial policy from the Member 2 scoring phase: freshness has a 90-day
# half-life and a small floor so old memories remain rankable for review.
FRESHNESS_HALF_LIFE_DAYS = 90.0
MIN_FRESHNESS = 0.05


@dataclass(frozen=True)
class MemoryScore:
    """A computed score; values are not persisted on the Memory model."""

    importance: float
    confidence: float
    freshness: float
    effective: float


def compute_freshness(memory: Memory, now: datetime | None = None) -> float:
    """Compute freshness from last verification, falling back to creation.

    Freshness uses exponential decay with a 90-day half-life. A future
    reference timestamp is treated as fresh rather than penalized.
    """

    reference = memory.last_verified_at or memory.created_at
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")

    age_days = max(0.0, (current - reference).total_seconds() / 86400.0)
    decayed = math.exp2(-age_days / FRESHNESS_HALF_LIFE_DAYS)
    return max(MIN_FRESHNESS, min(1.0, decayed))


def score_memory(memory: Memory, now: datetime | None = None) -> MemoryScore:
    """Combine persisted importance/confidence with computed freshness."""

    freshness = compute_freshness(memory, now)
    return MemoryScore(
        importance=memory.importance,
        confidence=memory.confidence,
        freshness=freshness,
        effective=memory.importance * memory.confidence * freshness,
    )


def effective_score(memory: Memory, now: datetime | None = None) -> float:
    """Return importance × confidence × freshness for downstream ranking."""

    return score_memory(memory, now).effective
