
from projectmind.code_intelligence.evidence import EvidenceExtractor
from projectmind.code_intelligence.models import (
    CodeEntity,
    EntityType,
)


def make_entity(
    entity_id="entity_1",
    line_start=1,
    line_end=2,
):
    return CodeEntity(
        entity_id=entity_id,
        type=EntityType.FUNCTION,
        name="login",
        qualified_name="AuthService.login",
        body_hash="abc123",
        file="auth.py",
        line_start=line_start,
        line_end=line_end,
        language="python",
    )


def test_extracts_evidence_from_source():
    extractor = EvidenceExtractor()

    evidence = extractor.extract(
        [make_entity()],
        {"auth.py": "def login():\n    return True\n"},
    )

    assert len(evidence) == 1
    assert evidence[0].entity_id == "entity_1"
    assert evidence[0].file == "auth.py"
    assert evidence[0].line_start == 1
    assert evidence[0].line_end == 2
    assert evidence[0].snippet == "def login():\n    return True"
    assert evidence[0].body_hash == "abc123"


def test_evidence_id_is_deterministic():
    extractor = EvidenceExtractor()

    first = extractor.extract(
        [make_entity()],
        {"auth.py": "def login():\n    return True\n"},
    )

    second = extractor.extract(
        [make_entity()],
        {"auth.py": "def login():\n    return True\n"},
    )

    assert first[0].evidence_id == second[0].evidence_id


def test_missing_source_file_is_skipped():
    extractor = EvidenceExtractor()

    evidence = extractor.extract(
        [make_entity()],
        {},
    )

    assert evidence == []


def test_invalid_line_range_is_skipped():
    extractor = EvidenceExtractor()

    evidence = extractor.extract(
        [make_entity(line_start=5, line_end=6)],
        {"auth.py": "def login():\n    return True\n"},
    )

    assert evidence == []


def test_multiple_entities_generate_multiple_evidence_records():
    extractor = EvidenceExtractor()

    entities = [
        make_entity("entity_1", 1, 2),
        make_entity("entity_2", 3, 3),
    ]

    evidence = extractor.extract(
        entities,
        {
            "auth.py": (
                "def login():\n"
                "    return True\n"
                "def logout():\n"
                "    pass\n"
            )
        },
    )

    assert len(evidence) == 2
    assert evidence[0].entity_id == "entity_1"
    assert evidence[1].entity_id == "entity_2"
