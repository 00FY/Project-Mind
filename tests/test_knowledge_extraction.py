from datetime import UTC, datetime

import pytest
from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityType,
    RelationshipType,
)
from projectmind.memory.enums import MemoryOrigin, MemoryType
from projectmind.memory.evidence import EvidenceKind
from projectmind.memory.knowledge_extraction import (
    FactDraft,
    KnowledgeExtractor,
    SourceArtifact,
)


class FakeProvider:
    def __init__(self):
        self.calls = 0

    def extract(self, artifact):
        self.calls += 1
        return [
            {
                "type": "DECISION",
                "content": "The service uses PostgreSQL.",
                "subject": "Database",
                "value": "PostgreSQL",
                "importance": 0.8,
                "confidence": 0.75,
            }
        ]


def test_extracts_code_entities_and_relationships_with_evidence():
    auth = CodeEntity(
        entity_id="auth",
        qualified_name="AuthService",
        body_hash="fixture-auth",
        type=EntityType.CLASS,
        name="AuthService",
        file="src/auth.py",
        line_start=1,
        line_end=20,
    )
    api = CodeEntity(
        entity_id="api",
        qualified_name="api",
        body_hash="fixture-api",
        type=EntityType.FILE,
        name="api",
        file="src/api.py",
        line_start=1,
        line_end=12,
    )
    relationship = CodeRelationship(
        source_entity_id="api",
        target_entity_id="auth",
        relationship_type=RelationshipType.IMPORTS,
    )

    candidates = KnowledgeExtractor().extract(
        entities=[auth, api],
        relationships=[relationship],
    )

    assert len(candidates) == 2
    assert all(candidate.memory.evidence for candidate in candidates)
    assert all(candidate.evidence.file_path for candidate in candidates)
    assert any(
        candidate.memory.type == MemoryType.ARCHITECTURE
        and "AuthService" in candidate.memory.content
        for candidate in candidates
    )
    assert any(
        candidate.memory.type == MemoryType.RELATIONSHIP and "imports" in candidate.memory.content
        for candidate in candidates
    )


def test_extracts_configuration_and_skips_secret_keys(tmp_path):
    config = tmp_path / "settings.env"
    config.write_text(
        "DATABASE=postgres\nAPI_TOKEN=do-not-store\n",
        encoding="utf-8",
    )
    artifact = SourceArtifact(
        kind=EvidenceKind.CONFIGURATION,
        file_path="config/settings.env",
        content=config.read_text(encoding="utf-8"),
    )

    candidates = KnowledgeExtractor().extract(artifacts=[artifact])

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.memory.type == MemoryType.FACT
    assert candidate.memory.content == "DATABASE is configured as postgres."
    assert candidate.evidence.claim_pattern == "DATABASE=postgres"
    assert candidate.memory.evidence == [candidate.evidence.id]


def test_llm_provider_is_opt_in_and_evidence_is_bound_to_source():
    provider = FakeProvider()
    artifact = SourceArtifact(
        kind=EvidenceKind.DOCUMENT,
        file_path="docs/architecture.md",
        content="The service uses PostgreSQL.",
        allow_llm=True,
    )
    extractor = KnowledgeExtractor(provider)

    without_llm = extractor.extract(artifacts=[artifact])
    assert without_llm == []
    assert provider.calls == 0

    with_llm = extractor.extract(artifacts=[artifact], use_llm=True)
    assert len(with_llm) == 1
    assert provider.calls == 1
    assert with_llm[0].memory.origin == MemoryOrigin.LLM
    assert with_llm[0].evidence.file_path == "docs/architecture.md"


def test_output_order_and_ids_are_deterministic():
    artifact = SourceArtifact(
        kind=EvidenceKind.CONFIGURATION,
        file_path="config/app.env",
        content="CACHE=redis\nDATABASE=postgres\n",
    )
    extractor = KnowledgeExtractor()
    now = datetime(2026, 1, 1, tzinfo=UTC)

    first = extractor.extract(artifacts=[artifact], now=now)
    second = extractor.extract(artifacts=[artifact], now=now)

    assert first == second
    assert [item.memory.id for item in first] == sorted(item.memory.id for item in first)


def test_rejects_naive_time_and_invalid_provider_output():
    with pytest.raises(ValueError, match="timezone-aware"):
        KnowledgeExtractor().extract(
            artifacts=[],
            now=datetime(2026, 1, 1),
        )

    with pytest.raises(ValueError):
        FactDraft.model_validate(
            {
                "type": "NOT_A_MEMORY_TYPE",
                "content": "bad",
            }
        )


def test_rejects_absolute_or_traversing_evidence_paths():
    with pytest.raises(ValueError):
        SourceArtifact(
            kind=EvidenceKind.CODE,
            file_path="../outside.py",
            content="class Example: pass",
        )

    with pytest.raises(ValueError):
        SourceArtifact(
            kind=EvidenceKind.CODE,
            file_path="C:/outside.py",
            content="class Example: pass",
        )
