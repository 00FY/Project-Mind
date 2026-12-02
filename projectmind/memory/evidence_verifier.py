
"""Verify one evidence record against the current project source."""

from dataclasses import dataclass
from datetime import datetime, timezone

from projectmind.memory.code_snapshot import CodeSnapshotProvider
from projectmind.memory.evidence import Evidence, EvidenceStatus
from projectmind.memory.evidence_hash import (
    compute_hash,
    hashes_comparable,
    parse_hash,
)


@dataclass(frozen=True)
class EvidenceVerification:
    """Result of verifying a single evidence record."""

    evidence_id: str
    status: EvidenceStatus
    content_hash: str | None
    last_checked_at: datetime
    reason: str


class EvidenceVerifier:
    """Verify evidence using current file snapshots and content hashes."""

    def __init__(self, snapshot_provider: CodeSnapshotProvider):
        self.snapshot_provider = snapshot_provider

    def verify(self, evidence: Evidence) -> EvidenceVerification:
        """Verify one evidence record without modifying the database."""

        checked_at = datetime.now(timezone.utc)

        def result(
            status: EvidenceStatus,
            content_hash: str | None,
            reason: str,
        ) -> EvidenceVerification:
            return EvidenceVerification(
                evidence_id=evidence.id,
                status=status,
                content_hash=content_hash,
                last_checked_at=checked_at,
                reason=reason,
            )

        # Evidence without a file path cannot be checked by this provider.
        if not evidence.file_path:
            return result(
                EvidenceStatus.UNVERIFIED,
                None,
                "Evidence does not reference a file.",
            )

        snapshot = self.snapshot_provider.get_snapshot(evidence.file_path)

        if snapshot is None:
            return result(
                EvidenceStatus.BROKEN,
                None,
                "Referenced file does not exist or is inaccessible.",
            )

        current_content = snapshot.content

        # Check the configured claim against the current file.
        if (
            evidence.claim_pattern
            and evidence.claim_pattern.casefold()
            not in current_content.casefold()
        ):
            return result(
                EvidenceStatus.BROKEN,
                None,
                "Configured claim pattern was not found in the file.",
            )

        lines = current_content.splitlines()

        # Restrict hashing to the referenced line range when supplied.
        has_line_range = (
            evidence.line_start is not None
            or evidence.line_end is not None
        )

        if has_line_range:
            start = evidence.line_start or 1
            end = evidence.line_end or len(lines)

            if start > len(lines) or end > len(lines):
                return result(
                    EvidenceStatus.BROKEN,
                    None,
                    "Referenced line range no longer exists.",
                )

            if start > end:
                return result(
                    EvidenceStatus.BROKEN,
                    None,
                    "Referenced line range is invalid.",
                )

            current_content = "\n".join(lines[start - 1:end])

        # Preserve the original hash scope when a baseline already exists.
        if evidence.content_hash:
            parsed_hash = parse_hash(evidence.content_hash)
            scope = parsed_hash.scope
        else:
            scope = "symbol" if has_line_range else "file"

        current_hash = compute_hash(current_content, scope)

        # First verification establishes the baseline fingerprint.
        if evidence.content_hash is None:
            return result(
                EvidenceStatus.VALID,
                current_hash,
                "Initial baseline content fingerprint established.",
            )

        # Do not compare hashes from incompatible formats or scopes.
        if not hashes_comparable(evidence.content_hash, current_hash):
            return result(
                EvidenceStatus.UNVERIFIED,
                current_hash,
                "Stored and current hashes are not comparable.",
            )

        if evidence.content_hash == current_hash:
            return result(
                EvidenceStatus.VALID,
                current_hash,
                "Current content matches the stored fingerprint.",
            )

        return result(
            EvidenceStatus.CHANGED,
            current_hash,
            "Current content differs from the stored fingerprint.",
        )
