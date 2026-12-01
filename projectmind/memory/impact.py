
# """Pydantic models for ProjectMind change-impact reports."""

# from datetime import datetime, timezone
# from enum import StrEnum
# from typing import Optional

# from pydantic import (
#     BaseModel,
#     ConfigDict,
#     Field,
#     computed_field,
#     field_validator,
#     model_validator,
# )

# from projectmind.memory.change_event import ChangeKind


# class ImpactSeverity(StrEnum):
#     """Severity of a memory's potential impact."""

#     CRITICAL = "CRITICAL"
#     HIGH = "HIGH"
#     MEDIUM = "MEDIUM"
#     LOW = "LOW"
#     INFO = "INFO"

#     @property
#     def rank(self) -> int:
#         """Lower rank means greater severity."""
#         return {
#             ImpactSeverity.CRITICAL: 0,
#             ImpactSeverity.HIGH: 1,
#             ImpactSeverity.MEDIUM: 2,
#             ImpactSeverity.LOW: 3,
#             ImpactSeverity.INFO: 4,
#         }[self]


# class MatchKind(StrEnum):
#     """Reason a memory was matched to a code change."""

#     FILE = "FILE"
#     DIRECTORY = "DIRECTORY"
#     SYMBOL = "SYMBOL"
#     SYMBOL_PARENT = "SYMBOL_PARENT"
#     SYMBOL_CHILD = "SYMBOL_CHILD"
#     ENTITY = "ENTITY"
#     INDIRECT = "INDIRECT"
#     AMBIGUOUS = "AMBIGUOUS"


# class MatchReason(BaseModel):
#     """Explains why a memory was considered affected."""

#     model_config = ConfigDict(
#         extra="forbid",
#         validate_assignment=True,
#     )

#     kind: MatchKind
#     evidence_id: Optional[str] = None
#     matched_value: str = Field(min_length=1)


# class ImpactedMemory(BaseModel):
#     """One memory potentially affected by a code change."""

#     model_config = ConfigDict(
#         extra="forbid",
#         validate_assignment=True,
#     )

#     memory_id: str = Field(min_length=1)
#     severity: ImpactSeverity
#     reasons: list[MatchReason] = Field(default_factory=list)
#     is_indirect: bool = False
#     requires_verification: bool = True

#     # Snapshot of Memory.importance used for report ordering.
#     # This is not a replacement for the canonical Memory record.
#     importance: float = Field(default=0.5, ge=0.0, le=1.0)


# class ImpactReport(BaseModel):
#     """Structured impact-analysis result for one change event."""

#     model_config = ConfigDict(
#         extra="forbid",
#         validate_assignment=True,
#     )

#     commit: str = Field(min_length=1)
#     file: str = Field(min_length=1)
#     change: ChangeKind
#     impacted: list[ImpactedMemory] = Field(default_factory=list)
#     generated_at: datetime = Field(
#         default_factory=lambda: datetime.now(timezone.utc)
#     )

#     @field_validator("generated_at")
#     @classmethod
#     def generated_at_must_be_timezone_aware(
#         cls, value: datetime
#     ) -> datetime:
#         if value.tzinfo is None or value.utcoffset() is None:
#             raise ValueError("generated_at must be timezone-aware.")
#         return value

#     @model_validator(mode="after")
#     def sort_impacted_memories(self):
#         """Sort by severity first, then importance, both descending."""
#         self.impacted.sort(
#             key=lambda item: (
#                 item.severity.rank,
#                 -item.importance,
#                 item.memory_id,
#             )
#         )
#         return self

#     @computed_field
#     @property
#     def counts(self) -> dict[str, int]:
#         """Return the number of impacted memories at each severity."""
#         return {
#             severity.value: sum(
#                 item.severity == severity for item in self.impacted
#             )
#             for severity in ImpactSeverity
#         }



"""Pydantic models and analysis logic for ProjectMind change impact."""

from collections import defaultdict
from datetime import datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from projectmind.memory.change_event import (
    ChangeEvent,
    ChangeKind,
)

if TYPE_CHECKING:
    from projectmind.memory.repository import MemoryRepository


# ============================================================
# IMPACT MODELS
# ============================================================

