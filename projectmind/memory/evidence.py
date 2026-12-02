from datetime import datetime
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from projectmind.memory.evidence_hash import parse_hash


class EvidenceKind(StrEnum):
    """
    Identifies the type of project artifact that provides evidence
    for a memory.
    """

    CODE = "CODE"
    DOCUMENT = "DOCUMENT"
    COMMIT = "COMMIT"
    TEST = "TEST"
    CONFIGURATION = "CONFIGURATION"


class EvidenceStatus(StrEnum):
    """
    Verification state of an evidence record.

    UNVERIFIED:
        Evidence has not yet been checked.

    VALID:
        Evidence still matches its referenced source.

    CHANGED:
        The source exists but its content has changed.

    BROKEN:
        The referenced source or evidence location no longer exists.
    """

    UNVERIFIED = "UNVERIFIED"
    VALID = "VALID"
    CHANGED = "CHANGED"
    BROKEN = "BROKEN"


class Evidence(BaseModel):
    """
    Represents a traceable source of evidence supporting a project
    memory.

    An Evidence record identifies where project knowledge came from
    and stores verification information about that source.
    """

    # ============================================================
    # PYDANTIC CONFIGURATION
    # ============================================================

    model_config = ConfigDict(
        validate_assignment=True,
        extra="forbid",
    )

    # ============================================================
    # IDENTITY
    # ============================================================

    id: str = Field(
        min_length=1,
        description="Unique identifier for the evidence record.",
    )

    # ============================================================
    # EVIDENCE TYPE
    # ============================================================

    kind: EvidenceKind

    # ============================================================
    # SOURCE FILE
    # ============================================================

    file_path: str | None = Field(
        default=None,
        min_length=1,
        description="Repository-relative path of the evidence source.",
    )

    # ============================================================
    # CODE SYMBOL
    # ============================================================

    symbol: str | None = Field(
        default=None,
        min_length=1,
        description="Optional class, function, or code symbol.",
    )

    # ============================================================
    # GIT VERSION
    # ============================================================

    commit: str | None = Field(
        default=None,
        min_length=1,
        description="Git commit associated with the evidence.",
    )

    # ============================================================
    # SOURCE LOCATION
    # ============================================================

    line_start: int | None = Field(
        default=None,
        ge=1,
        description="Starting line number of the evidence.",
    )

    line_end: int | None = Field(
        default=None,
        ge=1,
        description="Ending line number of the evidence.",
    )

    # ============================================================
    # DESCRIPTION
    # ============================================================

    description: str = Field(
        min_length=1,
        description="Explanation of why this evidence supports the memory.",
    )

    # ============================================================
    # VERIFICATION STATE
    # ============================================================

    status: EvidenceStatus = Field(
        default=EvidenceStatus.UNVERIFIED,
        description="Current verification state of the evidence.",
    )

    # ============================================================
    # CONTENT FINGERPRINT
    # ============================================================

    content_hash: str | None = Field(
        default=None,
        description=("Fingerprint of the referenced file or symbol content."),
    )

    # ============================================================
    # CLAIM VERIFICATION
    # ============================================================

    claim_pattern: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description=(
            "Plain-text claim expected to appear in the referenced code. "
            "Checked using case-insensitive substring matching."
        ),
    )

    # ============================================================
    # LAST VERIFICATION TIME
    # ============================================================

    last_checked_at: datetime | None = Field(
        default=None,
        description=("Timezone-aware timestamp of the most recent evidence check."),
    )

    # ============================================================
    # VALIDATORS
    # ============================================================

    @field_validator("content_hash")
    @classmethod
    def validate_content_hash(
        cls,
        value: str | None,
    ) -> str | None:
        """
        Validate the content hash using the centralized parser
        from evidence_hash.py.
        """

        if value is None:
            return None

        parse_hash(value)
        return value

    @field_validator("last_checked_at")
    @classmethod
    def validate_last_checked_at(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        """
        Reject naive datetimes.

        A valid timestamp must contain timezone information.
        """

        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("last_checked_at must be a timezone-aware datetime.")

        return value

    @model_validator(mode="after")
    def validate_source_location(self) -> "Evidence":
        """
        Validate the relationship between line_start and line_end.

        If both values are provided, the ending line cannot occur
        before the starting line.
        """

        if (
            self.line_start is not None
            and self.line_end is not None
            and self.line_end < self.line_start
        ):
            raise ValueError("line_end must be greater than or equal to line_start.")

        return self
