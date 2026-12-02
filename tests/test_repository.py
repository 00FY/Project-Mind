import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from projectmind.memory.constitution import ProjectConstitution
from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.models import Memory, utc_now
from projectmind.memory.repository import (
    CURRENT_SCHEMA_VERSION,
    MemoryRepository,
)

from projectmind.memory.evidence import Evidence, EvidenceKind


@pytest.fixture
def repository(tmp_path: Path):
    db_path = tmp_path / "test_projectmind.db"

    repo = MemoryRepository(db_path)

    yield repo

    repo.close()


def make_memory(
    memory_id: str,
    entities: list[str] | None = None,
    content: str = "Test memory",
    status: MemoryStatus = MemoryStatus.ACTIVE,
    evidence: list[str] | None = None,
) -> Memory:
    now = utc_now()

    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=content,
        importance=0.5,
        confidence=0.9,
        status=status,
        created_at=now,
        updated_at=now,
        related_entities=entities or [],
        evidence=evidence or [],
    )

def add_evidenced_memory(
    repository,
    memory_id: str,
    evidence_id: str,
    file_path: str,
    symbol: str | None = None,
    entities: list[str] | None = None,
    status: MemoryStatus = MemoryStatus.ACTIVE,
):
    evidence = Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path=file_path,
        symbol=symbol,
        description=f"Evidence for {memory_id}",
    )

    repository.create_evidence(evidence)

    memory = make_memory(
        memory_id,
        entities=entities,
        status=status,
        evidence=[evidence_id],
    )

    repository.create_memory(memory)

# ============================================================
# SCHEMA
# ============================================================


def test_database_schema_version_is_current(repository):
    version = repository._connection.execute(
        "PRAGMA user_version"
    ).fetchone()[0]

    assert version == CURRENT_SCHEMA_VERSION


def test_schema_contains_memory_entities(repository):
    row = repository._connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name = 'memory_entities'
        """
    ).fetchone()

    assert row is not None


def test_schema_contains_project_constitution(repository):
    row = repository._connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name = 'project_constitution'
        """
    ).fetchone()

    assert row is not None


# DEFECT 9 â€” MEMORY ENTITIES

def test_create_memory_persists_entities(repository):
    memory = make_memory(
        "memory-1",
        ["MongoDB", "SQLite"],
    )

    repository.create_memory(memory)

    rows = repository._connection.execute(
        """
        SELECT memory_id, entity
        FROM memory_entities
        WHERE memory_id = ?
        ORDER BY entity
        """,
        ("memory-1",),
    ).fetchall()

    assert [
        (row["memory_id"], row["entity"])
        for row in rows
    ] == [
        ("memory-1", "MongoDB"),
        ("memory-1", "SQLite"),
    ]


def test_get_memory_returns_entities(repository):
    memory = make_memory(
        "memory-1",
        ["MongoDB", "SQLite"],
    )

    repository.create_memory(memory)

    loaded = repository.get_memory("memory-1")

    assert loaded.related_entities == [
        "MongoDB",
        "SQLite",
    ]


def test_duplicate_entities_are_deduplicated(repository):
    memory = make_memory(
        "memory-1",
        [
            "MongoDB",
            "SQLite",
            "MongoDB",
            "SQLite",
        ],
    )

    repository.create_memory(memory)

    rows = repository._connection.execute(
        """
        SELECT entity
        FROM memory_entities
        WHERE memory_id = ?
        ORDER BY entity
        """,
        ("memory-1",),
    ).fetchall()

    assert [
        row["entity"]
        for row in rows
    ] == [
        "MongoDB",
        "SQLite",
    ]


def test_empty_entities_are_not_stored(repository):
    memory = make_memory(
        "memory-1",
        [],
    )

    repository.create_memory(memory)

    count = repository._connection.execute(
        """
        SELECT COUNT(*)
        FROM memory_entities
        WHERE memory_id = ?
        """,
        ("memory-1",),
    ).fetchone()[0]

    assert count == 0


