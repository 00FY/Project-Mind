
"""
Change event data contracts for ProjectMind.

Defines the structure and validation rules for file-level and
symbol-level changes detected in a Git commit.
"""

from datetime import datetime
from enum import Enum
from pathlib import PureWindowsPath
import posixpath
from typing import Any, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from projectmind.code_intelligence.models import EntityType


# ============================================================
# SCHEMA VERSION
# ============================================================

CHANGE_EVENT_SCHEMA_VERSION = 1


# ============================================================
# CONTRACT ERROR
# ============================================================

class ContractDriftError(ValueError):
    """
    Raised when incoming change-event data does not match
    the supported ProjectMind contract.
    """


# ============================================================
# ENUMS
# ============================================================

class ChangeKind(str, Enum):
    """Types of file-level changes."""

    ADDED = "ADDED"
    MODIFIED = "MODIFIED"
    DELETED = "DELETED"
    RENAMED = "RENAMED"


class SymbolChangeKind(str, Enum):
    """Types of changes to individual code symbols."""

    ADDED = "ADDED"
    MODIFIED = "MODIFIED"
    DELETED = "DELETED"


# ============================================================
# PATH NORMALIZATION
# ============================================================

def normalize_repo_path(
    path: str,
    project_root: Optional[str] = None,
) -> str:
    """
    Normalize a project file path.

    Rules:
    - Convert backslashes to forward slashes.
    - Remove a leading './'.
    - Convert absolute paths to project-relative paths when
      project_root is provided.
    - Reject paths that escape the project root.
    - Reject absolute paths when their project root is unknown.
    """

    if not isinstance(path, str) or not path.strip():
        raise ValueError("File path must be a non-empty string.")

    path = path.strip().replace("\\", "/")

    # Normalize a supplied project root.
    root = None

    if project_root is not None:
        root = project_root.strip().replace("\\", "/").rstrip("/")

        if not root:
            raise ValueError("project_root cannot be empty.")

    # Identify Windows absolute paths and POSIX absolute paths.
    windows_path = PureWindowsPath(path)
    is_windows_absolute = windows_path.is_absolute()
    is_posix_absolute = path.startswith("/")

    is_absolute = is_windows_absolute or is_posix_absolute

    if is_absolute:
        if root is None:
            raise ValueError(
                "Absolute paths require project_root for normalization."
            )

        normalized_path = posixpath.normpath(path)
        normalized_root = posixpath.normpath(root)

        # Windows paths are compared case-insensitively.
        windows_comparison = (
            PureWindowsPath(normalized_path).drive != ""
            or PureWindowsPath(normalized_root).drive != ""
        )

        compare_path = (
            normalized_path.casefold()
            if windows_comparison
            else normalized_path
        )

        compare_root = (
            normalized_root.casefold()
            if windows_comparison
            else normalized_root
        )

        if compare_path == compare_root:
            raise ValueError(
                "File path must identify a file inside the project root."
            )

        root_prefix = compare_root.rstrip("/") + "/"

        if not compare_path.startswith(root_prefix):
            raise ValueError(
                "File path must be inside the project root."
            )

        path = normalized_path[len(normalized_root.rstrip("/")) + 1:]

    # Remove leading ./ segments.
    while path.startswith("./"):
        path = path[2:]

    # Reject traversal outside the project root.
    parts = path.split("/")

    if ".." in parts:
        raise ValueError(
            "File path must not contain '..' traversal segments."
        )

    normalized = posixpath.normpath(path)

    if normalized in ("", ".", "..") or normalized.startswith("../"):
        raise ValueError("Invalid repository-relative file path.")

    if normalized.startswith("/"):
        raise ValueError("File path must be repository-relative.")

    return normalized


# ============================================================
# SYMBOL CHANGE
# ============================================================

