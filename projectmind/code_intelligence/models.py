"""Data models for ProjectMind code intelligence."""

from enum import StrEnum

from pydantic import BaseModel, Field


class EntityType(StrEnum):
    """Types of code entities recognized by ProjectMind."""

    FILE = "file"
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    IMPORT = "import"


class CodeEntity(BaseModel):
    """
    A structured representation of an entity found in the codebase.

    Paths are stored relative to the repository root.
    """

    entity_id: str = Field(min_length=1)
    type: EntityType
    name: str = Field(min_length=1)
    qualified_name: str = Field(min_length=1)
    body_hash: str = Field(min_length=1)
    file: str = Field(min_length=1)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    language: str = Field(default="python", min_length=1)


class ScannedFile(BaseModel):
    """A source file discovered by the repository scanner."""

    path: str = Field(min_length=1)
    language: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)


class RelationshipType(StrEnum):
    """Types of relationships between code entities."""

    IMPORTS = "imports"
    CONTAINS = "contains"
    INHERITS = "inherits"
    CALLS = "calls"


class CodeRelationship(BaseModel):
    """A relationship between two code entities."""

    source_entity_id: str = Field(min_length=1)
    target_entity_id: str = Field(min_length=1)
    relationship_type: RelationshipType


class EntityImportance(BaseModel):
    """Importance score assigned to a code entity."""

    entity_id: str = Field(min_length=1)
    score: float = Field(ge=0.0, le=1.0)
    incoming_relationships: int = Field(ge=0)
    outgoing_relationships: int = Field(ge=0)


class EntityChangeType(StrEnum):
    """Types of changes detected between entity indexes."""

    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"


class EntityChange(BaseModel):
    """Represents a change detected in a code entity."""

    entity_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    qualified_name: str = Field(min_length=1)
    file: str = Field(min_length=1)
    entity_type: EntityType
    change_type: EntityChangeType
    previous_body_hash: str | None = None
    current_body_hash: str | None = None


class CodeEvidence(BaseModel):
    """A verifiable reference to a piece of source code."""

    evidence_id: str = Field(min_length=1)
    entity_id: str = Field(min_length=1)
    file: str = Field(min_length=1)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    snippet: str
    body_hash: str = Field(min_length=1)
    language: str = Field(default="python", min_length=1)


class ImpactType(StrEnum):
    """Direct or indirect impact classification."""

    DIRECT = "direct"
    INDIRECT = "indirect"


class ImpactSeverity(StrEnum):
    """Severity assigned to an impacted code entity."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EntityImpact(BaseModel):
    """Represents the impact of a code change on another entity."""

    changed_entity_id: str = Field(min_length=1)
    impacted_entity_id: str = Field(min_length=1)
    impact_type: ImpactType
    severity: ImpactSeverity
    importance_score: float = Field(ge=0.0, le=1.0)
    relationship_types: list[RelationshipType] = Field(default_factory=list)
