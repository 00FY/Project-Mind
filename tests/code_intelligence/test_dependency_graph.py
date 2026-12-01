
"""Tests for the dependency graph."""

import pytest
from projectmind.code_intelligence.dependency_graph import DependencyGraph
from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityType,
    RelationshipType,
)


def make_entity(entity_id: str, name: str) -> CodeEntity:
    return CodeEntity(
        entity_id=entity_id,
        type=EntityType.FILE,
        name=name,
        file=f"{name}.py",
        line_start=1,
        line_end=10,
    )


def make_relationship(
    source: str,
    target: str,
    relationship_type: RelationshipType,
) -> CodeRelationship:
    return CodeRelationship(
        source_entity_id=source,
        target_entity_id=target,
        relationship_type=relationship_type,
    )


@pytest.fixture
def entities() -> list[CodeEntity]:
    return [
        make_entity("a", "alpha"),
        make_entity("b", "beta"),
        make_entity("c", "gamma"),
        make_entity("d", "delta"),
    ]


def test_get_dependencies_returns_outgoing_entities(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
        make_relationship("a", "c", RelationshipType.IMPORTS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_dependencies("a")

    assert {entity.entity_id for entity in result} == {"b", "c"}


def test_get_dependents_returns_incoming_entities(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "c", RelationshipType.IMPORTS),
        make_relationship("b", "c", RelationshipType.INHERITS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_dependents("c")

    assert {entity.entity_id for entity in result} == {"a", "b"}


def test_relationship_type_filter(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "c", RelationshipType.IMPORTS),
        make_relationship("b", "c", RelationshipType.INHERITS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_dependents(
        "c",
        relationship_types={RelationshipType.IMPORTS},
    )

    assert [entity.entity_id for entity in result] == ["a"]


def test_transitive_dependents_include_indirect_entities(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
        make_relationship("b", "c", RelationshipType.IMPORTS),
        make_relationship("d", "c", RelationshipType.IMPORTS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_transitive_dependents("c")

    assert {entity.entity_id for entity in result} == {"a", "b", "d"}


def test_transitive_dependents_handle_cycles(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
        make_relationship("b", "c", RelationshipType.IMPORTS),
        make_relationship("c", "a", RelationshipType.IMPORTS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_transitive_dependents("a")
    result_ids = [entity.entity_id for entity in result]

    assert set(result_ids) == {"b", "c"}
    assert len(result_ids) == len(set(result_ids))
    assert "a" not in result_ids


def test_get_relationships_preserves_direction_and_type(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
        make_relationship("c", "a", RelationshipType.INHERITS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_relationships("a")

    assert {
        (
            relationship.source_entity_id,
            relationship.target_entity_id,
            relationship.relationship_type,
        )
        for relationship in result
    } == {
        ("a", "b", RelationshipType.IMPORTS),
        ("c", "a", RelationshipType.INHERITS),
    }


def test_multiple_relationship_types_between_same_entities(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
        make_relationship("a", "b", RelationshipType.CONTAINS),
    ]
    graph = DependencyGraph(entities, relationships)

    result = graph.get_relationships("a")

    assert len(result) == 2
    assert {
        relationship.relationship_type for relationship in result
    } == {
        RelationshipType.IMPORTS,
        RelationshipType.CONTAINS,
    }


def test_graph_does_not_modify_original_inputs(
    entities: list[CodeEntity],
) -> None:
    relationships = [
        make_relationship("a", "b", RelationshipType.IMPORTS),
    ]
    graph = DependencyGraph(entities, relationships)

    returned_entity = graph.get_dependencies("a")[0]
    returned_entity.name = "changed"

    returned_relationship = graph.get_relationships("a")[0]
    returned_relationship.source_entity_id = "changed"

    assert entities[1].name == "beta"
    assert relationships[0].source_entity_id == "a"


def test_unknown_entity_raises_key_error(
    entities: list[CodeEntity],
) -> None:
    graph = DependencyGraph(entities, [])

    with pytest.raises(KeyError, match="Unknown entity ID"):
        graph.get_dependents("missing")
