# ProjectMind â€” Code Intelligence API and Integration Guide

**Module:** Member 1 â€” Code Intelligence
**Implementation:** `CodeIntelligenceService`
**Package:** `projectmind.code_intelligence`

---

## 1. Overview

The Code Intelligence module exposes repository information through a concrete Python service:

```python
from projectmind.code_intelligence.service import CodeIntelligenceService
```

The service implements the shared abstract interface:

```python
from projectmind.core.interfaces import CodeIntelligence
```

It provides five shared interface methods and three additional concrete methods for evidence, entity changes, and change-impact analysis.

## 2. Initialization

Create a service instance by providing the project repository path.

```python
from projectmind.code_intelligence.service import CodeIntelligenceService

service = CodeIntelligenceService("./my-project")
```

The constructor initializes:

- Repository indexer
- Evidence extractor through the indexer
- Impact analyzer
- Importance scorer
- Entity and change-tracking state

## 3. Shared API Methods

These five methods are defined in `projectmind/core/interfaces.py`.

### 3.1 index_project()

**Signature:**

```python
index_project(project_root: str) -> IndexResult
```

**Purpose:** Scans and indexes the specified repository.

**Example:**

```python
result = service.index_project("./my-project")

print(result.files_indexed)
print(result.files_skipped)
print(result.duration_seconds)
print(result.errors)
```

**Returns:** `IndexResult`

| Field | Type | Description |
|---|---|---|
| `files_indexed` | int | Number of source files successfully read into the indexer. |
| `files_skipped` | int | Number of scanned files not successfully read into the indexed source snapshot. |
| `duration_seconds` | float | Time taken by the indexing operation. |
| `errors` | list[str] | Error messages, if supplied. |
| `timestamp` | datetime | Result creation timestamp. |

**Important:** The current entity-extraction pipeline processes Python files only. A file that is scanned but not supported for extraction is counted among skipped files.

### 3.2 get_file_summary()

**Signature:**

```python
get_file_summary(file_path: str) -> FileSummary
```

**Purpose:** Returns a summary of a file using the latest indexed entities.

**Example:**

```python
summary = service.get_file_summary("src/main.py")

print(summary.path)
print(summary.language)
print(summary.functions)
print(summary.classes)
print(summary.imports)
print(summary.last_modified)
```

**Returns:** `FileSummary`

| Field | Type | Description |
|---|---|---|
| `path` | str | Repository-relative file path. |
| `language` | str | Detected summary language; currently Python or unknown. |
| `functions` | list[str] | Extracted function names. |
| `classes` | list[str] | Extracted class names. |
| `imports` | list[str] | Extracted import entity names. |
| `summary` | str | Optional textual summary. |
| `last_modified` | datetime or None | Current filesystem modification timestamp, if accessible. |

**Note:** The entity lists are based on the latest index. The modification timestamp is read from the filesystem when the method is called, so it may reflect a change made after indexing.

For an absolute path outside the repository, the method returns an unknown-language summary with no modification timestamp.

### 3.3 get_related_code()

**Signature:**

```python
get_related_code(
    query: str,
    limit: int = 5
) -> list[CodeChunk]
```

**Purpose:** Retrieves indexed code entities whose names contain the supplied query text.

**Example:**

```python
chunks = service.get_related_code(
    query="authentication",
    limit=5,
)

for chunk in chunks:
    print(chunk.file_path)
    print(chunk.start_line, chunk.end_line)
    print(chunk.content)
```

**Returns:** A list of `CodeChunk` objects.

| Field | Type | Description |
|---|---|---|
| `file_path` | str | Source file path. |
| `start_line` | int | Starting line. |
| `end_line` | int | Ending line. |
| `content` | str | Indexed source-code snippet. |
| `language` | str | Programming language. |
| `relevance_score` | float | Current implementation assigns 1.0 to matches. |
| `summary` | str | Entity type and entity name. |

**Important implementation details:**

- Matching is case-insensitive substring matching against entity names.
- This is not semantic or embedding-based retrieval.
- The limit applies to matched entities before source snippets are constructed.
- A non-positive limit returns an empty list.
- Source snippets are retrieved from the indexed source snapshot, not reread from disk.

### 3.4 get_git_changes()

**Signature:**

```python
get_git_changes(
    since_commit: str = "HEAD~1"
) -> list[GitChange]
```

**Purpose:** Returns committed file changes between the supplied Git reference and `HEAD`.

**Example:**

```python
changes = service.get_git_changes("HEAD~1")

for change in changes:
    print(change.file_path)
    print(change.change_type)
    print(change.additions)
    print(change.deletions)
```

