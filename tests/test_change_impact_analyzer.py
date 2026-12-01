
from datetime import datetime, timezone

from projectmind.memory.change_event import (
    ChangeEvent,
    ChangeKind,
    SymbolChange,
    SymbolChangeKind,
)
from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.impact import (
    BatchImpactReport,
    ChangeImpactAnalyzer,
    ImpactSeverity,
    MatchKind,
)
from projectmind.memory.models import Memory
from projectmind.memory.repository import MemoryRepository
from projectmind.code_intelligence.models import EntityType


def make_event(
    file="src/auth.py",
    change=ChangeKind.MODIFIED,
    symbols=None,
    old_path=None,
    commit="commit-123",
):
    return ChangeEvent(
        commit=commit,
        committed_at=datetime.now(timezone.utc),
        file=file,
        change=change,
        old_path=old_path,
        affected_symbols=symbols or [],
    )


def add_memory(
    repository,
    memory_id,
    evidence_id,
    file_path,
    symbol=None,
    importance=0.5,
    status=MemoryStatus.ACTIVE,
):
    evidence = Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path=file_path,
        symbol=symbol,
        description=f"Code evidence for {file_path}",
    )

    repository.create_evidence(evidence)

    memory = Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=f"Memory {memory_id}",
        importance=importance,
        status=status,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        evidence=[evidence_id],
    )

    repository.create_memory(memory)


def test_exact_file_match_returns_high_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M1",
            "E1",
            "src/auth.py",
            importance=0.8,
        )

        analyzer = ChangeImpactAnalyzer(repository)
        report = analyzer.analyze(make_event())

        assert len(report.impacted) == 1
        assert report.impacted[0].memory_id == "M1"
        assert report.impacted[0].severity == ImpactSeverity.HIGH
        assert report.impacted[0].importance == 0.8
        assert report.impacted[0].reasons[0].kind == MatchKind.FILE


def test_directory_match_returns_medium_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M1",
            "E1",
            "src",
        )

        analyzer = ChangeImpactAnalyzer(repository)
        report = analyzer.analyze(make_event())

        assert len(report.impacted) == 1
        assert report.impacted[0].severity == ImpactSeverity.MEDIUM
        assert report.impacted[0].reasons[0].kind == MatchKind.DIRECTORY


def test_exact_symbol_match_is_recorded():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M1",
            "E1",
            "src/auth.py",
            symbol="AuthService.login",
        )

        event = make_event(
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ]
        )

        analyzer = ChangeImpactAnalyzer(repository)
        report = analyzer.analyze(event)

        assert len(report.impacted) == 1
        assert any(
            reason.kind == MatchKind.SYMBOL
            for reason in report.impacted[0].reasons
        )


def test_no_matches_are_reported_explicitly():
    with MemoryRepository(":memory:") as repository:
        analyzer = ChangeImpactAnalyzer(repository)
        report = analyzer.analyze(make_event())

        assert report.impacted == []
        assert report.events_analyzed == 1
        assert report.events_without_matches == 1


def test_added_file_skips_file_evidence_search():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M1",
            "E1",
            "src",
        )

        analyzer = ChangeImpactAnalyzer(repository)
        report = analyzer.analyze(
            make_event(change=ChangeKind.ADDED)
        )

        assert report.impacted == []


def test_batch_deduplicates_memory_across_files():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M1",
            "E1",
            "src",
        )

        events = [
            make_event(file="src/auth.py"),
            make_event(file="src/user.py"),
        ]

        analyzer = ChangeImpactAnalyzer(repository)
        reports = analyzer.analyze_batch(events)

        assert "commit-123" in reports

        batch = reports["commit-123"]
        assert isinstance(batch, BatchImpactReport)
        assert batch.events_analyzed == 2
        assert batch.events_without_matches == 0
        assert len(batch.impacted) == 1
        assert batch.impacted[0].memory_id == "M1"
        assert len(batch.impacted[0].reasons) == 2


def test_rename_matches_evidence_from_old_path():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_RENAMED",
            "E_RENAMED",
            "src/auth.py",
        )

        event = make_event(
            file="src/security.py",
            change=ChangeKind.RENAMED,
            old_path="src/auth.py",
        )

        report = ChangeImpactAnalyzer(repository).analyze(event)

        assert len(report.impacted) == 1
        assert report.impacted[0].memory_id == "M_RENAMED"

        reason = report.impacted[0].reasons[0]

        assert reason.kind == MatchKind.FILE
        assert reason.matched_value == "src/auth.py"
        assert reason.event_file == "src/security.py"


