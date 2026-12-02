"""Tests for the dependency graph."""

from projectmind.code_intelligence.dependency_graph import DependencyGraph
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


def test_get_dependencies_returns_outgoing_entities():
    entities = [make_entity("A"), make_entity("B")]
    graph = DependencyGraph(entities, [make_relationship("A", "B")])

    assert [e.entity_id for e in graph.get_dependencies("A")] == ["B"]


def test_get_dependents_returns_incoming_entities():
    entities = [make_entity("A"), make_entity("B")]
    graph = DependencyGraph(entities, [make_relationship("A", "B")])

    assert [e.entity_id for e in graph.get_dependents("B")] == ["A"]


def test_relationship_type_filter():
    entities = [make_entity("A"), make_entity("B"), make_entity("C")]
    relationships = [
        make_relationship("A", "B", RelationshipType.IMPORTS),
        make_relationship("A", "C", RelationshipType.INHERITS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_dependencies("A", [RelationshipType.INHERITS])

    assert [e.entity_id for e in result] == ["C"]


def test_transitive_dependents_include_indirect_entities():
    entities = [make_entity(x) for x in ["A", "B", "C"]]
    relationships = [
        make_relationship("A", "B"),
        make_relationship("B", "C"),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_transitive_dependents("C")

    assert {e.entity_id for e in result} == {"A", "B"}


def test_transitive_dependents_handle_cycles():
    entities = [make_entity(x) for x in ["A", "B", "C"]]
    relationships = [
        make_relationship("A", "B"),
        make_relationship("B", "C"),
        make_relationship("C", "A"),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_transitive_dependents("A")

    assert {e.entity_id for e in result} == {"B", "C"}


def test_get_relationships_preserves_direction_and_type():
    entities = [make_entity("A"), make_entity("B")]
    relationship = make_relationship("A", "B", RelationshipType.INHERITS)
    graph = DependencyGraph(entities, [relationship])

    result = graph.get_relationships("A")

    assert len(result) == 1
    assert result[0].source_entity_id == "A"
    assert result[0].target_entity_id == "B"
    assert result[0].relationship_type == RelationshipType.INHERITS


def test_multiple_relationship_types_between_same_entities():
    entities = [make_entity("A"), make_entity("B")]
    relationships = [
        make_relationship("A", "B", RelationshipType.IMPORTS),
        make_relationship("A", "B", RelationshipType.INHERITS),
    ]
    graph = DependencyGraph(entities, relationships)

    assert len(graph.get_relationships("A")) == 2


def test_graph_does_not_modify_original_inputs():
    entities = [make_entity("A"), make_entity("B")]
    relationships = [make_relationship("A", "B")]

    original_entities = [entity.model_copy(deep=True) for entity in entities]
    original_relationships = [relationship.model_copy(deep=True) for relationship in relationships]

    DependencyGraph(entities, relationships)

    assert entities == original_entities
    assert relationships == original_relationships


def test_unknown_entity_raises_key_error():
    import pytest

    graph = DependencyGraph([make_entity("A")], [])

    with pytest.raises(KeyError):
        graph.get_dependencies("UNKNOWN")
