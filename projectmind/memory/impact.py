"""Pydantic models and analysis logic for ProjectMind change impact."""

from collections import defaultdict
from datetime import datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING, Optional
from projectmind.code_intelligence.dependency_graph import (
    DependencyGraphInterface,
)
from projectmind.code_intelligence.models import RelationshipType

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
    SymbolChangeKind,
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

# Centralized severity policy.
# Lower rank numbers represent stronger severity.

SEVERITY_RULES = {
    ("FILE", "DELETED"): ImpactSeverity.CRITICAL,
    ("FILE", "MODIFIED_WITH_SYMBOLS"): ImpactSeverity.LOW,
    ("FILE", "MODIFIED_WITHOUT_SYMBOLS"): ImpactSeverity.MEDIUM,
    ("DIRECTORY", "ANY"): ImpactSeverity.LOW,
    ("SYMBOL", "DELETED"): ImpactSeverity.CRITICAL,
    ("SYMBOL", "MODIFIED"): ImpactSeverity.HIGH,
    ("SYMBOL_PARENT", "ANY"): ImpactSeverity.MEDIUM,
    ("SYMBOL_CHILD", "ANY"): ImpactSeverity.MEDIUM,
    ("ENTITY", "ANY"): ImpactSeverity.LOW,
    ("INDIRECT", "ANY"): ImpactSeverity.LOW,
    ("AMBIGUOUS", "ANY"): ImpactSeverity.LOW,
    ("ANY", "RENAMED"): ImpactSeverity.INFO,
}

