
import sqlite3
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from projectmind.memory.evidence import (
    Evidence,
    EvidenceKind,
    EvidenceStatus,
)
from projectmind.memory.repository import MemoryRepository


VALID_HASH = "n1:file:sha256:" + ("a" * 64)


def make_evidence(**overrides):
    data = {
        "id": "E001",
        "kind": EvidenceKind.CODE,
        "file_path": "projectmind/memory/repository.py",
        "description": "Evidence for repository implementation.",
        "status": EvidenceStatus.VALID,
        "content_hash": VALID_HASH,
        "claim_pattern": "SQLite stores project memories",
        "last_checked_at": datetime(
            2026, 12, 2, 10, 30, tzinfo=timezone.utc
        ),
    }
    data.update(overrides)
    return Evidence(**data)


def test_evidence_status_defaults_to_unverified():
    evidence = Evidence(
        id="E002",
        kind=EvidenceKind.CODE,
        description="Basic evidence.",
    )

    assert evidence.status == EvidenceStatus.UNVERIFIED


def test_valid_content_hash_is_accepted():
    evidence = make_evidence()
    assert evidence.content_hash == VALID_HASH


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "invalid",
        "n1:directory:sha256:" + ("a" * 64),
        "n1:file:md5:" + ("a" * 64),
        "n1:file:sha256:1234",
        "n1:file:sha256:" + ("g" * 64),
        "1:file:sha256:" + ("a" * 64),
    ],
)
def test_invalid_content_hash_is_rejected(invalid_hash):
    with pytest.raises(ValidationError):
        make_evidence(content_hash=invalid_hash)


def test_claim_pattern_length_is_validated():
    with pytest.raises(ValidationError):
        make_evidence(claim_pattern="")

    with pytest.raises(ValidationError):
        make_evidence(claim_pattern="x" * 201)


def test_naive_last_checked_at_is_rejected():
    with pytest.raises(ValidationError):
        make_evidence(
            last_checked_at=datetime(2026, 12, 2, 10, 30)
        )


def test_evidence_fields_persist_after_create_and_reopen(tmp_path):
    db_path = tmp_path / "projectmind.db"
    evidence = make_evidence()

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(evidence)

    with MemoryRepository(db_path) as repository:
        loaded = repository.get_evidence("E001")

        assert loaded.status == EvidenceStatus.VALID
        assert loaded.content_hash == VALID_HASH
        assert loaded.claim_pattern == evidence.claim_pattern
        assert loaded.last_checked_at == evidence.last_checked_at


def test_evidence_fields_persist_after_update(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(make_evidence())

        updated = make_evidence(
            status=EvidenceStatus.CHANGED,
            content_hash=None,
            claim_pattern="Updated claim",
            last_checked_at=datetime(
                2026, 12, 2, 12, 0, tzinfo=timezone.utc
            ),
        )

        repository.update_evidence(updated)

        loaded = repository.get_evidence("E001")

        assert loaded.status == EvidenceStatus.CHANGED
        assert loaded.content_hash is None
        assert loaded.claim_pattern == "Updated claim"
        assert loaded.last_checked_at == updated.last_checked_at


def test_list_evidence_includes_new_fields(tmp_path):
    db_path = tmp_path / "projectmind.db"

    with MemoryRepository(db_path) as repository:
        repository.create_evidence(make_evidence())

        evidence_list = repository.list_evidence()

        assert len(evidence_list) == 1
        assert evidence_list[0].status == EvidenceStatus.VALID
        assert evidence_list[0].content_hash == VALID_HASH


def test_v5_database_migrates_to_v6_without_losing_evidence(tmp_path):
    db_path = tmp_path / "projectmind.db"

    # Simulate an existing version-5 database.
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
            description TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        INSERT INTO evidence (
            id, kind, description
        )
        VALUES ('E_OLD', 'CODE', 'Existing evidence')
        """
    )
    connection.execute("PRAGMA user_version = 5")
    connection.commit()
    connection.close()

    with MemoryRepository(db_path) as repository:
        loaded = repository.get_evidence("E_OLD")

        assert loaded.id == "E_OLD"
        assert loaded.status == EvidenceStatus.UNVERIFIED
        assert loaded.content_hash is None
        assert loaded.claim_pattern is None
        assert loaded.last_checked_at is None

        version = repository._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        assert version == 6