**Returns:** A list of `GitChange` objects.

| Field | Type | Description |
|---|---|---|
| `file_path` | str | Changed file path. |
| `change_type` | str | Added, modified, deleted, or renamed. |
| `additions` | int | Lines added. |
| `deletions` | int | Lines deleted. |
| `diff_summary` | str | Human-readable change description. |
| `commit_hash` | str | Latest HEAD commit hash. |
| `commit_message` | str | Latest HEAD commit message. |
| `timestamp` | datetime or None | Latest HEAD commit timestamp. |

**Limitations:**

- Only committed changes are considered.
- Uncommitted working-tree changes are excluded.
- The metadata fields are populated from the latest HEAD commit, not separately resolved for every changed file.
- Git execution errors are raised as `RuntimeError`.

### 3.5 get_last_indexed()

**Signature:**

```python
get_last_indexed() -> datetime | None
```

**Purpose:** Returns the timestamp of the most recent successful indexing operation.

**Example:**

```python
last_indexed = service.get_last_indexed()

if last_indexed is not None:
    print(last_indexed)
```

Returns `None` before the first successful indexing operation.

---

## 4. Additional Concrete Service Methods

These methods exist in `CodeIntelligenceService`, but are not declared in the shared abstract `CodeIntelligence` interface.

To call them, the integration must retain access to the concrete service instance.

### 4.1 get_evidence()

**Signature:**

```python
get_evidence() -> list[CodeEvidence]
```

**Purpose:** Returns evidence generated during the latest indexing operation.

**Example:**

```python
evidence_records = service.get_evidence()

for evidence in evidence_records:
    print(evidence.evidence_id)
    print(evidence.entity_id)
    print(evidence.file)
    print(evidence.line_start, evidence.line_end)
    print(evidence.snippet)
    print(evidence.body_hash)
```

**CodeEvidence fields:**

| Field | Type | Description |
|---|---|---|
| `evidence_id` | str | Deterministic evidence identifier. |
| `entity_id` | str | Associated code entity. |
| `file` | str | Source file path. |
| `line_start` | int | Starting source line. |
| `line_end` | int | Ending source line. |
| `snippet` | str | Extracted source-code snippet. |
| `body_hash` | str | Associated entity body hash. |
| `language` | str | Programming language. |

The method returns deep copies of the stored evidence records.

### 4.2 get_entity_changes()

**Signature:**

```python
get_entity_changes() -> list[EntityChange]
```

**Purpose:** Returns entity-level changes detected during the latest indexing operation.

**Example:**

```python
entity_changes = service.get_entity_changes()

for change in entity_changes:
    print(change.entity_id)
    print(change.qualified_name)
    print(change.change_type)
    print(change.previous_body_hash)
    print(change.current_body_hash)
```

**EntityChange fields:**

| Field | Type | Description |
|---|---|---|
| `entity_id` | str | Stable entity identifier. |
| `name` | str | Entity name. |
| `qualified_name` | str | Fully qualified entity name. |
| `file` | str | Repository-relative file path. |
| `entity_type` | EntityType | Entity category. |
| `change_type` | EntityChangeType | Added, modified, or deleted. |
| `previous_body_hash` | str or None | Previous source hash. |
| `current_body_hash` | str or None | Current source hash. |

Change types:

- `added`
- `modified`
- `deleted`

The method returns deep copies of the stored change records.

### 4.3 get_change_impacts()

**Signature:**

```python
get_change_impacts(
    max_hops: int | None = None
) -> list[EntityImpact]
```

**Purpose:** Analyzes entities potentially impacted by the detected entity changes.

**Example:**

```python
impacts = service.get_change_impacts(max_hops=2)

for impact in impacts:
    print(impact.changed_entity_id)
    print(impact.impacted_entity_id)
    print(impact.impact_type)
    print(impact.severity)
    print(impact.importance_score)
    print(impact.relationship_types)
```

**EntityImpact fields:**

| Field | Type | Description |
|---|---|---|
| `changed_entity_id` | str | ID of the changed entity. |
| `impacted_entity_id` | str | ID of the potentially impacted entity. |
| `impact_type` | ImpactType | Direct or indirect. |
| `severity` | ImpactSeverity | High, medium, or low. |
| `importance_score` | float | Importance score of the impacted entity. |
| `relationship_types` | list[RelationshipType] | Relationship types associated with the impact path. |

Impact types:

- `direct`
- `indirect`

Severity values:

- `high`
- `medium`
- `low`

Hop configuration:

