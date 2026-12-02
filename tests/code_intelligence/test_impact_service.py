"""Tests for change-impact analysis through CodeIntelligenceService."""

from pathlib import Path

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityChange,
    EntityChangeType,
    EntityImpact,
    EntityType,
    ImpactType,
    RelationshipType,
)
from projectmind.code_intelligence.service import CodeIntelligenceService


def create_entity(entity_id: str, name: str) -> CodeEntity:
    """Create a test code entity."""
    return CodeEntity(
        entity_id=entity_id,
        type=EntityType.FUNCTION,
        name=name,
        qualified_name=name,
        body_hash=f"hash_{entity_id}",
        file=f"{name}.py",
        line_start=1,
        line_end=5,
        language="python",
    )


def create_service(tmp_path: Path) -> CodeIntelligenceService:
    """Create a service with a three-entity dependency chain."""
    service = CodeIntelligenceService(tmp_path)

    entity_a = create_entity("A", "function_a")
    entity_b = create_entity("B", "function_b")
    entity_c = create_entity("C", "function_c")

    service._entities = [entity_a, entity_b, entity_c]

    # A depends on B, and B depends on C.
    service.indexer.relationships = [
        CodeRelationship(
            source_entity_id="A",
            target_entity_id="B",
            relationship_type=RelationshipType.CALLS,
        ),
        CodeRelationship(
            source_entity_id="B",
            target_entity_id="C",
            relationship_type=RelationshipType.CALLS,
        ),
    ]

    service._entity_changes = [
        EntityChange(
            entity_id="C",
            name="function_c",
            qualified_name="function_c",
            file="function_c.py",
            entity_type=EntityType.FUNCTION,
            change_type=EntityChangeType.MODIFIED,
            previous_body_hash="old_hash",
            current_body_hash="new_hash",
        )
    ]

    return service


def test_returns_empty_list_when_no_entity_changes(
    tmp_path: Path,
) -> None:
    service = CodeIntelligenceService(tmp_path)

    assert service.get_change_impacts() == []


def test_returns_direct_and_indirect_impacts(
    tmp_path: Path,
) -> None:
    service = create_service(tmp_path)

    impacts = service.get_change_impacts()

    impacts_by_id = {impact.impacted_entity_id: impact for impact in impacts}

    assert set(impacts_by_id) == {"A", "B"}

    assert impacts_by_id["B"].impact_type == ImpactType.DIRECT
    assert impacts_by_id["A"].impact_type == ImpactType.INDIRECT


def test_respects_max_hops_one(
    tmp_path: Path,
) -> None:
    service = create_service(tmp_path)

    impacts = service.get_change_impacts(max_hops=1)

    assert len(impacts) == 1
    assert impacts[0].impacted_entity_id == "B"
    assert impacts[0].impact_type == ImpactType.DIRECT


def test_returns_valid_entity_impact_objects(
    tmp_path: Path,
) -> None:
    service = create_service(tmp_path)

    impacts = service.get_change_impacts()

    assert impacts
    assert all(isinstance(item, EntityImpact) for item in impacts)

    for impact in impacts:
        assert impact.changed_entity_id == "C"
        assert 0.0 <= impact.importance_score <= 1.0
        assert impact.severity is not None
        assert impact.relationship_types
