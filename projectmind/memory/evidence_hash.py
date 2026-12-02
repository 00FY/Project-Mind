
"""Canonical normalization and hashing for evidence content.

This module is intentionally pure:
- No filesystem access
- No database access
- No dependency on the code intelligence index

Hash format:
    n<version>:<scope>:sha256:<hex-digest>
"""

import hashlib
import re
from typing import Literal, NamedTuple


NORMALIZATION_VERSION = 1

EvidenceScope = Literal["file", "symbol"]

_HASH_PATTERN = re.compile(
    r"^n(?P<version>[1-9][0-9]*):"
    r"(?P<scope>file|symbol):"
    r"sha256:"
    r"(?P<digest>[0-9a-f]{64})$"
)


class ParsedHash(NamedTuple):
    """Parsed components of a versioned evidence hash."""

    version: int
    scope: EvidenceScope
    digest: str


def normalize_text(text: str) -> str:
    """Normalize source text using normalization version 1.

    Rules:
    - Remove one leading UTF-8 BOM character.
    - Convert CRLF and CR line endings to LF.
    - Strip trailing whitespace from each line.
    - Remove leading and trailing blank lines.
    - Preserve indentation, tabs and internal blank lines.
    - Do not strip comments.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    # Remove a leading Unicode BOM, if present.
    if text.startswith("\ufeff"):
        text = text[1:]

    # Normalize line endings.
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove trailing whitespace from each line.
    lines = [line.rstrip() for line in text.split("\n")]

    # Remove leading and trailing blank lines.
    while lines and not lines[0].strip():
        lines.pop(0)

    while lines and not lines[-1].strip():
        lines.pop()

    return "\n".join(lines)


def compute_hash(text: str, scope: EvidenceScope) -> str:
    """Return a deterministic, versioned SHA-256 hash."""
    if scope not in ("file", "symbol"):
        raise ValueError("scope must be 'file' or 'symbol'")

    normalized = normalize_text(text)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    return (
        f"n{NORMALIZATION_VERSION}:"
        f"{scope}:"
        f"sha256:"
        f"{digest}"
    )


def parse_hash(value: str) -> ParsedHash:
    """Parse a versioned evidence hash.

    Raises:
        ValueError: If the value is malformed or uses an unsupported
                    normalization version.
    """
    if not isinstance(value, str):
        raise ValueError("hash must be a string")

    match = _HASH_PATTERN.fullmatch(value)

    if match is None:
        raise ValueError("invalid evidence hash format")

    version = int(match.group("version"))
    scope = match.group("scope")
    digest = match.group("digest")

    if version != NORMALIZATION_VERSION:
        raise ValueError(
            f"unsupported normalization version: n{version}"
        )

    return ParsedHash(
        version=version,
        scope=scope,
        digest=digest,
    )


def hashes_comparable(a: str, b: str) -> bool:
    """Return True only when both hashes use the same version and scope.

    Malformed hashes are not comparable.
    """
    try:
        parsed_a = parse_hash(a)
        parsed_b = parse_hash(b)
    except ValueError:
        return False

    return (
        parsed_a.version == parsed_b.version
        and parsed_a.scope == parsed_b.scope
    )
