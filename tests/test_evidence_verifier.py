
from datetime import timezone

from projectmind.memory.code_snapshot import FakeCodeSnapshotProvider
from projectmind.memory.evidence import (
    Evidence,
    EvidenceKind,
    EvidenceStatus,
)
from projectmind.memory.evidence_hash import compute_hash
from projectmind.memory.evidence_verifier import EvidenceVerifier


def make_evidence(**overrides):
    data = {
        "id": "E001",
        "kind": EvidenceKind.CODE,
        "file_path": "src/main.py",
        "description": "Evidence from the main source file.",
    }
    data.update(overrides)
    return Evidence(**data)


def test_first_verification_establishes_baseline():
    provider = FakeCodeSnapshotProvider({
        "src/main.py": "print('hello')"
    })
    verifier = EvidenceVerifier(provider)

    result = verifier.verify(make_evidence())

    assert result.status == EvidenceStatus.VALID
    assert result.content_hash == compute_hash(
        "print('hello')",
        "file",
    )
    assert result.last_checked_at.tzinfo is not None
    assert "baseline" in result.reason.lower()


def test_matching_hash_is_valid():
    content = "print('hello')"
    evidence = make_evidence(
        content_hash=compute_hash(content, "file")
    )
    provider = FakeCodeSnapshotProvider({
        "src/main.py": content
    })

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.VALID
    assert result.content_hash == evidence.content_hash


def test_changed_content_is_detected():
    evidence = make_evidence(
        content_hash=compute_hash("print('hello')", "file")
    )
    provider = FakeCodeSnapshotProvider({
        "src/main.py": "print('updated')"
    })

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.CHANGED
    assert result.content_hash != evidence.content_hash


def test_missing_file_is_broken():
    evidence = make_evidence()
    provider = FakeCodeSnapshotProvider({})

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.BROKEN
    assert result.content_hash is None


def test_missing_claim_pattern_is_broken():
    evidence = make_evidence(
        claim_pattern="database connection"
    )
    provider = FakeCodeSnapshotProvider({
        "src/main.py": "print('hello')"
    })

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.BROKEN
    assert "claim pattern" in result.reason.lower()


def test_missing_line_range_is_broken():
    evidence = make_evidence(
        line_start=10,
        line_end=12,
    )
    provider = FakeCodeSnapshotProvider({
        "src/main.py": "print('hello')\n"
    })

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.BROKEN
    assert "line range" in result.reason.lower()


def test_line_range_hash_uses_symbol_scope():
    content = "first line\nsecond line\nthird line"
    evidence = make_evidence(
        line_start=2,
        line_end=2,
        content_hash=compute_hash("second line", "symbol"),
    )
    provider = FakeCodeSnapshotProvider({
        "src/main.py": content
    })

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.VALID
    assert result.content_hash == evidence.content_hash


def test_evidence_without_file_path_remains_unverified():
    evidence = make_evidence(file_path=None)
    provider = FakeCodeSnapshotProvider({})

    result = EvidenceVerifier(provider).verify(evidence)

    assert result.status == EvidenceStatus.UNVERIFIED
    assert result.content_hash is None
