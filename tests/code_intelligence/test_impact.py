from projectmind.code_intelligence.impact import ImpactAnalyzer
from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityChange,
    EntityChangeType,
    EntityImportance,
    EntityType,
    ImpactSeverity,
    ImpactType,
    RelationshipType,
)


def make_entity(entity_id):
    return CodeEntity(
        entity_id=entity_id,
        type=EntityType.FUNCTION,
        name=entity_id,
        qualified_name=entity_id,
        body_hash="hash",
        file=f"{entity_id}.py",
        line_start=1,
        line_end=5,
    )


def make_change(entity_id):
    return EntityChange(
        entity_id=entity_id,
        name=entity_id,
        qualified_name=entity_id,
        file=f"{entity_id}.py",
        entity_type=EntityType.FUNCTION,
        change_type=EntityChangeType.MODIFIED,
        previous_body_hash="old",
        current_body_hash="new",
    )


def make_import(source, target):
    return CodeRelationship(
        source_entity_id=source,
        target_entity_id=target,
        relationship_type=RelationshipType.CALLS,
    )


def test_detects_direct_and_indirect_impact():
    entities = [make_entity(x) for x in ["A", "B", "C"]]
    relationships = [
        make_import("A", "B"),
        make_import("B", "C"),
    ]

    importance = [
        EntityImportance(
            entity_id=x,
            score=score,
            incoming_relationships=1,
            outgoing_relationships=1,
        )
        for x, score in [("A", 0.9), ("B", 0.8), ("C", 0.7)]
    ]

    impacts = ImpactAnalyzer().analyze(
        [make_change("C")],
        entities,
        relationships,
        importance,
    )

    assert len(impacts) == 2

    direct = next(item for item in impacts if item.impacted_entity_id == "B")

    indirect = next(item for item in impacts if item.impacted_entity_id == "A")

    assert direct.impact_type == ImpactType.DIRECT
    assert indirect.impact_type == ImpactType.INDIRECT


def test_deleted_entity_is_not_analyzed_as_source():
    impacts = ImpactAnalyzer().analyze(
        [
            EntityChange(
                entity_id="A",
                name="A",
                qualified_name="A",
                file="A.py",
                entity_type=EntityType.FUNCTION,
                change_type=EntityChangeType.DELETED,
                previous_body_hash="old",
            )
        ],
        [make_entity("A"), make_entity("B")],
        [make_import("B", "A")],
        [],
    )

    assert impacts == []


def test_direct_impact_has_correct_severity():
    entities = [make_entity("A"), make_entity("B")]

    importance = [
        EntityImportance(
            entity_id="A",
            score=0.9,
            incoming_relationships=1,
            outgoing_relationships=1,
        )
    ]

    impacts = ImpactAnalyzer().analyze(
        [make_change("B")],
        entities,
        [make_import("A", "B")],
        importance,
    )

    assert impacts[0].severity == ImpactSeverity.HIGH


def test_missing_importance_defaults_to_zero():
    entities = [make_entity("A"), make_entity("B")]

    impacts = ImpactAnalyzer().analyze(
        [make_change("B")],
        entities,
        [make_import("A", "B")],
        [],
    )

    assert impacts[0].importance_score == 0.0
    assert impacts[0].severity == ImpactSeverity.LOW


def test_max_hops_one_returns_only_direct_impact():
    entities = [make_entity(x) for x in ["A", "B", "C"]]
    relationships = [
        make_import("A", "B"),
        make_import("B", "C"),
    ]

    impacts = ImpactAnalyzer().analyze(
        [make_change("C")],
        entities,
        relationships,
        [],
        max_hops=1,
    )

    assert len(impacts) == 1
    assert impacts[0].impacted_entity_id == "B"
