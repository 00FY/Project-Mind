
"""Change-impact analysis for ProjectMind code intelligence."""

from collections import defaultdict, deque
from collections.abc import Sequence

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityChange,
    EntityChangeType,
    EntityImportance,
    EntityImpact,
    ImpactSeverity,
    ImpactType,
)


class ImpactAnalyzer:
    """Identify entities affected by changes in the codebase."""

    def analyze(
        self,
        changes: Sequence[EntityChange],
        entities: Sequence[CodeEntity],
        relationships: Sequence[CodeRelationship],
        importance_scores: Sequence[EntityImportance],
        max_hops: int | None = None,
    ) -> list[EntityImpact]:
        """
        Find direct and indirect dependents of changed entities.

        Graph direction:
            A -> B means A depends on B.

        Therefore, when B changes, A is impacted.

        max_hops:
            None: no distance limit.
            1: direct dependents only.
            2: direct and second-level dependents.
            3: direct and dependents up to three levels, etc.

        Deleted entities are skipped because the current graph does
        not contain their previous dependency relationships.
        """
        if max_hops is not None:
            if isinstance(max_hops, bool) or not isinstance(max_hops, int):
                raise ValueError("max_hops must be a positive integer or None.")
            if max_hops < 1:
                raise ValueError("max_hops must be a positive integer or None.")

        entity_ids = {entity.entity_id for entity in entities}

        importance_map = {
            item.entity_id: item.score
            for item in importance_scores
        }

        # Reverse adjacency: changed dependency -> its dependents.
        dependents = defaultdict(list)

        for relationship in relationships:
            source = relationship.source_entity_id
            target = relationship.target_entity_id

            if source not in entity_ids or target not in entity_ids:
                continue

            dependents[target].append(
                (source, relationship.relationship_type)
            )

        for target in dependents:
            dependents[target].sort(
                key=lambda item: (item[0], item[1].value)
            )

        impacts = {}

        for change in changes:
            if change.change_type == EntityChangeType.DELETED:
                continue

            changed_id = change.entity_id

            if changed_id not in entity_ids:
                continue

            # Track shortest distance and relationship types on
            # shortest paths from the changed entity to each dependent.
            distances = {changed_id: 0}
            path_types = {changed_id: set()}

            queue = deque([changed_id])

            while queue:
                current_id = queue.popleft()
                current_distance = distances[current_id]

                if (
                    max_hops is not None
                    and current_distance >= max_hops
                ):
                    continue

                for dependent_id, relationship_type in dependents[current_id]:
                    if dependent_id == changed_id:
                        continue

                    new_distance = current_distance + 1
                    new_types = (
                        path_types[current_id] | {relationship_type}
                    )

                    if dependent_id not in distances:
                        distances[dependent_id] = new_distance
                        path_types[dependent_id] = new_types
                        queue.append(dependent_id)

                    elif distances[dependent_id] == new_distance:
                        combined = (
                            path_types[dependent_id] | new_types
                        )

                        if combined != path_types[dependent_id]:
                            path_types[dependent_id] = combined
                            queue.append(dependent_id)

            for impacted_id, distance in distances.items():
                if impacted_id == changed_id:
                    continue

                impact_type = (
                    ImpactType.DIRECT
                    if distance == 1
                    else ImpactType.INDIRECT
                )

                score = importance_map.get(impacted_id, 0.0)

                severity = self._severity(score, impact_type)

                candidate = EntityImpact(
                    changed_entity_id=changed_id,
                    impacted_entity_id=impacted_id,
                    impact_type=impact_type,
                    severity=severity,
                    importance_score=score,
                    relationship_types=sorted(
                        path_types[impacted_id],
                        key=lambda item: item.value,
                    ),
                )

                key = (changed_id, impacted_id)
                existing = impacts.get(key)

                # Direct impact takes precedence if multiple routes exist.
                if (
                    existing is None
                    or (
                        existing.impact_type == ImpactType.INDIRECT
                        and impact_type == ImpactType.DIRECT
                    )
                ):
                    impacts[key] = candidate

        return sorted(
            impacts.values(),
            key=lambda item: (
                item.changed_entity_id,
                item.impact_type.value,
                -item.importance_score,
                item.impacted_entity_id,
            ),
        )

    @staticmethod
    def _severity(
        importance_score: float,
        impact_type: ImpactType,
    ) -> ImpactSeverity:
        """Classify severity using entity importance and graph distance."""

        if impact_type == ImpactType.DIRECT and importance_score >= 0.8:
            return ImpactSeverity.HIGH

        if importance_score >= 0.5:
            return ImpactSeverity.MEDIUM

        return ImpactSeverity.LOW