class ImpactSeverity(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"

    @property
    def rank(self) -> int:
        return {
            ImpactSeverity.CRITICAL: 0,
            ImpactSeverity.HIGH: 1,
            ImpactSeverity.MEDIUM: 2,
            ImpactSeverity.LOW: 3,
            ImpactSeverity.INFO: 4,
        }[self]


class MatchKind(StrEnum):
    FILE = "FILE"
    DIRECTORY = "DIRECTORY"
    SYMBOL = "SYMBOL"
    SYMBOL_PARENT = "SYMBOL_PARENT"
    SYMBOL_CHILD = "SYMBOL_CHILD"
    ENTITY = "ENTITY"
    INDIRECT = "INDIRECT"
    AMBIGUOUS = "AMBIGUOUS"

class MatchReason(BaseModel):
    """Explains why a memory was considered affected."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    kind: MatchKind
    evidence_id: Optional[str] = None
    matched_value: str = Field(min_length=1)
    event_file: Optional[str] = None


class ImpactedMemory(BaseModel):
    """One memory potentially affected by a code change."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )

    memory_id: str = Field(min_length=1)
    severity: ImpactSeverity
    reasons: list[MatchReason] = Field(default_factory=list)
    is_indirect: bool = False
    requires_verification: bool = True
    importance: float = Field(default=0.5, ge=0.0, le=1.0)


class ImpactReport(BaseModel):
    """Impact-analysis result for one change event."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    commit: str = Field(min_length=1)
    file: str = Field(min_length=1)
    change: ChangeKind
    impacted: list[ImpactedMemory] = Field(default_factory=list)
    events_analyzed: int = Field(default=1, ge=1)
    events_without_matches: int = Field(default=0, ge=0)
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("generated_at")
    @classmethod
    def generated_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def sort_impacted_memories(self):
        self.impacted.sort(
            key=lambda item: (
                item.severity.rank,
                -item.importance,
                item.memory_id,
            )
        )

        if self.events_without_matches > self.events_analyzed:
            raise ValueError(
                "events_without_matches cannot exceed events_analyzed."
            )

        return self

    @computed_field
    @property
    def counts(self) -> dict[str, int]:
        return {
            severity.value: sum(
                item.severity == severity
                for item in self.impacted
            )
            for severity in ImpactSeverity
        }


class BatchImpactReport(BaseModel):
    """Combined impact result for all events in one commit."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    commit: str = Field(min_length=1)
    files: list[str] = Field(default_factory=list)
    events_analyzed: int = Field(ge=1)
    events_without_matches: int = Field(ge=0)
    impacted: list[ImpactedMemory] = Field(default_factory=list)
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("generated_at")
    @classmethod
    def generated_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def validate_and_sort(self):
        object.__setattr__(self, "files", sorted(set(self.files)))
        self.impacted.sort(
        key=lambda item: (
                item.severity.rank,
                -item.importance,
                item.memory_id,
            )
        )
        if self.events_without_matches > self.events_analyzed:
            raise ValueError(
                "events_without_matches cannot exceed events_analyzed."
            )
        return self

    @computed_field
    @property
    def counts(self) -> dict[str, int]:
        return {
            severity.value: sum(
                item.severity == severity
                for item in self.impacted
            )
            for severity in ImpactSeverity
        }


# ============================================================
# CHANGE IMPACT ANALYZER
# ============================================================

class ChangeImpactAnalyzer:
    """
    Finds stored memories whose evidence may be affected by code changes.

    This class is read-only. It does not modify memory status,
    evidence, or lifecycle transitions.
    """

    def __init__(
        self,
        repository: "MemoryRepository",
        dependency_graph: Optional[object] = None,
    ) -> None:
        self.repository = repository
        self.dependency_graph = dependency_graph

    # --------------------------------------------------------
    # SINGLE EVENT ANALYSIS
    # --------------------------------------------------------

    def analyze(self, event: ChangeEvent) -> ImpactReport:
        """Analyze one change event and return its impact report."""

        matches: dict[str, dict] = {}

        # A newly added file cannot invalidate old file evidence.
        # Symbol searches are still useful if the path has prior
        # evidence or the symbols are already represented in memory.
        if event.change != ChangeKind.ADDED:
            paths = [event.file]

            if event.old_path:
                paths.append(event.old_path)

            for path in dict.fromkeys(paths):
                self._add_file_matches(
                    matches=matches,
                    path=path,
                    event_file=event.file,
                )

        # Search qualified symbols in the current file.
        symbols = list(dict.fromkeys(
            symbol.qualified_name
            for symbol in event.affected_symbols
        ))

        symbol_paths = [event.file]

        if event.old_path:
            symbol_paths.append(event.old_path)

        for path in dict.fromkeys(symbol_paths):
            self._add_symbol_matches(
                matches=matches,
                path=path,
                symbols=symbols,
                event_file=event.file,
            )

        # Convert grouped matches into one result per memory.
        impacted = self._build_impacted_memories(matches)

        return ImpactReport(
            commit=event.commit,
            file=event.file,
            change=event.change,
            impacted=impacted,
            events_analyzed=1,
            events_without_matches=1 if not impacted else 0,
        )

    # --------------------------------------------------------
    # FILE AND DIRECTORY MATCHES
    # --------------------------------------------------------

    def _add_file_matches(
        self,
        matches: dict,
        path: str,
        event_file: str,
    ) -> None:
        """Add exact-file and directory evidence matches."""

        exact_hits = self.repository.find_memories_by_exact_file(path)

        for memory_id, evidence_id, matched_value in exact_hits:
            self._add_match(
                matches,
                memory_id,
                MatchKind.FILE,
                evidence_id,
                matched_value,
                event_file,
                ImpactSeverity.HIGH,
            )

        directory_hits = self.repository.find_memories_by_directory(path)

        for memory_id, evidence_id, matched_value in directory_hits:
            self._add_match(
                matches,
                memory_id,
                MatchKind.DIRECTORY,
                evidence_id,
                matched_value,
                event_file,
                ImpactSeverity.MEDIUM,
            )

    # --------------------------------------------------------
    # SYMBOL MATCHES
    # --------------------------------------------------------

    def _add_symbol_matches(
        self,
        matches: dict,
        path: str,
        symbols: list[str],
        event_file: str,
    ) -> None:
        """Add exact, parent, child, and ambiguous symbol matches."""

        if not symbols:
            return

        exact_and_related = self.repository.find_memories_by_symbols(
            path,
            symbols,
        )

        for memory_id, evidence_id, matched_value in exact_and_related:
            reason_kind = self._classify_symbol_match(
                matched_value,
                symbols,
            )

            severity = (
                ImpactSeverity.HIGH
                if reason_kind == MatchKind.SYMBOL
                else ImpactSeverity.MEDIUM
            )

            self._add_match(
                matches,
                memory_id,
                reason_kind,
                evidence_id,
                matched_value,
                event_file,
                severity,
            )

        ambiguous_hits = (
            self.repository.find_memories_by_ambiguous_symbols(
                path,
                symbols,
            )
        )

        for memory_id, evidence_id, matched_value in ambiguous_hits:
            self._add_match(
                matches,
                memory_id,
                MatchKind.AMBIGUOUS,
                evidence_id,
                matched_value,
                event_file,
                ImpactSeverity.LOW,
            )

    @staticmethod
    def _classify_symbol_match(
        matched_value: str,
        changed_symbols: list[str],
    ) -> MatchKind:
        """Classify a dotted-name match without loose substring matching."""

        for changed in changed_symbols:
            if matched_value == changed:
                return MatchKind.SYMBOL

            if changed.startswith(matched_value + "."):
                return MatchKind.SYMBOL_PARENT

            if matched_value.startswith(changed + "."):
                return MatchKind.SYMBOL_CHILD

        raise ValueError(
            "Repository returned a symbol that is not an exact, "
            "parent, or child match: "
            f"{matched_value}"
        )

    # --------------------------------------------------------
    # MATCH GROUPING
    # --------------------------------------------------------

    @staticmethod
    def _add_match(
        matches: dict,
        memory_id: str,
        kind: MatchKind,
        evidence_id: Optional[str],
        matched_value: str,
        event_file: str,
        severity: ImpactSeverity,
    ) -> None:
        """Group multiple reasons under the same memory ID."""

        if memory_id not in matches:
            matches[memory_id] = {
                "reasons": {},
                "severity": severity,
            }

        current = matches[memory_id]

        reason = MatchReason(
            kind=kind,
            evidence_id=evidence_id,
            matched_value=matched_value,
            event_file=event_file,
        )

        # Deduplicate identical reasons.
        reason_key = (
            reason.kind,
            reason.evidence_id,
            reason.matched_value,
            reason.event_file,
        )
        current["reasons"][reason_key] = reason

        # Keep the strongest severity.
        if severity.rank < current["severity"].rank:
            current["severity"] = severity

    # --------------------------------------------------------
    # BUILD IMPACTED MEMORY OBJECTS
    # --------------------------------------------------------

    def _build_impacted_memories(
        self,
        matches: dict,
    ) -> list[ImpactedMemory]:
        """Load importance and build one result per matched memory."""

        impacted = []

        for memory_id in sorted(matches):
            memory = self.repository.get_memory(memory_id)
            grouped = matches[memory_id]

            impacted.append(
                ImpactedMemory(
                    memory_id=memory_id,
                    severity=grouped["severity"],
                    reasons=sorted(
                        grouped["reasons"].values(),
                        key=lambda reason: (
                            reason.kind,
                            reason.event_file or "",
                            reason.matched_value,
                            reason.evidence_id or "",
                        ),
                    ),
                    is_indirect=False,
                    requires_verification=True,
                    importance=memory.importance,
                )
            )

        return impacted

    # --------------------------------------------------------
    # BATCH ANALYSIS
    # --------------------------------------------------------

    def analyze_batch(
        self,
        events: list[ChangeEvent],
    ) -> dict[str, BatchImpactReport]:
        """
        Analyze multiple events and combine results by commit.

        A memory matched by several files in one commit appears
        once, with all its distinct match reasons.
        """

        if not events:
            return {}

        events_by_commit: dict[str, list[ChangeEvent]] = defaultdict(list)

        for event in events:
            events_by_commit[event.commit].append(event)

        reports: dict[str, BatchImpactReport] = {}

        for commit in sorted(events_by_commit):
            commit_events = sorted(
                events_by_commit[commit],
                key=lambda event: (
                    event.file,
                    event.change.value,
                ),
            )

            combined: dict[str, dict] = {}
            events_without_matches = 0

            for event in commit_events:
                report = self.analyze(event)

                if not report.impacted:
                    events_without_matches += 1

                for impacted_memory in report.impacted:
                    if impacted_memory.memory_id not in combined:
                        combined[impacted_memory.memory_id] = {
                            "severity": impacted_memory.severity,
                            "importance": impacted_memory.importance,
                            "is_indirect": impacted_memory.is_indirect,
                            "requires_verification": (
                                impacted_memory.requires_verification
                            ),
                            "reasons": {},
                        }

                    target = combined[impacted_memory.memory_id]

                    if (
                        impacted_memory.severity.rank
                        < target["severity"].rank
                    ):
                        target["severity"] = impacted_memory.severity

                    for reason in impacted_memory.reasons:
                        reason_key = (
                            reason.kind,
                            reason.evidence_id,
                            reason.matched_value,
                            reason.event_file,
                        )
                        target["reasons"][reason_key] = reason

            impacted = []

            for memory_id in sorted(combined):
                item = combined[memory_id]

                impacted.append(
                    ImpactedMemory(
                        memory_id=memory_id,
                        severity=item["severity"],
                        importance=item["importance"],
                        is_indirect=item["is_indirect"],
                        requires_verification=item["requires_verification"],
                        reasons=sorted(
                            item["reasons"].values(),
                            key=lambda reason: (
                                reason.kind,
                                reason.event_file or "",
                                reason.matched_value,
                                reason.evidence_id or "",
                            ),
                        ),
                    )
                )

            reports[commit] = BatchImpactReport(
                commit=commit,
                files=[event.file for event in commit_events],
                events_analyzed=len(commit_events),
                events_without_matches=events_without_matches,
                impacted=impacted,
            )

        return reports