def test_update_memory_replaces_entities(repository):
    memory = make_memory(
        "memory-1",
        ["MongoDB", "SQLite"],
    )

    repository.create_memory(memory)

    updated = memory.model_copy(
        update={
            "related_entities": [
                "PostgreSQL",
                "Redis",
            ],
            "updated_at": utc_now(),
        }
    )

    repository.update_memory(updated)

    loaded = repository.get_memory("memory-1")

    assert loaded.related_entities == [
        "PostgreSQL",
        "Redis",
    ]


def test_list_memories_by_entity(repository):
    repository.create_memory(
        make_memory(
            "memory-1",
            ["MongoDB", "SQLite"],
        )
    )

    repository.create_memory(
        make_memory(
            "memory-2",
            ["MongoDB"],
        )
    )

    repository.create_memory(
        make_memory(
            "memory-3",
            ["PostgreSQL"],
        )
    )

    memories = repository.list_memories_by_entity(
        "MongoDB"
    )

    assert [
        memory.id
        for memory in memories
    ] == [
        "memory-1",
        "memory-2",
    ]


def test_delete_memory_cascades_entities(repository):
    repository.create_memory(
        make_memory(
            "memory-1",
            ["MongoDB", "SQLite"],
        )
    )

    repository.delete_memory("memory-1")

    count = repository._connection.execute(
        """
        SELECT COUNT(*)
        FROM memory_entities
        WHERE memory_id = ?
        """,
        ("memory-1",),
    ).fetchone()[0]

    assert count == 0


def test_entity_index_exists(repository):
    rows = repository._connection.execute(
        """
        PRAGMA index_list(memory_entities)
        """
    ).fetchall()

    index_names = {
        row["name"]
        for row in rows
    }

    assert "idx_memory_entities_entity" in index_names

# DEFECT 9 â€” V1 â†’ V2 MIGRATION

def test_v1_to_v3_migration_backfills_entities(tmp_path):
    db_path = tmp_path / "legacy.db"

    connection = sqlite3.connect(db_path)

    connection.executescript(
        """
        CREATE TABLE memories (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            content TEXT NOT NULL,
            importance REAL NOT NULL,
            confidence REAL NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_verified_at TEXT,
            observed_at_commit TEXT,
            valid_from TEXT,
            valid_until TEXT,
            related_entities TEXT NOT NULL
        );

        CREATE TABLE evidence (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            file_path TEXT,
            symbol TEXT,
            "commit" TEXT,
            line_start INTEGER,
            line_end INTEGER,
            description TEXT
        );

        CREATE TABLE memory_evidence (
            memory_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,

            PRIMARY KEY (memory_id, evidence_id),

            FOREIGN KEY (memory_id)
                REFERENCES memories(id)
                ON DELETE CASCADE,

            FOREIGN KEY (evidence_id)
                REFERENCES evidence(id)
                ON DELETE RESTRICT
        );

        CREATE TABLE memory_transitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_id TEXT NOT NULL,
            old_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            reason TEXT NOT NULL,
            changed_at TEXT NOT NULL,

            FOREIGN KEY (memory_id)
                REFERENCES memories(id)
                ON DELETE CASCADE
        );

        INSERT INTO memories (
            id,
            type,
            content,
            importance,
            confidence,
            status,
            created_at,
            updated_at,
            last_verified_at,
            observed_at_commit,
            valid_from,
            valid_until,
            related_entities
        )
        VALUES (
            'memory-1',
            'FACT',
            'Legacy memory',
            0.5,
            0.9,
            'ACTIVE',
            '2026-01-01T00:00:00+00:00',
            '2026-01-01T00:00:00+00:00',
            NULL,
            NULL,
            NULL,
            NULL,
            '["MongoDB", "SQLite"]'
        );

        PRAGMA user_version = 1;
        """
    )

    connection.close()

    with MemoryRepository(db_path) as repository:
        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        assert version == CURRENT_SCHEMA_VERSION

        memory = repository.get_memory("memory-1")

        assert memory.related_entities == [
            "MongoDB",
            "SQLite",
        ]

# DEFECT 10 â€” CONSTITUTION

