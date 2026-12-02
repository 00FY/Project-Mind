
from projectmind.code_intelligence.service import CodeIntelligenceService


def test_indexer_generates_evidence(tmp_path):
    source = tmp_path / "auth.py"
    source.write_text(
        "def login():\n"
        "    return True\n",
        encoding="utf-8",
    )

    service = CodeIntelligenceService(tmp_path)
    result = service.index_project(str(tmp_path))

    evidence = service.get_evidence()

    assert result.files_indexed == 1
    assert len(evidence) >= 2

    function_evidence = next(
        item for item in evidence
        if item.entity_id in {
            entity.entity_id
            for entity in service.entities
            if entity.name == "login"
        }
    )

    assert function_evidence.file == "auth.py"
    assert function_evidence.snippet == (
        "def login():\n"
        "    return True"
    )


def test_evidence_is_empty_before_indexing(tmp_path):
    service = CodeIntelligenceService(tmp_path)

    assert service.get_evidence() == []


def test_evidence_updates_after_reindexing(tmp_path):
    source = tmp_path / "auth.py"

    source.write_text(
        "def login():\n"
        "    return True\n",
        encoding="utf-8",
    )

    service = CodeIntelligenceService(tmp_path)
    service.index_project(str(tmp_path))

    first_evidence = service.get_evidence()

    source.write_text(
        "def login():\n"
        "    return False\n",
        encoding="utf-8",
    )

    service.index_project(str(tmp_path))

    second_evidence = service.get_evidence()

    assert first_evidence
    assert second_evidence

    first_login = next(
        item for item in first_evidence
        if "return True" in item.snippet
    )

    second_login = next(
        item for item in second_evidence
        if "return False" in item.snippet
    )

    assert first_login.body_hash != second_login.body_hash
