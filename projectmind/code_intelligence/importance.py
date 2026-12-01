
"""Graph-based importance scoring for code entities."""

import networkx as nx

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityImportance,
    RelationshipType,
)


class ImportanceScorer:
    """Calculate code entity importance using weighted PageRank."""

    RELATIONSHIP_WEIGHTS = {
        RelationshipType.IMPORTS: 3.0,
        RelationshipType.INHERITS: 3.0,
        RelationshipType.CALLS: 2.0,
    }

    def calculate(
        self,
        entities: list[CodeEntity],
        relationships: list[CodeRelationship],
    ) -> list[EntityImportance]:
        """Calculate normalized importance scores for all entities."""
        graph = nx.DiGraph()
        entity_ids = {entity.entity_id for entity in entities}

        graph.add_nodes_from(entity_ids)

        for relationship in relationships:
            weight = self.RELATIONSHIP_WEIGHTS.get(
                relationship.relationship_type
            )

            if weight is None:
                continue

            if (
                relationship.source_entity_id not in entity_ids
                or relationship.target_entity_id not in entity_ids
            ):
                continue

            if graph.has_edge(
                relationship.source_entity_id,
                relationship.target_entity_id,
            ):
                graph[relationship.source_entity_id][
                    relationship.target_entity_id
                ]["weight"] += weight
            else:
                graph.add_edge(
                    relationship.source_entity_id,
                    relationship.target_entity_id,
                    weight=weight,
                )

        scores = nx.pagerank(graph, weight="weight")

        results = []

        for entity in entities:
            results.append(
                EntityImportance(
                    entity_id=entity.entity_id,
                    score=scores[entity.entity_id],
                    incoming_relationships=graph.in_degree(
                        entity.entity_id
                    ),
                    outgoing_relationships=graph.out_degree(
                        entity.entity_id
                    ),
                )
            )

        return sorted(
            results,
            key=lambda item: (-item.score, item.entity_id),
        )
