from datetime import datetime, timezone

from projectmind.memory import evidence
import pytest

from projectmind.memory.evidence import Evidence, EvidenceKind, EvidenceStatus
from projectmind.memory.repository import MemoryRepository


def make_evidence(evidence_id: str) -> Evidence:
    return Evidence(
        id=evidence_id,
        kind=EvidenceKind.CODE,
        file_path="src/example.py",
        symbol="Example",
        description="Evidence for repository testing.",
    )


def make_timestamp() -> datetime:
    return datetime.now(timezone.utc)


def insert_memory(repository, memory_id: str) -> None:
    """Insert a minimal memory row for relationship tests."""

    timestamp = make_timestamp().isoformat()

    repository._connection.execute(
        """
        INSERT INTO memories (
            id,
            type,
            content,
            importance,
            confidence,
            status,
            created_at,
            updated_at,
            related_entities
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            memory_id,
            "FACT",
            "Test memory",
            0.8,
            1.0,
            "ACTIVE",
            timestamp,
            timestamp,
            "[]",
        ),
    )


def link_evidence(repository, memory_id: str, evidence_id: str) -> None:
    repository._connection.execute(
        """
        INSERT INTO memory_evidence (
            memory_id,
            evidence_id
        )
        VALUES (?, ?)
        """,
        (memory_id, evidence_id),
    )


def test_fresh_database_has_verification_columns(tmp_path):
    db_path = tmp_path / "fresh.db"

    with MemoryRepository(db_path) as repository:
        columns = {
            row["name"]
            for row in repository._connection.execute(
                "PRAGMA table_info(evidence)"
            ).fetchall()
        }

        assert {
            "status",
            "content_hash",
            "claim_pattern",
            "last_checked_at",
        }.issubset(columns)

        assert repository._get_schema_version() == 6


def test_v5_database_migrates_to_v6(tmp_path):
    db_path = tmp_path / "old.db"

    import sqlite3

    connection = sqlite3.connect(db_path)

    connection.execute(
        """
        CREATE TABLE evidence (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            file_path TEXT,
            symbol TEXT,
            "commit" TEXT,
            line_start INTEGER,
            line_end INTEGER,
            description TEXT
        )
        """
    )

    connection.execute(
        """
        INSERT INTO evidence (
            id, kind, description
        )
        VALUES ('E001', 'CODE', 'Existing evidence')
        """
    )

    connection.execute("PRAGMA user_version = 5")
    connection.commit()
    connection.close()

    with MemoryRepository(db_path) as repository:
        assert repository._get_schema_version() == 6

        evidence = repository.get_evidence("E001")

        assert evidence.status == EvidenceStatus.UNVERIFIED
        assert evidence.content_hash is None
        assert evidence.claim_pattern is None
        assert evidence.last_checked_at is None


def test_evidence_verification_fields_round_trip(tmp_path):
    db_path = tmp_path / "roundtrip.db"

    content_hash = "n1:file:sha256:" + ("a" * 64)
    timestamp = make_timestamp()

    with MemoryRepository(db_path) as repository:
        evidence = make_evidence("E001")
        evidence.status = EvidenceStatus.VALID
        evidence.content_hash = content_hash
        evidence.claim_pattern = "example"
        evidence.last_checked_at = timestamp

        repository.create_evidence(evidence)

        loaded = repository.get_evidence("E001")

        assert loaded.status == EvidenceStatus.VALID
        assert loaded.content_hash == content_hash
        assert loaded.claim_pattern == "example"
        assert loaded.last_checked_at == timestamp

        listed = repository.list_evidence()

        assert len(listed) == 1
        assert listed[0].id == "E001"
        assert listed[0].content_hash == content_hash


def test_update_verification_preserves_hash_when_none(tmp_path):
    db_path = tmp_path / "preserve.db"
    content_hash = "n1:file:sha256:" + ("b" * 64)

    with MemoryRepository(db_path) as repository:
        evidence = make_evidence("E001")
        evidence.content_hash = content_hash

        repository.create_evidence(evidence)

        repository.update_evidence_verification(
            evidence_id="E001",
            status=EvidenceStatus.VALID,
            last_checked_at=make_timestamp(),
            content_hash=None,
        )

        loaded = repository.get_evidence("E001")

        assert loaded.status == EvidenceStatus.VALID
        assert loaded.content_hash == content_hash
        assert loaded.last_checked_at is not None


def test_update_verification_rejects_missing_evidence(tmp_path):
    with MemoryRepository(tmp_path / "missing.db") as repository:
        with pytest.raises(KeyError):
            repository.update_evidence_verification(
                evidence_id="DOES_NOT_EXIST",
                status=EvidenceStatus.VALID,
                last_checked_at=make_timestamp(),
            )


def test_batch_verification_is_atomic(tmp_path):
    db_path = tmp_path / "atomic.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(make_evidence("E001"))

        with pytest.raises(KeyError):
            repository.apply_evidence_verifications(
                [
                    {
                        "evidence_id": "E001",
                        "status": EvidenceStatus.VALID,
                        "last_checked_at": make_timestamp(),
                    },
                    {
                        "evidence_id": "MISSING",
                        "status": EvidenceStatus.BROKEN,
                        "last_checked_at": make_timestamp(),
                    },
                ]
            )

        loaded = repository.get_evidence("E001")

        # The first update must also have rolled back.
        assert loaded.status == EvidenceStatus.UNVERIFIED
        assert loaded.last_checked_at is None


def test_list_evidence_for_memories_bulk_1200_ids(tmp_path):
    db_path = tmp_path / "bulk.db"

    with MemoryRepository(db_path) as repository:
        memory_ids = [
            f"M{i:04d}"
            for i in range(1200)
        ]

        with repository._connection:
            for memory_id in memory_ids:
                insert_memory(repository, memory_id)

            for index, memory_id in enumerate(memory_ids):
                evidence_id = f"E{index:04d}"

                repository.create_evidence(
                    make_evidence(evidence_id)
                )

                link_evidence(
                    repository,
                    memory_id,
                    evidence_id,
                )

        result = repository.list_evidence_for_memories(
            memory_ids
        )

        assert len(result) == 1200

        for index, memory_id in enumerate(memory_ids):
            assert len(result[memory_id]) == 1
            assert result[memory_id][0].id == f"E{index:04d}"


def test_list_evidence_for_memories_returns_empty_lists(tmp_path):
    with MemoryRepository(tmp_path / "empty.db") as repository:
        result = repository.list_evidence_for_memories(
            ["M001", "M002"]
        )

        assert result == {
            "M001": [],
            "M002": [],
        }


def test_list_evidence_for_memories_handles_empty_input(tmp_path):
    with MemoryRepository(tmp_path / "empty-input.db") as repository:
        assert repository.list_evidence_for_memories([]) == {}