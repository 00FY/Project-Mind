"""Turn project analysis artifacts into evidence-backed memory candidates."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityType,
)
from projectmind.memory.enums import MemoryOrigin, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.models import Memory


class SourceArtifact(BaseModel):
    """A repository artifact available to deterministic or optional LLM extraction."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: EvidenceKind
    file_path: str = Field(min_length=1)
    content: str
    symbol: str | None = None
    allow_llm: bool = False

    @field_validator("file_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        normalized = value.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("file_path must be repository-relative.")
        if ".." in normalized.split("/"):
            raise ValueError("file_path cannot contain parent traversal.")
        return normalized


class FactDraft(BaseModel):
    """Validated claim text returned by an extraction provider."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: MemoryType
    content: str = Field(min_length=1, max_length=2000)
    subject: str | None = None
    value: str | None = None
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)

    @field_validator("content")
    @classmethod
    def content_must_be_trimmed(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content cannot be blank.")
        return value


class KnowledgeProvider(Protocol):
    """Optional provider for higher-level project interpretation."""

    def extract(self, artifact: SourceArtifact) -> Sequence[FactDraft | dict]:
        """Return structured claims grounded in the supplied artifact."""


class MemoryCandidate(BaseModel):
    """A not-yet-persisted memory paired with its provenance record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    memory: Memory
    evidence: Evidence


class KnowledgeExtractor:
    """Deterministic-first extractor with an optional, injected provider."""

    _CONFIG_LINE = re.compile(
        r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=]\s*(.*?)\s*$"
    )
    _SECRET_KEY = re.compile(
        r"(password|passwd|secret|token|api[_-]?key|credential|private[_-]?key)",
        re.IGNORECASE,
    )

    def __init__(self, provider: KnowledgeProvider | None = None) -> None:
        self.provider = provider

    def extract(
        self,
        *,
        entities: Iterable[CodeEntity] = (),
        relationships: Iterable[CodeRelationship] = (),
        artifacts: Iterable[SourceArtifact] = (),
        use_llm: bool = False,
        now: datetime | None = None,
    ) -> list[MemoryCandidate]:
        """Extract candidates in stable order; never persists them."""

        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")

        candidates: dict[str, MemoryCandidate] = {}

        entity_list = sorted(entities, key=lambda item: item.entity_id)
        entity_by_id = {item.entity_id: item for item in entity_list}

        for entity in entity_list:
            if entity.type in {EntityType.FILE, EntityType.IMPORT}:
                continue

            draft = FactDraft(
                type=MemoryType.ARCHITECTURE,
                content=(
                    f"{entity.type.value.title()} {entity.name} is defined "
                    f"in {entity.file}."
                ),
                subject=entity.name,
                value=entity.file,
                importance=0.55,
                confidence=0.95,
            )
            candidate = self._candidate(
                draft=draft,
                kind=EvidenceKind.CODE,
                file_path=entity.file,
                symbol=entity.name,
                description=f"Code entity {entity.entity_id}.",
                origin=MemoryOrigin.DETERMINISTIC,
                now=timestamp,
            )
            candidates[candidate.memory.id] = candidate

        for relationship in sorted(
            relationships,
            key=lambda item: (
                item.source_entity_id,
                item.target_entity_id,
                item.relationship_type.value,
            ),
        ):
            source = entity_by_id.get(relationship.source_entity_id)
            target = entity_by_id.get(relationship.target_entity_id)
            if source is None or target is None:
                continue

            draft = FactDraft(
                type=MemoryType.RELATIONSHIP,
                content=(
                    f"{source.name} {relationship.relationship_type.value} "
                    f"{target.name}."
                ),
                subject=source.name,
                value=f"{relationship.relationship_type.value}:{target.name}",
                importance=0.55,
                confidence=0.95,
            )
            candidate = self._candidate(
                draft=draft,
                kind=EvidenceKind.CODE,
                file_path=source.file,
                symbol=(
                    source.name
                    if source.type not in {EntityType.FILE, EntityType.IMPORT}
                    else None
                ),
                description=(
                    f"{relationship.relationship_type.value} relationship "
                    f"from {source.entity_id} to {target.entity_id}."
                ),
                origin=MemoryOrigin.DETERMINISTIC,
                now=timestamp,
            )
            candidates[candidate.memory.id] = candidate

        for artifact in sorted(
            artifacts,
            key=lambda item: (item.file_path, item.symbol or ""),
        ):
            if artifact.kind == EvidenceKind.CONFIGURATION:
                for line_number, line in enumerate(
                    artifact.content.splitlines(), start=1
                ):
                    match = self._CONFIG_LINE.match(line)
                    if not match:
                        continue

                    key, value = match.groups()
                    value = value.split("#", maxsplit=1)[0].strip()
                    if not value or self._SECRET_KEY.search(key):
                        continue

                    draft = FactDraft(
                        type=MemoryType.FACT,
                        content=f"{key} is configured as {value}.",
                        subject=key,
                        value=value,
                        importance=0.55,
                        confidence=0.95,
                    )
                    candidate = self._candidate(
                        draft=draft,
                        kind=artifact.kind,
                        file_path=artifact.file_path,
                        symbol=artifact.symbol,
                        description=f"Configuration line {line_number}.",
                        claim_pattern=line.strip(),
                        origin=MemoryOrigin.DETERMINISTIC,
                        now=timestamp,
                    )
                    candidates[candidate.memory.id] = candidate

            if use_llm and self.provider is not None and artifact.allow_llm:
                raw_drafts = self.provider.extract(artifact)
                for raw_draft in raw_drafts:
                    draft = FactDraft.model_validate(raw_draft)
                    candidate = self._candidate(
                        draft=draft,
                        kind=artifact.kind,
                        file_path=artifact.file_path,
                        symbol=artifact.symbol,
                        description="Extracted from the supplied source artifact.",
                        origin=MemoryOrigin.LLM,
                        now=timestamp,
                    )
                    candidates[candidate.memory.id] = candidate

        return [candidates[key] for key in sorted(candidates)]

    @staticmethod
    def _candidate(
        *,
        draft: FactDraft,
        kind: EvidenceKind,
        file_path: str,
        symbol: str | None,
        description: str,
        origin: MemoryOrigin,
        now: datetime,
        claim_pattern: str | None = None,
    ) -> MemoryCandidate:
        identity = "|".join(
            (
                draft.type.value,
                draft.content,
                file_path,
                symbol or "",
                claim_pattern or "",
            )
        )
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        memory_id = f"mem_{digest}"
        evidence_id = f"evi_{digest}"

        evidence = Evidence(
            id=evidence_id,
            kind=kind,
            file_path=file_path,
            symbol=symbol,
            description=description,
            claim_pattern=claim_pattern,
        )
        memory = Memory(
            id=memory_id,
            type=draft.type,
            content=draft.content,
            subject=draft.subject,
            value=draft.value,
            importance=draft.importance,
            confidence=draft.confidence,
            origin=origin,
            created_at=now,
            updated_at=now,
            evidence=[evidence_id],
            related_entities=[symbol] if symbol else [],
        )
        return MemoryCandidate(memory=memory, evidence=evidence)