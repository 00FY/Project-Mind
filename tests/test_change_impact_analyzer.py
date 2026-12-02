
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

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeRelationship,
    EntityType,
    RelationshipType,
)
from projectmind.code_intelligence.dependency_graph import DependencyGraph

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


def add_entity_memory(
    repository,
    memory_id,
    entity,
    importance=0.5,
):
    memory = Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=f"Memory {memory_id}",
        importance=importance,
        status=MemoryStatus.ACTIVE,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        related_entities=[entity],
    )

    repository.create_memory(memory)


def make_entity(entity_id, name, file, entity_type=EntityType.FUNCTION):
    return CodeEntity(
        entity_id=entity_id,
        type=entity_type,
        name=name,
        file=file,
        line_start=1,
        line_end=10,
        language="python",
    )


def make_relationship(source, target, relationship_type):
    return CodeRelationship(
        source_entity_id=source,
        target_entity_id=target,
        relationship_type=relationship_type,
    )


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
        assert report.impacted[0].severity == ImpactSeverity.LOW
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

        assert results["M_PARENT"].severity == ImpactSeverity.MEDIUM
        assert results["M_CHILD"].severity == ImpactSeverity.MEDIUM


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
        assert impacted.severity == ImpactSeverity.LOW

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

def test_direct_dependent_memory_is_identified():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_DEPENDENT",
            "E_DEPENDENT",
            "src/user.py",
            symbol="UserService.authenticate",
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        dependent = make_entity(
            "E_USER",
            "UserService.authenticate",
            "src/user.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, dependent],
            [
                make_relationship(
                    "E_USER",
                    "E_AUTH",
                    RelationshipType.CALLS,
                )
            ],
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        assert len(report.impacted) == 1
        impacted = report.impacted[0]

        assert impacted.memory_id == "M_DEPENDENT"
        assert impacted.is_indirect is True
        assert impacted.severity == ImpactSeverity.LOW
        assert any(
            reason.kind == MatchKind.INDIRECT
            for reason in impacted.reasons
        )

def test_transitive_dependent_memories_are_identified():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_DIRECT",
            "E_DIRECT",
            "src/user.py",
            symbol="UserService.authenticate",
        )

        add_memory(
            repository,
            "M_TRANSITIVE",
            "E_TRANSITIVE",
            "src/api.py",
            symbol="APIService.login",
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        direct = make_entity(
            "E_USER",
            "UserService.authenticate",
            "src/user.py",
            EntityType.METHOD,
        )

        transitive = make_entity(
            "E_API",
            "APIService.login",
            "src/api.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, direct, transitive],
            [
                make_relationship(
                    "E_USER",
                    "E_AUTH",
                    RelationshipType.CALLS,
                ),
                make_relationship(
                    "E_API",
                    "E_USER",
                    RelationshipType.CALLS,
                ),
            ],
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        results = {
            item.memory_id: item
            for item in report.impacted
        }

        assert set(results) == {
            "M_DIRECT",
            "M_TRANSITIVE",
        }

        assert results["M_DIRECT"].is_indirect is True
        assert results["M_TRANSITIVE"].is_indirect is True

def test_unrelated_entity_memory_is_not_impacted():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_UNRELATED",
            "E_UNRELATED",
            "src/payment.py",
            symbol="PaymentService.process",
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        unrelated = make_entity(
            "E_PAYMENT",
            "PaymentService.process",
            "src/payment.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, unrelated],
            [],
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        assert report.impacted == []
        assert report.events_without_matches == 1

def test_direct_and_indirect_matches_are_deduplicated():
    with MemoryRepository(":memory:") as repository:
        repository.create_evidence(
            Evidence(
                id="E_DIRECT",
                kind=EvidenceKind.CODE,
                file_path="src/auth.py",
                symbol="AuthService.login",
                description="Direct code evidence",
            )
        )

        repository.create_evidence(
            Evidence(
                id="E_INDIRECT",
                kind=EvidenceKind.CODE,
                file_path="src/user.py",
                symbol="UserService.authenticate",
                description="Indirect code evidence",
            )
        )

        repository.create_memory(
            Memory(
                id="M_SHARED",
                type=MemoryType.FACT,
                content="Shared memory",
                importance=0.8,
                status=MemoryStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                evidence=["E_DIRECT", "E_INDIRECT"],
            )
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        dependent = make_entity(
            "E_USER",
            "UserService.authenticate",
            "src/user.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, dependent],
            [
                make_relationship(
                    "E_USER",
                    "E_AUTH",
                    RelationshipType.CALLS,
                )
            ],
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        assert len(report.impacted) == 1

        impacted = report.impacted[0]

        assert impacted.memory_id == "M_SHARED"
        assert impacted.is_indirect is False

        assert any(
            reason.kind == MatchKind.SYMBOL
            for reason in impacted.reasons
        )

        assert any(
            reason.kind == MatchKind.INDIRECT
            for reason in impacted.reasons
        )

def test_contains_relationship_does_not_create_indirect_impact():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_CONTAINED",
            "E_CONTAINED",
            "src/user.py",
            symbol="UserService.authenticate",
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        dependent = make_entity(
            "E_USER",
            "UserService.authenticate",
            "src/user.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, dependent],
            [
                make_relationship(
                    "E_USER",
                    "E_AUTH",
                    RelationshipType.CONTAINS,
                )
            ],
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        assert report.impacted == []

def test_analyzer_works_without_dependency_graph():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_DIRECT",
            "E_DIRECT",
            "src/auth.py",
            symbol="AuthService.login",
        )

        event = make_event(
            file="src/auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        analyzer = ChangeImpactAnalyzer(
            repository,
            dependency_graph=None,
        )

        report = analyzer.analyze(event)

        assert len(report.impacted) == 1
        assert report.impacted[0].memory_id == "M_DIRECT"
        assert report.impacted[0].is_indirect is False
        assert all(
            reason.kind != MatchKind.INDIRECT
            for reason in report.impacted[0].reasons
        )


def test_deleted_file_returns_critical_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(repository, "M1", "E1", "src/auth.py")

        event = make_event(change=ChangeKind.DELETED)

        report = ChangeImpactAnalyzer(repository).analyze(event)

        assert report.impacted[0].severity == ImpactSeverity.CRITICAL


def test_deleted_symbol_returns_critical_severity():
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
                    change=SymbolChangeKind.DELETED,
                )
            ]
        )

        report = ChangeImpactAnalyzer(repository).analyze(event)

        assert report.impacted[0].severity == ImpactSeverity.CRITICAL


def test_modified_file_with_symbols_returns_low_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(repository, "M1", "E1", "src/auth.py")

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

        assert report.impacted[0].severity == ImpactSeverity.LOW


def test_modified_file_without_symbols_returns_medium_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(repository, "M1", "E1", "src/auth.py")

        report = ChangeImpactAnalyzer(repository).analyze(
            make_event()
        )

        assert report.impacted[0].severity == ImpactSeverity.MEDIUM


def test_entity_only_match_returns_low_severity():
    with MemoryRepository(":memory:") as repository:
        add_entity_memory(
            repository,
            "M_ENTITY",
            "AuthService.login",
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
        assert report.impacted[0].severity == ImpactSeverity.LOW
        assert any(
            reason.kind == MatchKind.ENTITY
            and reason.evidence_id is None
            for reason in report.impacted[0].reasons
        )


def test_high_importance_memory_gets_one_level_increase():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_IMPORTANT",
            "E_IMPORTANT",
            "src/auth.py",
            importance=0.9,
        )

        report = ChangeImpactAnalyzer(repository).analyze(
            make_event()
        )

        # Base severity MEDIUM becomes HIGH.
        assert report.impacted[0].severity == ImpactSeverity.HIGH


def test_high_importance_critical_memory_remains_critical():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_IMPORTANT",
            "E_IMPORTANT",
            "src/auth.py",
            importance=0.9,
        )

        report = ChangeImpactAnalyzer(repository).analyze(
            make_event(change=ChangeKind.DELETED)
        )

        assert report.impacted[0].severity == ImpactSeverity.CRITICAL


def test_cosmetic_change_returns_info_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_IMPORTANT",
            "E_IMPORTANT",
            "src/auth.py",
            importance=0.9,
        )

        event = make_event().model_copy(
            update={"is_cosmetic": True}
        )

        report = ChangeImpactAnalyzer(repository).analyze(event)

        assert report.impacted[0].severity == ImpactSeverity.INFO