def make_constitution(
    goal: str = "Build ProjectMind",
) -> ProjectConstitution:
    return ProjectConstitution(
        goal=goal,
        requirements=[
            "Persistent memory",
            "Evidence tracking",
        ],
        architecture=[
            "Memory Manager",
            "SQLite Repository",
        ],
        constraints=[
            "Use SQLite for Milestone 1",
        ],
        decisions=[
            "Use Pydantic models",
        ],
        non_goals=[
            "Full graph database",
        ],
    )


def test_save_constitution_returns_version_1(repository):
    constitution = make_constitution()

    version = repository.save_constitution(
        constitution
    )

    assert version == 1


def test_save_constitution_creates_incrementing_versions(
    repository,
):
    version_1 = repository.save_constitution(
        make_constitution("Goal 1")
    )

    version_2 = repository.save_constitution(
        make_constitution("Goal 2")
    )

    version_3 = repository.save_constitution(
        make_constitution("Goal 3")
    )

    assert version_1 == 1
    assert version_2 == 2
    assert version_3 == 3


def test_get_latest_constitution(repository):
    constitution_1 = make_constitution(
        "Goal 1"
    )

    constitution_2 = make_constitution(
        "Goal 2"
    )

    repository.save_constitution(
        constitution_1
    )

    repository.save_constitution(
        constitution_2
    )

    latest = repository.get_constitution()

    assert latest == constitution_2


def test_get_specific_constitution_version(repository):
    constitution_1 = make_constitution(
        "Goal 1"
    )

    constitution_2 = make_constitution(
        "Goal 2"
    )

    repository.save_constitution(
        constitution_1
    )

    repository.save_constitution(
        constitution_2
    )

    version_1 = repository.get_constitution(1)
    version_2 = repository.get_constitution(2)

    assert version_1 == constitution_1
    assert version_2 == constitution_2


def test_constitution_history_is_append_only(repository):
    constitution_1 = make_constitution(
        "Original goal"
    )

    constitution_2 = make_constitution(
        "Updated goal"
    )

    repository.save_constitution(
        constitution_1
    )

    repository.save_constitution(
        constitution_2
    )

    stored_version_1 = repository.get_constitution(1)

    assert stored_version_1.goal == "Original goal"


def test_constitution_all_fields_round_trip(repository):
    constitution = ProjectConstitution(
        goal="Build ProjectMind",
        requirements=[
            "Requirement A",
            "Requirement B",
        ],
        architecture=[
            "Component A",
            "Component B",
        ],
        constraints=[
            "Constraint A",
        ],
        decisions=[
            "Decision A",
        ],
        non_goals=[
            "Non-goal A",
        ],
    )

    version = repository.save_constitution(
        constitution
    )

    loaded = repository.get_constitution(version)

    assert loaded == constitution


def test_get_constitution_missing_version_raises(
    repository,
):
    with pytest.raises(KeyError):
        repository.get_constitution(999)


def test_constitution_is_persisted_across_repository_instances(
    tmp_path,
):
    db_path = tmp_path / "constitution.db"

    constitution = make_constitution(
        "Persistent goal"
    )

    with MemoryRepository(db_path) as repository:
        repository.save_constitution(
            constitution
        )

    with MemoryRepository(db_path) as repository:
        loaded = repository.get_constitution()

        assert loaded == constitution


def make_temporal_memory(
    memory_id: str,
    subject: str,
    value: str,
    valid_from: datetime,
    valid_until: datetime | None = None,
    status: MemoryStatus = MemoryStatus.ACTIVE,
) -> Memory:
    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content=f"{subject} = {value}",
        subject=subject,
        value=value,
        importance=0.5,
        confidence=0.9,
        status=status,
        created_at=valid_from,
        updated_at=valid_from,
        valid_from=valid_from,
        valid_until=valid_until,
    )


def test_get_current_returns_active_memory(tmp_path):
    repository = MemoryRepository(tmp_path / "memory.db")

    start = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    memory = make_temporal_memory(
        "db-mongo",
        "database",
        "MongoDB",
        start,
    )

    repository.create_memory(memory)

    current = repository.get_current("database")

    assert current is not None
    assert current.id == "db-mongo"
    assert current.value == "MongoDB"


