from datetime import datetime, timezone
import json
from unittest.mock import patch

import pytest

from projectmind.memory.conversation_memory import (
    ConversationMemoryProcessor,
    ConversationTurn,
    OpenAICompatibleDecisionProvider,
)
from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.repository import MemoryRepository


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def turns():
    return [
        ConversationTurn(
            turn_id="t1",
            role="user",
            content="Let's use PostgreSQL.",
            created_at=NOW,
        ),
        ConversationTurn(
            turn_id="t2",
            role="assistant",
            content="Understood.",
            created_at=NOW,
        ),
        ConversationTurn(
            turn_id="t3",
            role="user",
            content="We considered MongoDB, but PostgreSQL is final.",
            created_at=NOW,
        ),
    ]


class FinalDecisionProvider:
    def __init__(self, decisions):
        self.decisions = decisions

    def extract_final_decisions(self, turns):
        return self.decisions


def final_decision(**overrides):
    decision = {
        "subject": "Database",
        "value": "PostgreSQL",
        "rationale": "The team selected it for the project.",
        "source_turn_ids": ["t1", "t3"],
        "user_confirmed": True,
        "is_final": True,
        "confidence": 0.9,
    }
    decision.update(overrides)
    return decision


def test_keeps_only_the_final_confirmed_decision_with_provenance():
    processor = ConversationMemoryProcessor(
        FinalDecisionProvider([final_decision()])
    )

    candidates = processor.process("session-1", turns(), now=NOW)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.memory.type == MemoryType.DECISION
    assert candidate.memory.subject == "Database"
    assert candidate.memory.value == "PostgreSQL"
    assert candidate.memory.status == MemoryStatus.ACTIVE
    assert candidate.memory.origin.value == "USER"
    assert candidate.memory.evidence == [candidate.evidence.id]
    assert "t1, t3" in candidate.evidence.description
    assert candidate.evidence.file_path is None


def test_ignores_unconfirmed_or_nonfinal_drafts():
    processor = ConversationMemoryProcessor(
        FinalDecisionProvider(
            [
                final_decision(is_final=False),
                final_decision(user_confirmed=False),
            ]
        )
    )

    assert processor.process("session-1", turns(), now=NOW) == []


def test_requires_a_user_turn_as_support():
    processor = ConversationMemoryProcessor(
        FinalDecisionProvider(
            [final_decision(source_turn_ids=["t2"])]
        )
    )

    with pytest.raises(ValueError, match="user turn"):
        processor.process("session-1", turns(), now=NOW)


def test_rejects_unknown_turn_ids_and_multiple_final_values():
    unknown = ConversationMemoryProcessor(
        FinalDecisionProvider([final_decision(source_turn_ids=["missing"])])
    )
    with pytest.raises(ValueError, match="unknown"):
        unknown.process("session-1", turns(), now=NOW)

    ambiguous = ConversationMemoryProcessor(
        FinalDecisionProvider(
            [
                final_decision(),
                final_decision(value="MongoDB"),
            ]
        )
    )
    with pytest.raises(ValueError, match="multiple final values"):
        ambiguous.process("session-1", turns(), now=NOW)


def test_persists_and_repeats_idempotently(tmp_path):
    repository = MemoryRepository(tmp_path / "conversation.db")
    processor = ConversationMemoryProcessor(
        FinalDecisionProvider([final_decision()])
    )
    candidates = processor.process("session-1", turns(), now=NOW)

    first = processor.persist(repository, candidates)
    second = processor.persist(repository, candidates)

    assert len(first) == len(second) == 1
    assert repository.list_memories() == first
    assert repository.get_evidence(first[0].evidence[0]).description
    repository.close()


def test_confirmed_conversation_decision_supersedes_existing_memory(tmp_path):
    repository = MemoryRepository(tmp_path / "conversation.db")

    original = ConversationMemoryProcessor(
        FinalDecisionProvider([final_decision()])
    )
    original_candidates = original.process("session-1", turns(), now=NOW)
    original.persist(repository, original_candidates)

    replacement = ConversationMemoryProcessor(
        FinalDecisionProvider([final_decision(value="MongoDB")])
    )
    replacement_candidates = replacement.process(
        "session-2",
        turns(),
        now=NOW,
    )
    stored = replacement.persist(repository, replacement_candidates)

    old = repository.get_memory(original_candidates[0].memory.id)
    current = repository.get_current("Database")

    assert old.status == MemoryStatus.HISTORICAL
    assert old.superseded_by == stored[0].id
    assert current is not None
    assert current.value == "MongoDB"
    assert repository.list_transition_logs(old.id)[0]["new_status"] == "HISTORICAL"

    repository.close()


def test_openai_compatible_provider_parses_structured_final_decision():
    completion = {
        "choices": [
            {
                "message": {
                    "content": json.dumps({"decisions": [final_decision()]})
                }
            }
        ]
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(completion).encode("utf-8")

    provider = OpenAICompatibleDecisionProvider(
        model="test-model",
        api_key="local-test-key",
    )
    with patch(
        "projectmind.memory.conversation_memory.urlopen",
        return_value=FakeResponse(),
    ) as mocked_urlopen:
        decisions = provider.extract_final_decisions(turns())

    assert len(decisions) == 1
    assert decisions[0].value == "PostgreSQL"
    request = mocked_urlopen.call_args.args[0]
    payload = json.loads(request.data.decode("utf-8"))
    transcript = json.loads(payload["messages"][1]["content"])
    assert payload["model"] == "test-model"
    assert transcript[-1]["turn_id"] == "t3"
    assert request.full_url == "http://localhost:11434/v1/chat/completions"


def test_openai_compatible_provider_rejects_invalid_response():
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices": []}'

    provider = OpenAICompatibleDecisionProvider(model="test-model")
    with patch(
        "projectmind.memory.conversation_memory.urlopen",
        return_value=FakeResponse(),
    ):
        with pytest.raises(ValueError, match="invalid JSON"):
            provider.extract_final_decisions(turns())
