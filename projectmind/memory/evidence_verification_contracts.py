
"""Pydantic contracts for evidence verification and integrity reporting."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from projectmind.memory.evidence import EvidenceStatus


class ImpactVerificationItem(BaseModel):
    """Verification result paired with its original impact information."""

    model_config = ConfigDict(extra="forbid")

    memory_id: str
    severity: str
    reasons: list[dict]
    is_indirect: bool
    verification: "MemoryEvidenceVerificationContract"


class MemoryEvidenceVerificationContract(BaseModel):
    """Aggregated verification result for one memory."""

    model_config = ConfigDict(extra="forbid")

    memory_id: str
    status: EvidenceStatus
    evidence_results: list[dict]
    reason: str


class ImpactVerificationReport(BaseModel):
    """Verification results for only the memories in an impact report."""

    model_config = ConfigDict(extra="forbid")

    commit: str
    file: str
    results: list[ImpactVerificationItem]


class IntegrityOffender(BaseModel):
    """Memory requiring attention because of evidence integrity."""

    model_config = ConfigDict(extra="forbid")

    memory_id: str
    broken_evidence: int = 0
    changed_evidence: int = 0
    evidence_without_baseline: int = 0


class EvidenceIntegritySummary(BaseModel):
    """Stored evidence health snapshot; does not trigger verification."""

    model_config = ConfigDict(extra="forbid")

    evidence_by_status: dict[str, int]
    memories_with_broken_evidence: int
    memories_with_changed_evidence: int
    memories_without_baseline: int
    oldest_last_checked_at: datetime | None
    worst_offenders: list[IntegrityOffender] = Field(default_factory=list)