class SymbolChange(BaseModel):
    """
    Represents a change to an individual code symbol.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    qualified_name: str = Field(
        min_length=1,
        description="Fully qualified name of the affected symbol.",
    )

    symbol_kind: EntityType = Field(
        description="Type of code entity affected by the change.",
    )

    change: SymbolChangeKind

    start_line: Optional[int] = Field(
        default=None,
        ge=1,
        description="Starting line of the affected symbol.",
    )

    end_line: Optional[int] = Field(
        default=None,
        ge=1,
        description="Ending line of the affected symbol.",
    )

    @model_validator(mode="after")
    def validate_line_range(self) -> "SymbolChange":
        """Ensure the ending line is not before the starting line."""

        if (
            self.start_line is not None
            and self.end_line is not None
            and self.end_line < self.start_line
        ):
            raise ValueError(
                "end_line must be greater than or equal to start_line."
            )

        return self


# ============================================================
# CHANGE EVENT
# ============================================================

class ChangeEvent(BaseModel):
    """
    Represents file-level and symbol-level changes introduced
    by a Git commit.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    # ========================================================
    # SCHEMA AND GIT INFORMATION
    # ========================================================

    schema_version: int = Field(
        default=CHANGE_EVENT_SCHEMA_VERSION,
        ge=1,
    )

    commit: str = Field(
        min_length=1,
        description="Git commit that introduced the change.",
    )

    base_commit: Optional[str] = Field(
        default=None,
        min_length=1,
        description="Optional base commit used for comparison.",
    )

    committed_at: datetime = Field(
        description="Timezone-aware commit timestamp.",
    )

    # ========================================================
    # FILE CHANGE INFORMATION
    # ========================================================

    file: str = Field(
        min_length=1,
        description="Current repository-relative file path.",
    )

    change: ChangeKind

    old_path: Optional[str] = Field(
        default=None,
        min_length=1,
        description="Previous file path, required for renames.",
    )

    # ========================================================
    # SYMBOL CHANGE INFORMATION
    # ========================================================

    affected_symbols: list[SymbolChange] = Field(
        default_factory=list,
        description="Symbols affected by this file change.",
    )

    # ========================================================
    # CHANGE CLASSIFICATION
    # ========================================================

    is_cosmetic: bool = Field(
        default=False,
        description="Whether the change is cosmetic.",
    )

    # ========================================================
    # PATH VALIDATION
    # ========================================================

    @field_validator("file", "old_path", mode="before")
    @classmethod
    def normalize_paths(
        cls,
        value: Any,
        info: ValidationInfo,
    ) -> Any:
        """Normalize file paths using the optional project root."""

        if value is None:
            return None

        context = info.context or {}
        project_root = context.get("project_root")

        return normalize_repo_path(
            value,
            project_root=project_root,
        )

    # ========================================================
    # TIMESTAMP VALIDATION
    # ========================================================

    @field_validator("committed_at")
    @classmethod
    def validate_committed_at(
        cls,
        value: datetime,
    ) -> datetime:
        """Reject timestamps without timezone information."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "committed_at must be timezone-aware."
            )

        return value

    # ========================================================
    # MODEL VALIDATION
    # ========================================================

    @model_validator(mode="after")
    def validate_change_event(self) -> "ChangeEvent":
        """Validate schema version and rename requirements."""

        if self.schema_version != CHANGE_EVENT_SCHEMA_VERSION:
            raise ContractDriftError(
                f"Contract drift: expected "
                f"v{CHANGE_EVENT_SCHEMA_VERSION}, "
                f"received v{self.schema_version}."
            )

        if self.change == ChangeKind.RENAMED:
            if self.old_path is None:
                raise ValueError(
                    "old_path is required when change is RENAMED."
                )

        elif self.old_path is not None:
            raise ValueError(
                "old_path is only permitted when change is RENAMED."
            )

        return self

    # ========================================================
    # DICTIONARY CONVERSION
    # ========================================================

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        project_root: Optional[str] = None,
    ) -> "ChangeEvent":
        """
        Construct a ChangeEvent from an incoming dictionary.

        Unsupported schema versions raise ContractDriftError.
        Other validation errors are rewrapped as contract drift
        errors so integration failures are clearly identifiable.
        """

        if not isinstance(data, dict):
            raise ContractDriftError(
                f"Contract drift: expected "
                f"v{CHANGE_EVENT_SCHEMA_VERSION}; "
                "input must be a dictionary."
            )

        incoming_version = data.get("schema_version")

        if incoming_version != CHANGE_EVENT_SCHEMA_VERSION:
            raise ContractDriftError(
                f"Contract drift: expected "
                f"v{CHANGE_EVENT_SCHEMA_VERSION}, "
                f"received v{incoming_version}."
            )

        try:
            return cls.model_validate(
                data,
                context={"project_root": project_root},
            )

        except ValidationError as exc:
            raise ContractDriftError(
                f"Contract drift: expected "
                f"v{CHANGE_EVENT_SCHEMA_VERSION}. "
                f"Validation failed: {exc}"
            ) from exc
