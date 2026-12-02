"""Tests for ProjectMind Python entity extraction."""

from projectmind.code_intelligence.entities import PythonEntityExtractor


def test_extracts_class() -> None:
    """Extractor should identify Python classes."""
    source = """class AuthService:
    pass
"""

    entities = PythonEntityExtractor().extract(
        source,
        "src/auth.py",
    )

    assert len(entities) == 1
    assert entities[0].type == "class"
    assert entities[0].name == "AuthService"
    assert entities[0].file == "src/auth.py"
    assert entities[0].line_start == 1
    assert entities[0].line_end == 2


def test_extracts_function() -> None:
    """Extractor should identify top-level functions."""
    source = """def validate_token(token):
    return True
"""

    entities = PythonEntityExtractor().extract(
        source,
        "src/auth.py",
    )

    assert len(entities) == 1
    assert entities[0].type == "function"
    assert entities[0].name == "validate_token"


def test_extracts_method() -> None:
    """Extractor should distinguish methods from top-level functions."""
    source = """class AuthService:
    def login(self):
        return True
"""

    entities = PythonEntityExtractor().extract(
        source,
        "src/auth.py",
    )

    assert len(entities) == 2

    assert entities[0].type == "class"
    assert entities[0].name == "AuthService"

    assert entities[1].type == "method"
    assert entities[1].name == "login"


def test_extracts_import() -> None:
    """Extractor should identify import statements."""
    source = """import sqlite3
from pathlib import Path
"""

    entities = PythonEntityExtractor().extract(
        source,
        "src/database.py",
    )

    assert len(entities) == 2
    assert entities[0].type == "import"
    assert entities[1].type == "import"


def test_entity_ids_are_deterministic() -> None:
    """The same source should produce the same entity IDs."""
    source = """class AuthService:
    pass
"""

    extractor = PythonEntityExtractor()

    first = extractor.extract(source, "src/auth.py")
    second = extractor.extract(source, "src/auth.py")

    assert first[0].entity_id == second[0].entity_id


def test_extracts_multiple_entity_types() -> None:
    """Extractor should identify different entity types in one file."""
    source = """import sqlite3

class UserService:
    def create_user(self):
        pass

def validate_user(user):
    return True
"""

    entities = PythonEntityExtractor().extract(
        source,
        "src/user.py",
    )

    entity_types = [(entity.type, entity.name) for entity in entities]

    assert ("import", "import sqlite3") in entity_types
    assert ("class", "UserService") in entity_types
    assert ("method", "create_user") in entity_types
    assert ("function", "validate_user") in entity_types


def test_entity_id_remains_stable_when_unrelated_code_is_added():
    extractor = PythonEntityExtractor()

    original_source = """
def login():
    return True
"""

    updated_source = """
# New unrelated comment

def login():
    return True
"""

    original = extractor.extract(original_source, "auth.py")
    updated = extractor.extract(updated_source, "auth.py")

    original_login = next(e for e in original if e.name == "login")
    updated_login = next(e for e in updated if e.name == "login")

    assert original_login.entity_id == updated_login.entity_id


def test_renaming_entity_changes_its_id():
    extractor = PythonEntityExtractor()

    original = extractor.extract(
        "def login():\n    pass\n",
        "auth.py",
    )
    renamed = extractor.extract(
        "def authenticate():\n    pass\n",
        "auth.py",
    )

    assert original[0].entity_id != renamed[0].entity_id


def test_same_method_names_in_different_classes_have_unique_ids():
    extractor = PythonEntityExtractor()

    source = """
class UserService:
    def save(self):
        pass

class AdminService:
    def save(self):
        pass
"""

    entities = extractor.extract(source, "services.py")
    methods = [e for e in entities if e.type.value == "method"]

    assert len(methods) == 2
    assert methods[0].entity_id != methods[1].entity_id
    assert {e.qualified_name for e in methods} == {
        "UserService.save",
        "AdminService.save",
    }


def test_same_function_body_produces_same_hash():
    extractor = PythonEntityExtractor()
    source = "def login():\n    return True\n"

    first = extractor.extract(source, "auth.py")
    second = extractor.extract(source, "auth.py")

    assert first[0].body_hash == second[0].body_hash


def test_modified_function_body_changes_hash():
    extractor = PythonEntityExtractor()

    original = extractor.extract(
        "def login():\n    return True\n",
        "auth.py",
    )
    modified = extractor.extract(
        "def login():\n    return False\n",
        "auth.py",
    )

    assert original[0].body_hash != modified[0].body_hash


def test_modified_function_body_preserves_entity_id():
    extractor = PythonEntityExtractor()

    original = extractor.extract(
        "def login():\n    return True\n",
        "auth.py",
    )
    modified = extractor.extract(
        "def login():\n    return False\n",
        "auth.py",
    )

    assert original[0].entity_id == modified[0].entity_id
