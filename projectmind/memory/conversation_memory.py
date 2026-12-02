"""Keep final, user-confirmed decisions from a conversation as memory."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Protocol
from urllib.error import URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, field_validator

from projectmind.memory.enums import MemoryOrigin, MemoryStatus, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.knowledge_extraction import MemoryCandidate
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository


class ConversationTurn(BaseModel):
    """One input turn; the processor never stores turns verbatim."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    turn_id: str = Field(min_length=1)
    role: str = Field(pattern=r"^(user|assistant)$")
    content: str = Field(min_length=1)
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware.")
        return value


class FinalDecisionDraft(BaseModel):
    """A provider's structured interpretation of the final user decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=500)
    rationale: str | None = Field(default=None, max_length=1500)
    source_turn_ids: list[str] = Field(min_length=1)
    user_confirmed: bool = False
    is_final: bool = False
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)

    @field_validator("subject", "value", "rationale")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class ConversationDecisionProvider(Protocol):
    """Optional LLM or rules adapter that consolidates a complete dialogue."""

    def extract_final_decisions(
        self,
        turns: Sequence[ConversationTurn],
    ) -> Sequence[FinalDecisionDraft | dict]:
        """Return only final decisions, citing their supporting turn IDs."""


class OpenAICompatibleDecisionProvider:
    """Structured decision extraction through an OpenAI-compatible endpoint.

    The default endpoint is local Ollama. A remote endpoint is used only when
    explicitly configured by the caller. The standard library HTTP client is
    used so the core package gains no provider dependency.
    """

    _SYSTEM_PROMPT = """Extract only final, user-confirmed project decisions from the dialogue.
Ignore questions, proposals, hypotheticals, assistant suggestions, and options
that the user later rejected. Keep one final value per subject. Include a short
rationale only when the user stated one. Cite exact turn_id values from user
turns that support the final decision. If no decision was clearly finalized,
return an empty decisions array.

Return only JSON in this shape:
{"decisions":[{"subject":"Database","value":"PostgreSQL",
"rationale":"... or null","source_turn_ids":["t1","t4"],
"user_confirmed":true,"is_final":true,"confidence":0.9}]}
"""

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "http://localhost:11434/v1",
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not model.strip():
            raise ValueError("model cannot be blank.")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must use http:// or https://.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self.model = model.strip()
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def extract_final_decisions(
        self,
        turns: Sequence[ConversationTurn],
    ) -> Sequence[FinalDecisionDraft]:
        transcript = [
            {
                "turn_id": turn.turn_id,
                "role": turn.role,
                "content": turn.content,
            }
            for turn in turns
        ]
        body = json.dumps(
            {
                "model": self.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": self._SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(transcript, ensure_ascii=False),
                    },
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        request = Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                completion = json.loads(response.read().decode("utf-8"))
            content = completion["choices"][0]["message"]["content"]
            extracted = json.loads(content)
            raw_decisions = extracted["decisions"]
            if not isinstance(raw_decisions, list):
                raise ValueError("decisions must be a JSON array.")
            return [
                FinalDecisionDraft.model_validate(item)
                for item in raw_decisions
            ]
        except (URLError, TimeoutError, OSError) as exc:
            raise ValueError("Conversation decision provider request failed.") from exc
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(
                "Conversation decision provider returned invalid JSON."
            ) from exc


class ConversationMemoryProcessor:
    """Convert confirmed final decisions into evidence-linked candidates."""

    def __init__(
        self,
        provider: ConversationDecisionProvider | None = None,
    ) -> None:
        self.provider = provider

    def process(
        self,
        conversation_id: str,
        turns: Sequence[ConversationTurn],
        *,
        now: datetime | None = None,
    ) -> list[MemoryCandidate]:
        """Return candidates for final decisions; retain no raw transcript."""

        if not conversation_id.strip():
            raise ValueError("conversation_id cannot be blank.")
        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        if self.provider is None or not turns:
            return []

        turn_ids = [turn.turn_id for turn in turns]
        if len(turn_ids) != len(set(turn_ids)):
            raise ValueError("turn_id values must be unique per conversation.")
        turns_by_id = {turn.turn_id: turn for turn in turns}

        drafts = [
            FinalDecisionDraft.model_validate(raw)
            for raw in self.provider.extract_final_decisions(turns)
        ]
        finals = [
            draft
            for draft in drafts
            if draft.is_final and draft.user_confirmed
        ]

        subjects: set[str] = set()
        candidates: list[MemoryCandidate] = []
        for draft in finals:
            subject_key = draft.subject.casefold()
            if subject_key in subjects:
                raise ValueError(
                    f"Provider returned multiple final values for {draft.subject!r}."
                )
            subjects.add(subject_key)

            cited_turns = [turns_by_id.get(turn_id) for turn_id in draft.source_turn_ids]
            if any(turn is None for turn in cited_turns):
                raise ValueError("Decision cites an unknown conversation turn.")
            if not any(turn.role == "user" for turn in cited_turns if turn):
                raise ValueError("A final decision must cite at least one user turn.")

            source_ids = sorted(set(draft.source_turn_ids))
            stable_key = "|".join(
                (conversation_id, draft.subject.casefold(), draft.value.casefold(), *source_ids)
            )
            digest = hashlib.sha256(stable_key.encode("utf-8")).hexdigest()[:24]
            evidence_id = f"evi_convo_{digest}"
            memory_id = f"mem_convo_{digest}"
            content = f"{draft.subject} = {draft.value}."
            if draft.rationale:
                content += f" Rationale: {draft.rationale}"

            evidence = Evidence(
                id=evidence_id,
                kind=EvidenceKind.DOCUMENT,
                description=(
                    f"User-confirmed final decision from conversation "
                    f"{conversation_id}; source turns: {', '.join(source_ids)}."
                ),
            )
            memory = Memory(
                id=memory_id,
                type=MemoryType.DECISION,
                content=content,
                subject=draft.subject,
                value=draft.value,
                importance=0.8,
                confidence=draft.confidence,
                origin=MemoryOrigin.USER,
                status=MemoryStatus.ACTIVE,
                created_at=timestamp,
                updated_at=timestamp,
                valid_from=timestamp,
                evidence=[evidence_id],
            )
            candidates.append(MemoryCandidate(memory=memory, evidence=evidence))

        return sorted(
            candidates,
            key=lambda item: (item.memory.subject or "", item.memory.id),
        )

    @staticmethod
    def persist(
        repository: MemoryRepository,
        candidates: Sequence[MemoryCandidate],
    ) -> list[Memory]:
        """Persist final candidates idempotently through the existing repository."""

        stored: list[Memory] = []
        for candidate in candidates:
            memory = candidate.memory
            try:
                existing = repository.get_memory(memory.id)
            except KeyError:
                existing = None
            if existing is not None:
                stored.append(existing)
                continue

            current = repository.get_current(memory.subject or "")
            if current is not None:
                if current.value == memory.value:
                    stored.append(current)
                    continue
                raise ValueError(
                    f"A different active decision already exists for "
                    f"{memory.subject!r}; reconcile it through memory evolution."
                )

            try:
                repository.get_evidence(candidate.evidence.id)
            except KeyError:
                repository.create_evidence(candidate.evidence)

            repository.create_memory(memory)
            stored.append(repository.get_memory(memory.id))
        return stored