def test_strongest_match_reason_wins():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_SHARED",
            "E_SHARED",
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

        report = ChangeImpactAnalyzer(repository).analyze(event)

        # Exact symbol HIGH is stronger than file LOW.
        assert report.impacted[0].severity == ImpactSeverity.HIGH


def test_renamed_indirect_match_returns_info_severity():
    with MemoryRepository(":memory:") as repository:
        add_memory(
            repository,
            "M_DEPENDENT",
            "E_DEPENDENT",
            "src/user.py",
            symbol="UserService.authenticate",
        )

        changed = make_entity(
            "E_AUTH",
            "AuthService.login",
            "src/auth.py",
            EntityType.METHOD,
        )

        dependent = make_entity(
            "E_USER",
            "UserService.authenticate",
            "src/user.py",
            EntityType.METHOD,
        )

        graph = DependencyGraph(
            [changed, dependent],
            [
                make_relationship(
                    "E_USER",
                    "E_AUTH",
                    RelationshipType.CALLS,
                )
            ],
        )

        event = make_event(
            change=ChangeKind.RENAMED,
            old_path="src/old_auth.py",
            symbols=[
                SymbolChange(
                    qualified_name="AuthService.login",
                    symbol_kind=EntityType.METHOD,
                    change=SymbolChangeKind.MODIFIED,
                )
            ],
        )

        report = ChangeImpactAnalyzer(
            repository,
            dependency_graph=graph,
        ).analyze(event)

        assert len(report.impacted) == 1
        assert report.impacted[0].severity == ImpactSeverity.INFO


def test_analyzer_does_not_repoint_evidence_during_rename(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        now = datetime.now(timezone.utc)

        memory = Memory(
            id="M_RENAME",
            type=MemoryType.FACT,
            content="Authentication is handled by auth.py",
            status=MemoryStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        repository.create_memory(memory)

        evidence = Evidence(
            id="E_RENAME",
            kind=EvidenceKind.CODE,
            file_path="src/auth.py",
            description="Authentication implementation",
        )
        repository.create_evidence(evidence)

        before = repository._connection.execute(
            "SELECT id, file_path FROM evidence ORDER BY id"
        ).fetchall()

        event = make_event(
            file="src/security.py",
            change=ChangeKind.RENAMED,
            old_path="src/auth.py",
        )

        analyzer = ChangeImpactAnalyzer(repository)
        analyzer.analyze(event)

        after = repository._connection.execute(
            "SELECT id, file_path FROM evidence ORDER BY id"
        ).fetchall()

        assert [tuple(row) for row in before] == [
            tuple(row) for row in after
        ]