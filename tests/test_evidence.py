import pytest
from pydantic import ValidationError

from projectmind.memory.evidence import Evidence, EvidenceKind


def test_create_code_evidence():
    """
    A complete code evidence record should be created successfully.
    """

    evidence = Evidence(
        id="E001",
        kind=EvidenceKind.CODE,
        file_path="memory/repository.py",
        symbol="MemoryRepository",
        commit="a81f23c",
        line_start=15,
        line_end=32,
        description=(
            "SQLite connection and memory persistence implementation."
        ),
    )

    assert evidence.id == "E001"
    assert evidence.kind == EvidenceKind.CODE
    assert evidence.file_path == "memory/repository.py"
    assert evidence.symbol == "MemoryRepository"
    assert evidence.commit == "a81f23c"
    assert evidence.line_start == 15
    assert evidence.line_end == 32
    assert (
        evidence.description
        == "SQLite connection and memory persistence implementation."
    )


def test_create_document_evidence():
    """
    Documentation can provide evidence for a project memory.
    """

    evidence = Evidence(
        id="E002",
        kind=EvidenceKind.DOCUMENT,
        file_path="README.md",
        line_start=20,
        line_end=28,
        description=(
            "README documents the persistent project memory architecture."
        ),
    )

    assert evidence.id == "E002"
    assert evidence.kind == EvidenceKind.DOCUMENT
    assert evidence.file_path == "README.md"
    assert evidence.line_start == 20
    assert evidence.line_end == 28


def test_create_commit_evidence():
    """
    A Git commit can be evidence without a specific file or line range.
    """

    evidence = Evidence(
        id="E003",
        kind=EvidenceKind.COMMIT,
        commit="b72d91f",
        description=(
            "Commit introduced PostgreSQL database configuration."
        ),
    )

    assert evidence.id == "E003"
    assert evidence.kind == EvidenceKind.COMMIT
    assert evidence.commit == "b72d91f"
    assert evidence.file_path is None
    assert evidence.symbol is None
    assert evidence.line_start is None
    assert evidence.line_end is None


def test_create_test_evidence():
    """
    Automated tests can also act as evidence.
    """

    evidence = Evidence(
        id="E004",
        kind=EvidenceKind.TEST,
        file_path="tests/test_memory_crud.py",
        symbol="test_create_memory",
        commit="c91de20",
        line_start=10,
        line_end=25,
        description=(
            "Automated test confirms that a memory can be persisted."
        ),
    )

    assert evidence.id == "E004"
    assert evidence.kind == EvidenceKind.TEST
    assert evidence.file_path == "tests/test_memory_crud.py"
    assert evidence.symbol == "test_create_memory"
    assert evidence.commit == "c91de20"


def test_create_configuration_evidence():
    """
    Configuration files can provide evidence for project facts.
    """

    evidence = Evidence(
        id="E005",
        kind=EvidenceKind.CONFIGURATION,
        file_path="config/database.py",
        symbol="DATABASE_URL",
        commit="d42ab81",
        description=(
            "Database configuration identifies PostgreSQL as the "
            "project database."
        ),
    )

    assert evidence.id == "E005"
    assert evidence.kind == EvidenceKind.CONFIGURATION
    assert evidence.file_path == "config/database.py"
    assert evidence.symbol == "DATABASE_URL"


def test_optional_fields_default_to_none():
    """
    Optional provenance fields should default to None.
    """

    evidence = Evidence(
        id="E006",
        kind=EvidenceKind.DOCUMENT,
        description="Project architecture documentation.",
    )

    assert evidence.file_path is None
    assert evidence.symbol is None
    assert evidence.commit is None
    assert evidence.line_start is None
    assert evidence.line_end is None


def test_empty_id_is_rejected():
    """
    Evidence must have a non-empty identifier.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="",
            kind=EvidenceKind.CODE,
            description="Invalid evidence.",
        )


def test_empty_description_is_rejected():
    """
    Evidence must explain what the source demonstrates.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="E007",
            kind=EvidenceKind.CODE,
            description="",
        )


def test_invalid_line_start_is_rejected():
    """
    Line numbers must start at 1 or greater.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="E008",
            kind=EvidenceKind.CODE,
            line_start=0,
            description="Invalid line number.",
        )


def test_invalid_line_end_is_rejected():
    """
    Line numbers must start at 1 or greater.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="E009",
            kind=EvidenceKind.CODE,
            line_end=0,
            description="Invalid line number.",
        )


def test_invalid_line_range_is_rejected():
    """
    line_end cannot be before line_start.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="E010",
            kind=EvidenceKind.CODE,
            file_path="memory/models.py",
            line_start=50,
            line_end=20,
            description="Invalid source range.",
        )


def test_unexpected_fields_are_rejected():
    """
    Evidence should not silently accept fields that are not part
    of the defined schema.
    """

    with pytest.raises(ValidationError):
        Evidence(
            id="E011",
            kind=EvidenceKind.CODE,
            description="Evidence with an unexpected field.",
            unsupported_field="invalid",
        )
