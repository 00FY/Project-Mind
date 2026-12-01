
import pytest
from datetime import datetime, timezone
from pydantic import ValidationError

from projectmind.memory.change_event import (
    ChangeEvent,
    ChangeKind,
    SymbolChange,
    SymbolChangeKind,
    ContractDriftError,
    normalize_repo_path,
)
from projectmind.code_intelligence.models import EntityType


def valid_event_data():
    return {
        "schema_version": 1,
        "commit": "abc123",
        "base_commit": "def456",
        "committed_at": datetime(2026, 11, 30, 10, 30, tzinfo=timezone.utc),
        "file": "src/main.py",
        "change": "MODIFIED",
        "old_path": None,
        "affected_symbols": [],
        "is_cosmetic": False,
    }


def test_valid_change_event():
    event = ChangeEvent(**valid_event_data())

    assert event.commit == "abc123"
    assert event.change == ChangeKind.MODIFIED
    assert event.schema_version == 1


def test_rename_without_old_path_rejected():
    data = valid_event_data()
    data["change"] = "RENAMED"

    with pytest.raises(ValidationError):
        ChangeEvent(**data)


def test_valid_rename_accepted():
    data = valid_event_data()
    data["change"] = "RENAMED"
    data["old_path"] = "src/old.py"

    event = ChangeEvent(**data)

    assert event.old_path == "src/old.py"


def test_non_rename_with_old_path_rejected():
    data = valid_event_data()
    data["old_path"] = "src/old.py"

    with pytest.raises(ValidationError):
        ChangeEvent(**data)


def test_windows_path_normalized():
    assert normalize_repo_path(r"src\main.py") == "src/main.py"


def test_leading_dot_slash_removed():
    assert normalize_repo_path("./src/main.py") == "src/main.py"


def test_parent_directory_path_rejected():
    with pytest.raises(ValueError):
        normalize_repo_path("../x")


def test_naive_datetime_rejected():
    data = valid_event_data()
    data["committed_at"] = datetime(2026, 11, 30, 10, 30)

    with pytest.raises(ValidationError):
        ChangeEvent(**data)


def test_unknown_schema_version_raises_contract_drift():
    data = valid_event_data()
    data["schema_version"] = 2

    with pytest.raises(ContractDriftError, match="expected v1"):
        ChangeEvent.from_dict(data)


def test_extra_field_rejected():
    data = valid_event_data()
    data["unexpected_field"] = "invalid"

    with pytest.raises(ContractDriftError, match="Contract drift"):
        ChangeEvent.from_dict(data)


def test_invalid_assignment_rejected():
    event = ChangeEvent(**valid_event_data())

    with pytest.raises(ValidationError):
        event.is_cosmetic = "invalid"


def test_symbol_change_valid():
    symbol = SymbolChange(
        qualified_name="Database.connect",
        symbol_kind=EntityType.METHOD,
        change=SymbolChangeKind.MODIFIED,
        start_line=10,
        end_line=20,
    )

    assert symbol.qualified_name == "Database.connect"
    assert symbol.symbol_kind == EntityType.METHOD


def test_invalid_symbol_line_range_rejected():
    with pytest.raises(ValidationError):
        SymbolChange(
            qualified_name="Database.connect",
            symbol_kind=EntityType.METHOD,
            change=SymbolChangeKind.MODIFIED,
            start_line=20,
            end_line=10,
        )


def test_cosmetic_defaults_to_false():
    data = valid_event_data()
    del data["is_cosmetic"]

    event = ChangeEvent(**data)

    assert event.is_cosmetic is False


def test_from_dict_valid_event():
    event = ChangeEvent.from_dict(valid_event_data())

    assert event.commit == "abc123"
