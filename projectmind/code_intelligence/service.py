"""Public Code Intelligence service for ProjectMind."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path

from projectmind.code_intelligence.dependency_graph import DependencyGraph
from projectmind.code_intelligence.impact import ImpactAnalyzer
from projectmind.code_intelligence.importance import ImportanceScorer
from projectmind.code_intelligence.indexer import CodeIndexer
from projectmind.code_intelligence.models import (
    CodeEntity,
    CodeEvidence,
    CodeRelationship,
    EntityChange,
    EntityChangeType,
    EntityImpact,
    EntityImportance,
)
from projectmind.core.interfaces import (
    CodeChunk,
    CodeIntelligence,
    FileSummary,
    GitChange,
    IndexResult,
)


class CodeIntelligenceService(CodeIntelligence):
    """Concrete Member 1 implementation of the shared CodeIntelligence API."""

    def __init__(self, project_root: str | Path) -> None:
        self.project_root = Path(project_root).resolve()
        self.indexer = CodeIndexer(self.project_root)
        self.impact_analyzer = ImpactAnalyzer()
        self.importance_scorer = ImportanceScorer()
        self._entities: list[CodeEntity] = []
        self._previous_entities: list[CodeEntity] = []
        self._entity_changes: list[EntityChange] = []
        self._last_indexed: datetime | None = None

    def _run_git(self, *args: str) -> str:
        """Execute a Git command inside the project repository."""
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=self.project_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            error = exc.stderr.strip() or "Git command failed."
            raise RuntimeError(error) from exc
        except FileNotFoundError as exc:
            raise RuntimeError("Git is not installed or not available.") from exc

        return result.stdout

    def index_project(self, project_root: str) -> IndexResult:
        """Scan, index, generate evidence and detect entity-level changes."""
        start = datetime.now(UTC)
        root = Path(project_root).resolve()

        if root != self.project_root:
            self.project_root = root
            self.indexer = CodeIndexer(root)

            self._entities = []
            self._previous_entities = []
            self._entity_changes = []

        # The indexer performs the repository scan exactly once.
        new_entities = self.indexer.index()

        self._previous_entities = list(self._entities)

        self._entity_changes = self._detect_entity_changes(
            self._previous_entities,
            new_entities,
        )

        self._entities = new_entities
        self._last_indexed = datetime.now(UTC)

        duration = (self._last_indexed - start).total_seconds()

        successfully_indexed = len(self.indexer.source_files)
        total_scanned = len(self.indexer.scanned_files)

        return IndexResult(
            files_indexed=successfully_indexed,
            files_skipped=total_scanned - successfully_indexed,
            duration_seconds=duration,
        )

    def get_file_summary(self, file_path: str) -> FileSummary:
        """Return a summary using the latest indexed repository state."""
        requested_path = Path(file_path)

        if requested_path.is_absolute():
            try:
                relative_path = requested_path.resolve().relative_to(self.project_root)
            except ValueError:
                return FileSummary(
                    path=file_path,
                    language="unknown",
                    last_modified=None,
                )
        else:
            relative_path = requested_path

        relative_path_str = relative_path.as_posix()

        entities = [entity for entity in self._entities if entity.file == relative_path_str]

        functions = [entity.name for entity in entities if entity.type.value == "function"]

        classes = [entity.name for entity in entities if entity.type.value == "class"]

        imports = [entity.name for entity in entities if entity.type.value == "import"]

        language = "python" if relative_path.suffix.lower() == ".py" else "unknown"

        last_modified = None
        absolute_path = self.project_root / relative_path

        try:
            last_modified = datetime.fromtimestamp(
                absolute_path.stat().st_mtime,
                tz=UTC,
            )
        except OSError:
            # The file may have been deleted after indexing.
            pass

        return FileSummary(
            path=relative_path_str,
            language=language,
            functions=functions,
            classes=classes,
            imports=imports,
            last_modified=last_modified,
        )

    def get_related_code(
        self,
        query: str,
        limit: int = 5,
    ) -> list[CodeChunk]:
        """Return code matches using the source captured during indexing."""
        if limit <= 0:
            return []

        query_lower = query.lower()

        query_words = [w.lower() for w in query.split() if len(w) > 2]

        matches = [
            entity
            for entity in self._entities
            if query_lower in entity.name.lower()
            or any(w in entity.name.lower() for w in query_words)
        ][:limit]

        results: list[CodeChunk] = []

        for entity in matches:
            # Use the indexed snapshot, not the potentially changed disk file.
            source_code = self.indexer.source_files.get(entity.file)

            if source_code is None:
                continue

            lines = source_code.splitlines()

            start = entity.line_start
            end = min(entity.line_end, len(lines))

            if start < 1 or end < start:
                continue

            content = "\n".join(lines[start - 1 : end])

            results.append(
                CodeChunk(
                    file_path=entity.file,
                    start_line=start,
                    end_line=end,
                    content=content,
                    language=entity.language,
                    relevance_score=1.0,
                    summary=f"{entity.type.value}: {entity.name}",
                )
            )

        return results

    def get_evidence(self) -> list[CodeEvidence]:
        """Return evidence generated during the latest successful indexing."""
        return [item.model_copy(deep=True) for item in self.indexer.evidence]

    def get_git_changes(
        self,
        since_commit: str = "HEAD~1",
    ) -> list[GitChange]:
        """Return committed file changes since the specified Git reference.

        Detects added, modified, deleted, and renamed files.
        The comparison is between since_commit and HEAD.
        """
        metadata = self._run_git(
            "log",
            "-1",
            "--format=%H%x1f%s%x1f%cI",
            "HEAD",
        ).strip()

        if not metadata:
            return []

        parts = metadata.split("\x1f")

        if len(parts) != 3:
            raise RuntimeError("Unexpected Git commit metadata format.")

        commit_hash, commit_message, timestamp_text = parts
        timestamp = datetime.fromisoformat(timestamp_text)

        diff_output = self._run_git(
            "diff",
            "--name-status",
            "--find-renames",
            since_commit,
            "HEAD",
            "--",
        )

        changes: list[GitChange] = []

        for line in diff_output.splitlines():
            fields = line.split("\t")

            if not fields:
                continue

            status = fields[0]

            if status.startswith("R") and len(fields) == 3:
                change_type = "renamed"
                old_path = fields[1]
                file_path = fields[2]
                paths = [old_path, file_path]
                summary = f"Renamed {old_path} to {file_path}"

            elif len(fields) == 2:
                file_path = fields[1]
                paths = [file_path]

                status_map = {
                    "A": "added",
                    "M": "modified",
                    "D": "deleted",
                }

                mapped_type = status_map.get(status)

                if mapped_type is None:
                    continue
                change_type = mapped_type

                summary = f"File {change_type}: {file_path}"

            else:
                continue

            numstat = self._run_git(
                "diff",
                "--numstat",
                "--find-renames",
                since_commit,
                "HEAD",
                "--",
                *paths,
            )

            additions = 0
            deletions = 0

            for stat_line in numstat.splitlines():
                stat_fields = stat_line.split("\t", 2)

                if len(stat_fields) < 2:
                    continue

                try:
                    additions += int(stat_fields[0])
                    deletions += int(stat_fields[1])
                except ValueError:
                    continue

            changes.append(
                GitChange(
                    file_path=file_path,
                    change_type=change_type,
                    additions=additions,
                    deletions=deletions,
                    diff_summary=summary,
                    commit_hash=commit_hash,
                    commit_message=commit_message,
                    timestamp=timestamp,
                )
            )

        return changes

    def _detect_entity_changes(
        self,
        previous_entities: list[CodeEntity],
        current_entities: list[CodeEntity],
    ) -> list[EntityChange]:
        """Detect added, modified and deleted entities between indexes."""
        previous_map = {entity.entity_id: entity for entity in previous_entities}

        current_map = {entity.entity_id: entity for entity in current_entities}

        changes: list[EntityChange] = []

        for entity_id, current in current_map.items():
            previous = previous_map.get(entity_id)

            if previous is None:
                changes.append(
                    EntityChange(
                        entity_id=current.entity_id,
                        name=current.name,
                        qualified_name=current.qualified_name,
                        file=current.file,
                        entity_type=current.type,
                        change_type=EntityChangeType.ADDED,
                        current_body_hash=current.body_hash,
                    )
                )

            elif previous.body_hash != current.body_hash:
                changes.append(
                    EntityChange(
                        entity_id=current.entity_id,
                        name=current.name,
                        qualified_name=current.qualified_name,
                        file=current.file,
                        entity_type=current.type,
                        change_type=EntityChangeType.MODIFIED,
                        previous_body_hash=previous.body_hash,
                        current_body_hash=current.body_hash,
                    )
                )

        for entity_id, previous in previous_map.items():
            if entity_id not in current_map:
                changes.append(
                    EntityChange(
                        entity_id=previous.entity_id,
                        name=previous.name,
                        qualified_name=previous.qualified_name,
                        file=previous.file,
                        entity_type=previous.type,
                        change_type=EntityChangeType.DELETED,
                        previous_body_hash=previous.body_hash,
                    )
                )

        return changes

    def get_entity_changes(self) -> list[EntityChange]:
        """Return entity changes detected during the latest indexing."""
        return [change.model_copy(deep=True) for change in self._entity_changes]

    def get_change_impacts(
        self,
        max_hops: int | None = None,
    ) -> list[EntityImpact]:
        """Return entities impacted by changes detected in the latest index."""

        if not self._entity_changes:
            return []

        importance_scores: list[EntityImportance] = self.importance_scorer.calculate(
            self._entities,
            self.indexer.relationships,
        )

        return self.impact_analyzer.analyze(
            changes=self._entity_changes,
            entities=self._entities,
            relationships=self.indexer.relationships,
            importance_scores=importance_scores,
            max_hops=max_hops,
        )

    def get_last_indexed(self) -> datetime | None:
        """Return the timestamp of the last successful index."""
        return self._last_indexed

    def get_dependency_graph(self) -> DependencyGraph:
        """Return an independent graph snapshot for memory impact integration."""
        return DependencyGraph(self._entities, self.indexer.relationships)

    @property
    def entities(self) -> list[CodeEntity]:
        """Return entities discovered during the latest index."""
        return self._entities

    @property
    def relationships(self) -> list[CodeRelationship]:
        """Return relationships discovered during the latest index."""
        return self.indexer.relationships
