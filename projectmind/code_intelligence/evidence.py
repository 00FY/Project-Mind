
"""Source-code evidence extraction for ProjectMind."""

from hashlib import sha256
from collections.abc import Mapping, Sequence

from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeEvidence,
)


class EvidenceExtractor:
    """Extract verifiable source-code evidence for indexed entities."""

    def extract(
        self,
        entities: Sequence[CodeEntity],
        source_files: Mapping[str, str],
    ) -> list[CodeEvidence]:
        """
        Generate one evidence reference per entity.

        Evidence snippets are taken directly from the indexed source files.
        Entities whose source file is unavailable or whose line range is
        invalid are skipped.
        """
        evidence_records: list[CodeEvidence] = []

        for entity in entities:
            source = source_files.get(entity.file)

            if source is None:
                continue

            lines = source.splitlines()

            start = entity.line_start
            end = min(entity.line_end, len(lines))

            if start < 1 or end < start or start > len(lines):
                continue

            snippet = "\n".join(lines[start - 1:end])

            evidence_id = sha256(
                (
                    f"{entity.entity_id}:"
                    f"{entity.body_hash}:"
                    f"{start}:{end}"
                ).encode("utf-8")
            ).hexdigest()

            evidence_records.append(
                CodeEvidence(
                    evidence_id=evidence_id,
                    entity_id=entity.entity_id,
                    file=entity.file,
                    line_start=start,
                    line_end=end,
                    snippet=snippet,
                    body_hash=entity.body_hash,
                    language=entity.language,
                )
            )

        return evidence_records