def test_get_current_ignores_historical_memory(tmp_path):
    repository = MemoryRepository(tmp_path / "memory.db")

    start = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    historical = make_temporal_memory(
        "db-mongo",
        "database",
        "MongoDB",
        start,
        valid_until=start + timedelta(days=30),
        status=MemoryStatus.HISTORICAL,
    )

    current = make_temporal_memory(
        "db-postgres",
        "database",
        "PostgreSQL",
        start + timedelta(days=30),
    )

    repository.create_memory(historical)
    repository.create_memory(current)

    result = repository.get_current("database")

    assert result is not None
    assert result.id == "db-postgres"
    assert result.value == "PostgreSQL"


def test_get_as_of_returns_memory_valid_at_timestamp(tmp_path):
    repository = MemoryRepository(tmp_path / "memory.db")

    mongo_start = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    postgres_start = datetime(
        2026, 3, 1, tzinfo=timezone.utc
    )

    mongo = make_temporal_memory(
        "db-mongo",
        "database",
        "MongoDB",
        mongo_start,
        valid_until=postgres_start,
        status=MemoryStatus.HISTORICAL,
    )

    postgres = make_temporal_memory(
        "db-postgres",
        "database",
        "PostgreSQL",
        postgres_start,
    )

    repository.create_memory(mongo)
    repository.create_memory(postgres)

    result = repository.get_as_of(
        "database",
        datetime(
            2026, 2, 1,
            tzinfo=timezone.utc,
        ),
    )

    assert result is not None
    assert result.id == "db-mongo"
    assert result.value == "MongoDB"


def test_get_as_of_excludes_memory_at_valid_until(tmp_path):
    repository = MemoryRepository(tmp_path / "memory.db")

    mongo_start = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    postgres_start = datetime(
        2026, 3, 1, tzinfo=timezone.utc
    )

    mongo = make_temporal_memory(
        "db-mongo",
        "database",
        "MongoDB",
        mongo_start,
        valid_until=postgres_start,
        status=MemoryStatus.HISTORICAL,
    )

    postgres = make_temporal_memory(
        "db-postgres",
        "database",
        "PostgreSQL",
        postgres_start,
    )

    repository.create_memory(mongo)
    repository.create_memory(postgres)

    result = repository.get_as_of(
        "database",
        postgres_start,
    )

    assert result is not None
    assert result.id == "db-postgres"


def test_get_history_returns_all_memories_in_temporal_order(
    tmp_path,
):
    repository = MemoryRepository(tmp_path / "memory.db")

    first = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    second = datetime(
        2026, 3, 1, tzinfo=timezone.utc
    )

    third = datetime(
        2026, 5, 1, tzinfo=timezone.utc
    )

    memories = [
        make_temporal_memory(
            "db-postgres",
            "database",
            "PostgreSQL",
            second,
            status=MemoryStatus.HISTORICAL,
        ),
        make_temporal_memory(
            "db-mongo",
            "database",
            "MongoDB",
            first,
            valid_until=second,
            status=MemoryStatus.HISTORICAL,
        ),
        make_temporal_memory(
            "db-redis",
            "database",
            "Redis",
            third,
        ),
    ]

    for memory in memories:
        repository.create_memory(memory)

    history = repository.get_history("database")

    assert [memory.id for memory in history] == [
        "db-mongo",
        "db-postgres",
        "db-redis",
    ]


def test_temporal_queries_return_none_for_unknown_subject(
    tmp_path,
):
    repository = MemoryRepository(tmp_path / "memory.db")

    timestamp = datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )

    assert repository.get_current("unknown") is None
    assert repository.get_as_of(
        "unknown",
        timestamp,
    ) is None

    assert repository.get_history("unknown") == []


def test_get_as_of_rejects_naive_timestamp(tmp_path):
    repository = MemoryRepository(tmp_path / "memory.db")

    with pytest.raises(ValueError, match="timezone-aware"):
        repository.get_as_of(
            "database",
            datetime(2026, 1, 1),
        )


