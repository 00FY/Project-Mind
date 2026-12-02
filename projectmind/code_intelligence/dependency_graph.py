
"""Read-only dependency graph for ProjectMind code intelligence."""

from collections import deque
from collections.abc import Iterable, Sequence
from typing import Protocol

import networkx as nx

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    RelationshipType,
)


class DependencyGraphInterface(Protocol):
    def find_entities(self, file: str, symbol_name: str) -> list[CodeEntity]: ...

    def get_transitive_dependents(
        self,
        entity_id: str,
        relationship_types: Iterable[RelationshipType] | None = None,
    ) -> list[CodeEntity]: ...


class DependencyGraph:
    """Query code dependencies without modifying indexed entities or edges."""

    def __init__(
        self,
        entities: Sequence[CodeEntity],
        relationships: Sequence[CodeRelationship],
    ) -> None:
        self._entities = {
            entity.entity_id: entity.model_copy(deep=True)
            for entity in entities
        }
        self._relationships = [
            relationship.model_copy(deep=True)
            for relationship in relationships
        ]

        self._graph = nx.MultiDiGraph()
        self._graph.add_nodes_from(self._entities)

        for relationship in self._relationships:
            if relationship.source_entity_id not in self._entities:
                raise ValueError(
                    f"Unknown source entity: "
                    f"{relationship.source_entity_id}"
                )

            if relationship.target_entity_id not in self._entities:
                raise ValueError(
                    f"Unknown target entity: "
                    f"{relationship.target_entity_id}"
                )

            self._graph.add_edge(
                relationship.source_entity_id,
                relationship.target_entity_id,
                key=len(self._graph.edges),
                relationship_type=relationship.relationship_type,
            )

    @staticmethod
    def _normalize_types(
        relationship_types: Iterable[RelationshipType] | None,
    ) -> set[RelationshipType] | None:
        if relationship_types is None:
            return None
        return set(relationship_types)

    def _validate_entity(self, entity_id: str) -> None:
        if entity_id not in self._entities:
            raise KeyError(f"Unknown entity ID: {entity_id}")

    def _sort_key(self, entity_id: str) -> tuple[str, str, str, str]:
        entity = self._entities[entity_id]
        return (
            entity.file,
            entity.type.value,
            entity.name,
            entity.entity_id,
        )

    def _matching_relationships(
        self,
        entity_id: str,
        relationship_types: set[RelationshipType] | None,
    ) -> list[CodeRelationship]:
        self._validate_entity(entity_id)

        matches = [
            relationship
            for relationship in self._relationships
            if (
                relationship.source_entity_id == entity_id
                or relationship.target_entity_id == entity_id
            )
            and (
                relationship_types is None
                or relationship.relationship_type in relationship_types
            )
        ]

        return sorted(
            matches,
            key=lambda relationship: (
                relationship.source_entity_id,
                relationship.target_entity_id,
                relationship.relationship_type.value,
            ),
        )

    def get_dependencies(
        self,
        entity_id: str,
        relationship_types: Iterable[RelationshipType] | None = None,
    ) -> list[CodeEntity]:
        """Return entities directly depended on by this entity."""
        self._validate_entity(entity_id)
        allowed_types = self._normalize_types(relationship_types)

        dependency_ids = {
            target
            for _, target, edge_data in self._graph.out_edges(
                entity_id,
                data=True,
            )
            if (
                allowed_types is None
                or edge_data["relationship_type"] in allowed_types
            )
        }

        return [
            self._entities[dependency_id].model_copy(deep=True)
            for dependency_id in sorted(
                dependency_ids,
                key=self._sort_key,
            )
        ]

    def get_dependents(
        self,
        entity_id: str,
        relationship_types: Iterable[RelationshipType] | None = None,
    ) -> list[CodeEntity]:
        """Return entities that directly depend on this entity."""
        self._validate_entity(entity_id)
        allowed_types = self._normalize_types(relationship_types)

        dependent_ids = {
            source
            for source, _, edge_data in self._graph.in_edges(
                entity_id,
                data=True,
            )
            if (
                allowed_types is None
                or edge_data["relationship_type"] in allowed_types
            )
        }

        return [
            self._entities[dependent_id].model_copy(deep=True)
            for dependent_id in sorted(
                dependent_ids,
                key=self._sort_key,
            )
        ]

    def get_transitive_dependents(
        self,
        entity_id: str,
        relationship_types: Iterable[RelationshipType] | None = None,
    ) -> list[CodeEntity]:
        """Return all direct and indirect dependents, without cycles."""
        self._validate_entity(entity_id)
        allowed_types = self._normalize_types(relationship_types)

        visited = {entity_id}
        queue = deque([entity_id])
        result_ids: set[str] = set()

        while queue:
            current_id = queue.popleft()

            incoming_edges = self._graph.in_edges(
                current_id,
                data=True,
            )

            next_ids = {
                source
                for source, _, edge_data in incoming_edges
                if (
                    allowed_types is None
                    or edge_data["relationship_type"] in allowed_types
                )
            }

            for dependent_id in sorted(next_ids, key=self._sort_key):
                if dependent_id in visited:
                    continue

                visited.add(dependent_id)
                result_ids.add(dependent_id)
                queue.append(dependent_id)

        return [
            self._entities[dependent_id].model_copy(deep=True)
            for dependent_id in sorted(
                result_ids,
                key=self._sort_key,
            )
        ]

    def get_relationships(
        self,
        entity_id: str,
        relationship_types: Iterable[RelationshipType] | None = None,
    ) -> list[CodeRelationship]:
        """Return direct incoming and outgoing relationships."""
        allowed_types = self._normalize_types(relationship_types)

        return [
            relationship.model_copy(deep=True)
            for relationship in self._matching_relationships(
                entity_id,
                allowed_types,
            )
        ]

    def find_entities(self, file: str, symbol_name: str) -> list[CodeEntity]:
        """Find entities matching a symbol in a specific file."""
        short_name = symbol_name.rsplit(".", 1)[-1]

        matches = [
            entity
            for entity in self._entities.values()
            if entity.file == file
            and entity.name in {symbol_name, short_name}
        ]

        return [
            self._entities[entity.entity_id].model_copy(deep=True)
            for entity in sorted(matches, key=lambda item: item.entity_id)
        ]
