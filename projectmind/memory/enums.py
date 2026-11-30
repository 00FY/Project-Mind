from enum import StrEnum


class MemoryType(StrEnum):
    """
    Defines the type/category of project knowledge stored in memory.
    """

    FACT = "FACT"
    ARCHITECTURE = "ARCHITECTURE"
    DECISION = "DECISION"
    RATIONALE = "RATIONALE"
    REQUIREMENT = "REQUIREMENT"
    CONSTRAINT = "CONSTRAINT"
    ISSUE = "ISSUE"
    RELATIONSHIP = "RELATIONSHIP"
    HISTORY = "HISTORY"
    GOAL = "GOAL"
    NON_GOAL = "NON_GOAL"


class MemoryStatus(StrEnum):
    """
    Defines the current lifecycle state of a memory.
    """

    ACTIVE = "ACTIVE"
    HISTORICAL = "HISTORICAL"
    STALE = "STALE"
    CONTRADICTED = "CONTRADICTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class MemoryOrigin(StrEnum):
    """
    Defines how a memory was produced.
    """

    DETERMINISTIC = "DETERMINISTIC"
    LLM = "LLM"
    USER = "USER"
