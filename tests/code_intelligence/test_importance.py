"""Tests for code entity importance scoring."""

import pytest
from projectmind.code_intelligence.importance import ImportanceScorer
from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityType,
    RelationshipType,
)


def make_entity(entity_id: str) -> CodeEntity:
    return CodeEntity(
        entity_id=entity_id,
        type=EntityType.MODULE,
        name=entity_id,
        qualified_name=entity_id,
        body_hash="test-hash",
        file=f"{entity_id}.py",
        line_start=1,
        line_end=10,
    )


def make_relationship(
    source: str,
    target: str,
    relationship_type: RelationshipType = RelationshipType.IMPORTS,
) -> CodeRelationship:
    return CodeRelationship(
        source_entity_id=source,
        target_entity_id=target,
        relationship_type=relationship_type,
    )


def test_returns_score_for_every_entity():
    entities = [make_entity("A"), make_entity("B"), make_entity("C")]

    results = ImportanceScorer().calculate(entities, [])

    assert len(results) == 3
    assert {result.entity_id for result in results} == {"A", "B", "C"}


def test_scores_are_normalized():
    entities = [make_entity("A"), make_entity("B")]
    relationships = [make_relationship("A", "B")]

    results = ImportanceScorer().calculate(entities, relationships)

    assert all(0.0 <= result.score <= 1.0 for result in results)
    assert sum(result.score for result in results) == pytest.approx(1.0)


def test_more_incoming_dependencies_increase_importance():
    entities = [
        make_entity("A"),
        make_entity("B"),
        make_entity("C"),
        make_entity("D"),
    ]
    relationships = [
        make_relationship("A", "C"),
        make_relationship("B", "C"),
        make_relationship("D", "C"),
    ]

    results = ImportanceScorer().calculate(entities, relationships)
    scores = {result.entity_id: result.score for result in results}

    assert scores["C"] > scores["A"]
    assert scores["C"] > scores["B"]
    assert scores["C"] > scores["D"]


def test_contains_relationships_are_ignored():
    entities = [make_entity("A"), make_entity("B")]

    results = ImportanceScorer().calculate(
        entities,
        [make_relationship("A", "B", RelationshipType.CONTAINS)],
    )

    assert all(result.incoming_relationships == 0 for result in results)
    assert all(result.outgoing_relationships == 0 for result in results)


def test_isolated_entities_receive_scores():
    entities = [make_entity("A"), make_entity("B")]

    results = ImportanceScorer().calculate(entities, [])

    assert all(result.score > 0 for result in results)


def test_results_are_sorted_by_descending_importance():
    entities = [make_entity("A"), make_entity("B"), make_entity("C")]
    relationships = [
        make_relationship("A", "C"),
        make_relationship("B", "C"),
    ]

    results = ImportanceScorer().calculate(entities, relationships)
    scores = [result.score for result in results]

    assert scores == sorted(scores, reverse=True)
