import pytest
from pydantic import ValidationError

from projectmind.memory.constitution import ProjectConstitution


def test_create_project_constitution():
    constitution = ProjectConstitution(
        goal="Maintain persistent, evidence-backed project knowledge.",
        requirements=[
            "Persistent project memory",
            "Evidence tracking",
            "Stale detection",
            "Contradiction detection",
        ],
        architecture=[
            "Python",
            "Pydantic",
            "SQLite",
        ],
        constraints=[
            "Avoid complex graph databases in Milestone 1",
            "Preserve historical information",
        ],
        decisions=[
            "Use SQLite as the initial memory store",
            "Use lifecycle states instead of deleting outdated facts",
        ],
        non_goals=[
            "Full autonomous knowledge graph",
            "Advanced semantic search in Milestone 1",
        ],
    )

    assert constitution.goal == (
        "Maintain persistent, evidence-backed project knowledge."
    )

    assert len(constitution.requirements) == 4
    assert len(constitution.architecture) == 3
    assert len(constitution.constraints) == 2
    assert len(constitution.decisions) == 2
    assert len(constitution.non_goals) == 2


def test_constitution_sections_default_to_empty_lists():
    constitution = ProjectConstitution(
        goal="Maintain project knowledge."
    )

    assert constitution.requirements == []
    assert constitution.architecture == []
    assert constitution.constraints == []
    assert constitution.decisions == []
    assert constitution.non_goals == []


def test_empty_goal_is_rejected():
    with pytest.raises(ValidationError):
        ProjectConstitution(goal="")


def test_constitution_rejects_unexpected_fields():
    with pytest.raises(ValidationError):
        ProjectConstitution(
            goal="Maintain project knowledge.",
            unexpected_field="invalid",
        )
