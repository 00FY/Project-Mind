
import hashlib

import pytest

from projectmind.memory.evidence_hash import (
    NORMALIZATION_VERSION,
    compute_hash,
    hashes_comparable,
    normalize_text,
    parse_hash,
)


def test_normalization_version_is_one():
    assert NORMALIZATION_VERSION == 1


def test_crlf_and_lf_produce_same_hash():
    crlf = "line one\r\nline two\r\n"
    lf = "line one\nline two\n"

    assert compute_hash(crlf, "file") == compute_hash(lf, "file")


def test_cr_and_lf_produce_same_hash():
    cr = "line one\rline two\r"
    lf = "line one\nline two\n"

    assert compute_hash(cr, "file") == compute_hash(lf, "file")


def test_trailing_whitespace_does_not_change_hash():
    original = "line one\nline two"
    edited = "line one   \nline two\t"

    assert compute_hash(original, "file") == compute_hash(edited, "file")


def test_indentation_change_changes_hash():
    original = "def example():\n    return True"
    edited = "def example():\n  return True"

    assert compute_hash(original, "file") != compute_hash(edited, "file")


def test_internal_blank_lines_are_preserved():
    original = "first\n\nsecond"
    edited = "first\nsecond"

    assert compute_hash(original, "file") != compute_hash(edited, "file")


def test_leading_and_trailing_blank_lines_are_removed():
    original = "\n\nfirst\nsecond\n\n"
    normalized = "first\nsecond"

    assert normalize_text(original) == normalized


def test_leading_bom_is_removed():
    original = "\ufefffirst line\nsecond line"
    without_bom = "first line\nsecond line"

    assert normalize_text(original) == normalize_text(without_bom)
    assert compute_hash(original, "file") == compute_hash(without_bom, "file")


def test_indentation_and_tabs_are_preserved():
    text = "def example():\n\treturn True"

    assert normalize_text(text) == text


def test_comments_are_not_removed():
    original = "value = 10\n# important comment"
    edited = "value = 10"

    assert compute_hash(original, "file") != compute_hash(edited, "file")


def test_different_scopes_produce_different_hashes():
    text = "same content"

    file_hash = compute_hash(text, "file")
    symbol_hash = compute_hash(text, "symbol")

    assert file_hash != symbol_hash
    assert not hashes_comparable(file_hash, symbol_hash)


def test_hash_format_is_correct():
    result = compute_hash("hello", "file")

    expected_digest = hashlib.sha256(b"hello").hexdigest()

    assert result == f"n1:file:sha256:{expected_digest}"


def test_empty_text_has_defined_hash():
    result = compute_hash("", "file")

    expected_digest = hashlib.sha256(b"").hexdigest()

    assert result == f"n1:file:sha256:{expected_digest}"


def test_whitespace_only_text_has_same_hash_as_empty_text():
    assert compute_hash("", "file") == compute_hash("\n  \n\t\n", "file")


@pytest.mark.parametrize("scope", ["directory", "entity", "", None])
def test_invalid_scope_is_rejected(scope):
    with pytest.raises(ValueError):
        compute_hash("content", scope)


def test_parse_hash_returns_components():
    result = compute_hash("hello", "symbol")

    parsed = parse_hash(result)

    assert parsed.version == 1
    assert parsed.scope == "symbol"
    assert len(parsed.digest) == 64


def test_malformed_hash_raises_value_error():
    malformed_values = [
        "",
        "invalid",
        "n1:file:sha256:1234",
        "n1:directory:sha256:" + ("a" * 64),
        "n1:file:md5:" + ("a" * 64),
        "n1:file:sha256:" + ("g" * 64),
        "n1:file:sha256:" + ("a" * 64) + ":extra",
        "n0:file:sha256:" + ("a" * 64),
    ]

    for value in malformed_values:
        with pytest.raises(ValueError):
            parse_hash(value)


def test_unknown_version_is_not_comparable():
    valid_hash = compute_hash("hello", "file")
    unknown_version_hash = "n2:file:sha256:" + ("a" * 64)

    assert not hashes_comparable(valid_hash, unknown_version_hash)


def test_same_version_and_scope_are_comparable():
    first = compute_hash("first", "file")
    second = compute_hash("second", "file")

    assert hashes_comparable(first, second)


def test_different_versions_are_not_comparable():
    first = compute_hash("hello", "file")
    second = "n2:file:sha256:" + ("a" * 64)

    assert not hashes_comparable(first, second)


def test_malformed_hashes_are_not_comparable():
    assert not hashes_comparable("invalid", compute_hash("hello", "file"))


def test_non_string_text_is_rejected():
    with pytest.raises(TypeError):
        normalize_text(None)