# exact file matching
def test_find_memories_by_exact_file(repository):
    add_evidenced_memory(
        repository,
        "M_EXACT",
        "E_EXACT",
        "src/auth.py",
    )

    add_evidenced_memory(
        repository,
        "M_OTHER",
        "E_OTHER",
        "src/authentication.py",
    )

    results = repository.find_memories_by_exact_file(
        "src/auth.py"
    )

    assert results == [
        ("M_EXACT", "E_EXACT", "src/auth.py")
    ]


# Directory matching and slash-boundary protection
def test_find_memories_by_directory(repository):
    add_evidenced_memory(
        repository,
        "M_PARENT",
        "E_PARENT",
        "src/auth",
    )

    add_evidenced_memory(
        repository,
        "M_ROOT",
        "E_ROOT",
        "src",
    )

    add_evidenced_memory(
        repository,
        "M_UNRELATED",
        "E_UNRELATED",
        "src/authentication",
    )

    results = repository.find_memories_by_directory(
        "src/auth/login.py"
    )

    assert {
        (memory_id, evidence_id, path)
        for memory_id, evidence_id, path in results
    } == {
        ("M_PARENT", "E_PARENT", "src/auth"),
        ("M_ROOT", "E_ROOT", "src"),
    }

# Exact, parent and child symbol matching
def test_find_memories_by_symbols(repository):
    add_evidenced_memory(
        repository,
        "M_PARENT",
        "E_PARENT",
        "src/auth.py",
        symbol="AuthService",
    )

    add_evidenced_memory(
        repository,
        "M_EXACT",
        "E_EXACT",
        "src/auth.py",
        symbol="AuthService.login",
    )

    add_evidenced_memory(
        repository,
        "M_CHILD",
        "E_CHILD",
        "src/auth.py",
        symbol="AuthService.login.validate",
    )

    add_evidenced_memory(
        repository,
        "M_UNRELATED",
        "E_UNRELATED",
        "src/auth.py",
        symbol="AuthService.logout",
    )

    results = repository.find_memories_by_symbols(
        "src/auth.py",
        ["AuthService.login"],
    )

    assert {
        (memory_id, evidence_id, symbol)
        for memory_id, evidence_id, symbol in results
    } == {
        ("M_PARENT", "E_PARENT", "AuthService"),
        ("M_EXACT", "E_EXACT", "AuthService.login"),
        (
            "M_CHILD",
            "E_CHILD",
            "AuthService.login.validate",
        ),
    }


# Ambiguous bare-symbol matching
def test_find_memories_by_ambiguous_symbols(repository):
    add_evidenced_memory(
        repository,
        "M_BARE",
        "E_BARE",
        "src/auth.py",
        symbol="login",
    )

    add_evidenced_memory(
        repository,
        "M_QUALIFIED",
        "E_QUALIFIED",
        "src/auth.py",
        symbol="AuthService.login",
    )

    results = repository.find_memories_by_ambiguous_symbols(
        "src/auth.py",
        ["AuthService.login"],
    )

    assert results == [
        ("M_BARE", "E_BARE", "login")
    ]


# Entity matching
def test_find_memories_by_entities(repository):
    repository.create_memory(
        make_memory(
            "M_POSTGRES",
            entities=["PostgreSQL", "Database"],
        )
    )

    repository.create_memory(
        make_memory(
            "M_MONGO",
            entities=["MongoDB"],
        )
    )

    results = repository.find_memories_by_entities(
        ["postgresql"]
    )

    assert results == [
        ("M_POSTGRES", None, "PostgreSQL")
    ]


# Multiple changed files
def test_find_memories_by_multiple_files(repository):
    add_evidenced_memory(
        repository,
        "M_AUTH",
        "E_AUTH",
        "src/auth.py",
    )

    add_evidenced_memory(
        repository,
        "M_USER",
        "E_USER",
        "src/user.py",
    )

    results = repository.find_memories_by_files(
        ["src/auth.py", "src/user.py"]
    )

    assert {
        (memory_id, evidence_id, path)
        for memory_id, evidence_id, path in results
    } == {
        ("M_AUTH", "E_AUTH", "src/auth.py"),
        ("M_USER", "E_USER", "src/user.py"),
    }