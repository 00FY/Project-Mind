from datetime import datetime, timezone
import sqlite3

import pytest

from projectmind.memory.evidence import Evidence, EvidenceKind
from projectmind.memory.enums import MemoryOrigin, MemoryStatus, MemoryType
from projectmind.memory.models import Memory
from projectmind.memory.repository import (
    CURRENT_SCHEMA_VERSION,
    MemoryRepository,
)


def make_evidence(evidence_id="E001"):
    return Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path="memory/repository.py",
        symbol="MemoryRepository",
        commit="abc123",
        line_start=10,
        line_end=20,
        description="Repository implementation evidence.",
    )


def make_memory(
    memory_id="M001",
    *,
    evidence=None,
    importance=0.5,
    subject=None,
    value=None,
    origin=None,
    invalidated_at=None,
):
    now = datetime.now(timezone.utc)

    return Memory(
        id=memory_id,
        type=MemoryType.FACT,
        content="The project uses PostgreSQL.",
        subject=subject,
        value=value,
        origin=origin,
        importance=importance,
        confidence=0.9,
        status=MemoryStatus.ACTIVE,
        created_at=now,
        updated_at=now,
        invalidated_at=invalidated_at,
        evidence=evidence or [],
    )


def test_schema_version_is_current(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

    assert version == CURRENT_SCHEMA_VERSION


def test_memories_table_contains_new_columns(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        rows = repository._connection.execute(
            "PRAGMA table_info(memories)"
        ).fetchall()

    columns = {row["name"] for row in rows}

    assert {
        "subject",
        "value",
        "origin",
        "invalidated_at",
    }.issubset(columns)


def test_structured_fields_round_trip_on_create(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(make_evidence())

        memory = make_memory(
            subject="database",
            value="PostgreSQL",
            origin=MemoryOrigin.USER,
            importance=0.9,
            evidence=["E001"],
        )

        repository.create_memory(memory)

        loaded = repository.get_memory("M001")

    assert loaded.subject == "database"
    assert loaded.value == "PostgreSQL"
    assert loaded.origin == MemoryOrigin.USER


def test_invalidated_at_round_trip_on_create(tmp_path):
    db_path = tmp_path / "projectmind.db"

    invalidated_at = datetime(
        2026,
        9,
        21,
        15,
        30,
        tzinfo=timezone.utc,
    )

    with MemoryRepository(db_path) as repository:
        repository.create_memory(
            make_memory(
                invalidated_at=invalidated_at,
            )
        )

        loaded = repository.get_memory("M001")

    assert loaded.invalidated_at == invalidated_at


def test_structured_fields_round_trip_on_update(tmp_path):
    db_path = tmp_path / "projectmind.db"

    memory = make_memory()

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)

        updated = memory.model_copy(
            update={
                "subject": "database",
                "value": "PostgreSQL",
                "origin": MemoryOrigin.LLM,
            }
        )

        repository.update_memory(updated)

        loaded = repository.get_memory("M001")

    assert loaded.subject == "database"
    assert loaded.value == "PostgreSQL"
    assert loaded.origin == MemoryOrigin.LLM


def test_invalidated_at_round_trip_on_update(tmp_path):
    db_path = tmp_path / "projectmind.db"

    invalidated_at = datetime(
        2026,
        9,
        22,
        10,
        0,
        tzinfo=timezone.utc,
    )

    memory = make_memory()

    with MemoryRepository(db_path) as repository:
        repository.create_memory(memory)

        updated = memory.model_copy(
            update={
                "invalidated_at": invalidated_at,
                "status": MemoryStatus.CONTRADICTED,
            }
        )

        repository.update_memory(updated)

        loaded = repository.get_memory("M001")

    assert loaded.invalidated_at == invalidated_at
    assert loaded.status == MemoryStatus.CONTRADICTED


def test_evidence_cannot_be_deleted_while_referenced(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(
            make_evidence()
        )

        repository.create_memory(
            make_memory(
                importance=0.9,
                evidence=["E001"],
            )
        )

        with pytest.raises(
            ValueError,
            match="still linked",
        ):
            repository.delete_evidence("E001")


def test_evidence_can_be_deleted_after_memory_is_deleted(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(
            make_evidence()
        )

        repository.create_memory(
            make_memory(
                importance=0.9,
                evidence=["E001"],
            )
        )

        repository.delete_memory("M001")
        repository.delete_evidence("E001")

        with pytest.raises(KeyError):
            repository.get_evidence("E001")


def create_v2_database(db_path):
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

        CREATE TABLE memory_entities (
            memory_id TEXT NOT NULL,
            entity TEXT NOT NULL,

            PRIMARY KEY (memory_id, entity),

            FOREIGN KEY (memory_id)
                REFERENCES memories(id)
                ON DELETE CASCADE
        );

        CREATE TABLE project_constitution (
            version INTEGER PRIMARY KEY,
            goal TEXT NOT NULL,
            requirements TEXT NOT NULL,
            architecture TEXT NOT NULL,
            constraints TEXT NOT NULL,
            decisions TEXT NOT NULL,
            non_goals TEXT NOT NULL,
            created_at TEXT NOT NULL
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
            'M_V2',
            'FACT',
            'Legacy PostgreSQL memory',
            0.5,
            0.9,
            'ACTIVE',
            '2026-09-01T00:00:00+00:00',
            '2026-09-01T00:00:00+00:00',
            NULL,
            NULL,
            NULL,
            NULL,
            '["database", "PostgreSQL"]'
        );
        """
    )

    connection.execute(
        "PRAGMA user_version = 2"
    )

    connection.commit()
    connection.close()


def test_v2_to_v3_migration(tmp_path):
    db_path = tmp_path / "v2.db"

    create_v2_database(db_path)

    with MemoryRepository(db_path) as repository:
        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        columns = {
            row["name"]
            for row in repository._connection.execute(
                "PRAGMA table_info(memories)"
            ).fetchall()
        }

        memory = repository.get_memory("M_V2")

    assert version == CURRENT_SCHEMA_VERSION

    assert {
        "subject",
        "value",
        "origin",
        "invalidated_at",
    }.issubset(columns)

    assert memory.subject is None
    assert memory.value is None
    assert memory.origin is None
    assert memory.invalidated_at is None

    assert memory.content == "Legacy PostgreSQL memory"



def test_v3_to_v4_migration(tmp_path):
    db_path = tmp_path / "v3.db"

    # Create the existing v2 database fixture.
    create_v2_database(db_path)

    # Upgrade the fixture to schema v3.
    connection = sqlite3.connect(db_path)

    connection.execute(
        "ALTER TABLE memories ADD COLUMN subject TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN value TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN origin TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN invalidated_at TEXT"
    )

    connection.execute("PRAGMA user_version = 3")
    connection.commit()
    connection.close()

    # Opening the repository should automatically migrate v3 to v4.
    with MemoryRepository(db_path) as repository:
        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        columns = {
            row["name"]
            for row in repository._connection.execute(
                "PRAGMA table_info(memories)"
            ).fetchall()
        }

        memory = repository.get_memory("M_V2")

    assert version == CURRENT_SCHEMA_VERSION
    assert "superseded_by" in columns
    assert memory.content == "Legacy PostgreSQL memory"
    assert memory.related_entities == []
    assert memory.superseded_by is None


def test_v4_migration_creates_indexes_and_preserves_evidence(
    tmp_path,
):
    db_path = tmp_path / "v4.db"

    # Start with the existing v2 database fixture.
    create_v2_database(db_path)

    # Convert the fixture into a genuine schema-v4 database.
    connection = sqlite3.connect(db_path)

    connection.execute(
        "ALTER TABLE memories ADD COLUMN subject TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN value TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN origin TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN invalidated_at TEXT"
    )
    connection.execute(
        "ALTER TABLE memories ADD COLUMN superseded_by TEXT"
    )

    # Insert evidence and its existing memory relationship.
    connection.execute(
        """
        INSERT INTO evidence (
            id,
            kind,
            file_path,
            symbol,
            "commit",
            line_start,
            line_end,
            description
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "E_V4",
            "CODE",
            "src/auth.py",
            "AuthService.login",
            "commit-v4",
            10,
            20,
            "Existing v4 evidence record.",
        ),
    )

    connection.execute(
        """
        INSERT INTO memory_evidence (
            memory_id,
            evidence_id
        )
        VALUES (?, ?)
        """,
        ("M_V2", "E_V4"),
    )

    connection.execute("PRAGMA user_version = 4")

    connection.commit()
    connection.close()

    # Opening the repository should run only v4 -> v5.
    with MemoryRepository(db_path) as repository:
        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        index_rows = repository._connection.execute(
            "PRAGMA index_list(evidence)"
        ).fetchall()

        index_names = {
            row["name"]
            for row in index_rows
        }

        evidence = repository._connection.execute(
            """
            SELECT
                id,
                kind,
                file_path,
                symbol,
                "commit",
                line_start,
                line_end,
                description
            FROM evidence
            WHERE id = ?
            """,
            ("E_V4",),
        ).fetchone()

        relationship = repository._connection.execute(
            """
            SELECT memory_id, evidence_id
            FROM memory_evidence
            WHERE memory_id = ?
            AND evidence_id = ?
            """,
            ("M_V2", "E_V4"),
        ).fetchone()

    assert version == CURRENT_SCHEMA_VERSION

    assert {
        "idx_evidence_file_path",
        "idx_evidence_symbol",
    }.issubset(index_names)

    assert evidence is not None
    assert evidence["id"] == "E_V4"
    assert evidence["file_path"] == "src/auth.py"
    assert evidence["symbol"] == "AuthService.login"
    assert evidence["commit"] == "commit-v4"
    assert evidence["line_start"] == 10
    assert evidence["line_end"] == 20
    assert evidence["description"] == "Existing v4 evidence record."

    assert relationship is not None
    assert relationship["memory_id"] == "M_V2"
    assert relationship["evidence_id"] == "E_V4"