| Value | Behavior |
|---|---|
| `1` | Direct dependents. |
| `2` | Direct and second-level dependents. |
| `None` | All reachable dependents. |

If no entity changes are recorded, the method returns an empty list.

Deleted entities are skipped because the previous dependency graph is not retained.

---

## 5. Core Data Contracts

The following models are defined in:

`projectmind/code_intelligence/models.py`

### CodeEntity

Represents an extracted source-code entity.

```python
CodeEntity(
    entity_id="abc123",
    type=EntityType.FUNCTION,
    name="login",
    qualified_name="AuthService.login",
    body_hash="...",
    file="src/auth.py",
    line_start=10,
    line_end=20,
    language="python",
)
```

Entity types:

- `file`
- `module`
- `class`
- `function`
- `method`
- `import`

### CodeRelationship

Represents a directed relationship between entities.

```python
CodeRelationship(
    source_entity_id="entity_a",
    target_entity_id="entity_b",
    relationship_type=RelationshipType.CALLS,
)
```

Relationship types:

- `imports`
- `contains`
- `inherits`
- `calls`

Direction convention:

`source_entity_id â†’ target_entity_id`

The source entity depends on or contains the target according to the relationship type.

### EntityImportance

```python
EntityImportance(
    entity_id="entity_a",
    score=0.85,
    incoming_relationships=3,
    outgoing_relationships=2,
)
```

### ScannedFile

```python
ScannedFile(
    path="src/auth.py",
    language="python",
    size_bytes=1024,
)
```

### Enumerations

The models module also defines:

- `EntityType`
- `RelationshipType`
- `EntityChangeType`
- `ImpactType`
- `ImpactSeverity`

All of these are string enumerations.

---

## 6. Integration with ProjectMindCore

The shared registry is defined in:

`projectmind/core/interfaces.py`

Member 4 can register the concrete implementation through the shared interface.

```python
from projectmind.code_intelligence.service import CodeIntelligenceService
from projectmind.core.interfaces import ProjectMindCore

code_service = CodeIntelligenceService("./my-project")

core = ProjectMindCore(
    code_intelligence=code_service,
)
```

The registry exposes the service through:

```python
core.code_intelligence
```

The shared interface supports:

- `index_project()`
- `get_file_summary()`
- `get_related_code()`
- `get_git_changes()`
- `get_last_indexed()`

**Important:** If Members 2, 3, or 4 need `get_evidence()`, `get_entity_changes()`, or `get_change_impacts()`, they must retain or receive the concrete `CodeIntelligenceService` instance. These methods are not currently part of the abstract interface.

---

## 7. Recommended Integration Flow

1. Member 4 initializes `CodeIntelligenceService`.
2. Member 4 registers the service in `ProjectMindCore`.
3. The repository is indexed using `index_project()`.
4. Member 2 can consume evidence and entity-change records through the concrete service.
5. Member 3 can obtain code chunks through `get_related_code()`.
6. Member 4 can expose code intelligence through the application or agent integration layer.
7. Change-impact information can be requested through `get_change_impacts()`.

---

## 8. Important Integration Constraints

- Run indexing before requesting code entities, evidence, or related code.
- Entity changes compare the current index with the preceding index in the same service instance.
- The previous snapshot is not persisted across application restarts.
- The current parser and entity extractor support Python only.
- Git change tracking requires a valid Git repository and valid comparison reference.
- The current related-code search uses entity-name substring matching.
- Additional concrete methods are not guaranteed through an object typed only as `CodeIntelligence`.
- Do not assume that scanned non-Python files have extracted entities.

---

## 9. API Summary

| Method | Shared interface? | Return type |
|---|---|---|
| `index_project()` | Yes | `IndexResult` |
| `get_file_summary()` | Yes | `FileSummary` |
| `get_related_code()` | Yes | `list[CodeChunk]` |
| `get_git_changes()` | Yes | `list[GitChange]` |
| `get_last_indexed()` | Yes | `datetime \| None` |
| `get_evidence()` | No â€” concrete extension | `list[CodeEvidence]` |
| `get_entity_changes()` | No â€” concrete extension | `list[EntityChange]` |
| `get_change_impacts()` | No â€” concrete extension | `list[EntityImpact]` |

---

## 10. Conclusion

The Code Intelligence API provides the structured code understanding layer required by ProjectMind.

The shared abstract interface provides a stable integration boundary, while the concrete service offers additional capabilities for source evidence, entity-level change detection, and change-impact analysis.

Other modules should use the documented method contracts and preserve the distinction between shared interface methods and concrete extensions.

**End of Code Intelligence API and Integration Guide.**