def test_parent_and_child_symbol_matches_are_classified():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_PARENT",
            "E_PARENT",
            "src/auth.py",
            symbol="AuthService",
        )

        add_memory(
            repository,
            "M_CHILD",
            "E_CHILD",
            "src/auth.py",
            symbol="AuthService.login.validate",
        )

        event = make_event(
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ]
        )

        report = ChangeImpactAnalyzer(repository).analyze(event)

        results = {
            item.memory_id: item
            for item in report.impacted
        }

        assert set(results) == {"M_PARENT", "M_CHILD"}

        assert any(
            reason.kind == MatchKind.SYMBOL_PARENT
            for reason in results["M_PARENT"].reasons
        )

        assert any(
            reason.kind == MatchKind.SYMBOL_CHILD
            for reason in results["M_CHILD"].reasons
        )

        assert results["M_PARENT"].severity == ImpactSeverity.HIGH
        assert results["M_CHILD"].severity == ImpactSeverity.HIGH


def test_ambiguous_bare_symbol_match_returns_low_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_AMBIGUOUS",
            "E_AMBIGUOUS",
            "src/auth.py",
            symbol="login",
        )

        event = make_event(
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ]
        )

        report = ChangeImpactAnalyzer(repository).analyze(event)

        assert len(report.impacted) == 1

        impacted = report.impacted[0]

        assert impacted.memory_id == "M_AMBIGUOUS"
        assert impacted.severity == ImpactSeverity.HIGH

        assert any(
            reason.kind == MatchKind.AMBIGUOUS
            for reason in impacted.reasons
        )

def test_analyzer_excludes_historical_and_contradicted_memories():
    with MemoryRepository(":memory:") as repository:
        statuses = [
            ("M_ACTIVE", MemoryStatus.ACTIVE),
            ("M_STALE", MemoryStatus.STALE),
            ("M_REVIEW", MemoryStatus.NEEDS_REVIEW),
            ("M_HISTORICAL", MemoryStatus.HISTORICAL),
            ("M_CONTRADICTED", MemoryStatus.CONTRADICTED),
        ]

        for index, (memory_id, status) in enumerate(statuses):
            add_memory(
                repository,
                memory_id,
                f"E_STATUS_{index}",
                "src/auth.py",
                status=status,
            )

        report = ChangeImpactAnalyzer(repository).analyze(
            make_event()
        )

        assert {
            item.memory_id
            for item in report.impacted
        } == {
            "M_ACTIVE",
            "M_STALE",
            "M_REVIEW",
        }


def test_impacted_memories_are_sorted_deterministically():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_B",
            "E_B",
            "src/auth.py",
            importance=0.8,
        )

        add_memory(
            repository,
            "M_A",
            "E_A",
            "src/auth.py",
            importance=0.8,
        )

        add_memory(
            repository,
            "M_TOP",
            "E_TOP",
            "src/auth.py",
            importance=0.9,
        )

        add_memory(
            repository,
            "M_DIRECTORY",
            "E_DIRECTORY",
            "src",
            importance=1.0,
        )

        analyzer = ChangeImpactAnalyzer(repository)
        event = make_event()

        report = analyzer.analyze(event)

        assert [
            item.memory_id for item in report.impacted
        ] == [
            "M_TOP",
            "M_A",
            "M_B",
            "M_DIRECTORY",
        ]

        batch = analyzer.analyze_batch([event])["commit-123"]

        assert [
            item.memory_id for item in batch.impacted
        ] == [
            "M_TOP",
            "M_A",
            "M_B",
            "M_DIRECTORY",
        ]


def test_batch_groups_events_by_commit():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_AUTH",
            "E_AUTH",
            "src/auth.py",
        )

        add_memory(
            repository,
            "M_USER",
            "E_USER",
            "src/user.py",
        )

        events = [
            make_event(
                file="src/auth.py",
                commit="commit-A",
            ),
            make_event(
                file="src/user.py",
                commit="commit-B",
            ),
        ]

        reports = ChangeImpactAnalyzer(repository).analyze_batch(
            events
        )

        assert set(reports) == {"commit-A", "commit-B"}

        assert reports["commit-A"].events_analyzed == 1
        assert reports["commit-B"].events_analyzed == 1

        assert [
            item.memory_id
            for item in reports["commit-A"].impacted
        ] == ["M_AUTH"]

        assert [
            item.memory_id
            for item in reports["commit-B"].impacted
        ] == ["M_USER"]