IMPORTANCE_THRESHOLD = 0.8
MAX_INDIRECT_PER_EVENT = 20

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
        dependency_graph: DependencyGraphInterface | None = None,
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
                change=event.change,
                has_affected_symbols=bool(event.affected_symbols),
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
            change=event.change,
            affected_symbols=event.affected_symbols,
        )

        # Convert grouped matches into one result per memory.
        self._add_indirect_matches(matches, event, symbols)
        impacted = self._build_impacted_memories(
            matches,
            is_cosmetic=event.is_cosmetic,
        )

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
        change: ChangeKind,
        has_affected_symbols: bool,
    ) -> None:
        """Add exact-file and directory evidence matches."""

        if change == ChangeKind.RENAMED:
            file_severity = SEVERITY_RULES[("ANY", "RENAMED")]
        elif change == ChangeKind.DELETED:
            file_severity = SEVERITY_RULES[("FILE", "DELETED")]
        elif has_affected_symbols:
            file_severity = SEVERITY_RULES[
                ("FILE", "MODIFIED_WITH_SYMBOLS")
            ]
        else:
            file_severity = SEVERITY_RULES[
                ("FILE", "MODIFIED_WITHOUT_SYMBOLS")
            ]

        exact_hits = self.repository.find_memories_by_exact_file(path)

        for memory_id, evidence_id, matched_value in exact_hits:
            self._add_match(
                matches,
                memory_id,
                MatchKind.FILE,
                evidence_id,
                matched_value,
                event_file,
                file_severity,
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
                (
                    SEVERITY_RULES[("ANY", "RENAMED")]
                    if change == ChangeKind.RENAMED
                    else SEVERITY_RULES[("DIRECTORY", "ANY")]
                ),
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
        change: ChangeKind,
        affected_symbols: list,
    ) -> None:
        """Add exact, parent, child, ambiguous, and entity matches."""

        if not symbols:
            return

        # Exact, parent, and child symbol evidence matches.
        exact_and_related = self.repository.find_memories_by_symbols(
            path,
            symbols,
        )

        deleted_symbols = {
            item.qualified_name
            for item in affected_symbols
            if item.change == SymbolChangeKind.DELETED
        }

        for memory_id, evidence_id, matched_value in exact_and_related:
            reason_kind = self._classify_symbol_match(
                matched_value,
                symbols,
            )

            if change == ChangeKind.RENAMED:
                severity = SEVERITY_RULES[("ANY", "RENAMED")]

            elif (
                reason_kind == MatchKind.SYMBOL
                and matched_value in deleted_symbols
            ):
                severity = SEVERITY_RULES[("SYMBOL", "DELETED")]

            elif reason_kind == MatchKind.SYMBOL:
                severity = SEVERITY_RULES[("SYMBOL", "MODIFIED")]

            elif reason_kind == MatchKind.SYMBOL_PARENT:
                severity = SEVERITY_RULES[("SYMBOL_PARENT", "ANY")]

            else:
                severity = SEVERITY_RULES[("SYMBOL_CHILD", "ANY")]

            self._add_match(
                matches,
                memory_id,
                reason_kind,
                evidence_id,
                matched_value,
                event_file,
                severity,
            )

        # Ambiguous symbol matches.
        ambiguous_hits = (
            self.repository.find_memories_by_ambiguous_symbols(
                path,
                symbols,
            )
        )

        for memory_id, evidence_id, matched_value in ambiguous_hits:
            severity = (
                SEVERITY_RULES[("ANY", "RENAMED")]
                if change == ChangeKind.RENAMED
                else SEVERITY_RULES[("AMBIGUOUS", "ANY")]
            )

            self._add_match(
                matches,
                memory_id,
                MatchKind.AMBIGUOUS,
                evidence_id,
                matched_value,
                event_file,
                severity,
            )

        # Entity-only matches. These have no evidence ID.
        entity_hits = self.repository.find_memories_by_entities(symbols)

        for memory_id, evidence_id, matched_value in entity_hits:
            severity = (
                SEVERITY_RULES[("ANY", "RENAMED")]
                if change == ChangeKind.RENAMED
                else SEVERITY_RULES[("ENTITY", "ANY")]
            )

            self._add_match(
                matches,
                memory_id,
                MatchKind.ENTITY,
                evidence_id,
                matched_value,
                event_file,
                severity,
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
        is_cosmetic: bool = False,
    ) -> list[ImpactedMemory]:
        """Load importance and build one result per matched memory."""

        impacted = []

        severity_order = [
            ImpactSeverity.CRITICAL,
            ImpactSeverity.HIGH,
            ImpactSeverity.MEDIUM,
            ImpactSeverity.LOW,
            ImpactSeverity.INFO,
        ]

        for memory_id in sorted(matches):
            memory = self.repository.get_memory(memory_id)
            grouped = matches[memory_id]

            severity = grouped["severity"]

            # High-importance memories receive a one-level increase.
            if memory.importance >= IMPORTANCE_THRESHOLD:
                current_index = severity_order.index(severity)

                if current_index > 0:
                    severity = severity_order[current_index - 1]

            # Cosmetic changes always finish at INFO.
            # This override prevents importance from raising cosmetic alerts.
            if is_cosmetic:
                severity = ImpactSeverity.INFO

            reasons = list(grouped["reasons"].values())

            impacted.append(
                ImpactedMemory(
                    memory_id=memory_id,
                    severity=severity,
                    reasons=sorted(
                        reasons,
                        key=lambda reason: (
                            reason.kind,
                            reason.event_file or "",
                            reason.matched_value,
                            reason.evidence_id or "",
                        ),
                    ),
                    is_indirect=all(
                        reason.kind == MatchKind.INDIRECT
                        for reason in reasons
                    ),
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

    def _add_indirect_matches(
    self,
    matches: dict,
    event: ChangeEvent,
    symbols: list[str],
) -> None:
        """Find memories affected through dependent code entities."""

        if self.dependency_graph is None:
            return

        relationship_types = {
            RelationshipType.IMPORTS,
            RelationshipType.INHERITS,
            RelationshipType.CALLS,
        }

        for symbol in symbols:
            changed_entities = self.dependency_graph.find_entities(
                event.file, symbol
            )

            for changed_entity in changed_entities:
                dependents = self.dependency_graph.get_transitive_dependents(
                    changed_entity.entity_id,
                    relationship_types=relationship_types,
                )

                for dependent in dependents:
                    hits = self.repository.find_memories_by_symbols(
                        dependent.file,
                        [dependent.name],
                    )

                    for memory_id, evidence_id, matched_value in hits:
                        self._add_match(
                            matches,
                            memory_id,
                            MatchKind.INDIRECT,
                            evidence_id,
                            matched_value,
                            event.file,
                            (
                                SEVERITY_RULES[("ANY", "RENAMED")]
                                if event.change == ChangeKind.RENAMED
                                else SEVERITY_RULES[("INDIRECT", "ANY")]
                            ),
                        )
