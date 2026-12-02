# ProjectMind â€” Member 1: Code Intelligence
## Technical Implementation and Handoff Documentation

**Project:** ProjectMind
**Module:** Code Intelligence
**Responsible Member:** Member 1
**Branch:** `feature/anushree-foundation`

---

## 1. Module Overview

The Code Intelligence module is responsible for understanding the structure and relationships within a software repository.

It scans source files, extracts code entities, identifies relationships between entities, calculates their importance, tracks changes, generates source-code evidence, and identifies potentially impacted entities.

The module provides structured information to the other ProjectMind components through the shared `CodeIntelligence` interface and additional concrete service methods.

### Main objectives

- Discover source files within a repository.
- Extract classes, functions, methods, imports, and file entities.
- Generate stable identifiers and source-body hashes.
- Identify dependencies and relationships between code entities.
- Calculate code-entity importance.
- Detect Git file changes.
- Identify entity-level changes between indexing operations.
- Generate traceable code evidence.
- Analyze direct and indirect change impacts.

---

## 2. Module Architecture

The implementation is organized into the following modules:

| File | Responsibility |
|---|---|
| `scanner.py` | Discovers supported source files in the repository. |
| `parser.py` | Parses Python source code using Tree-sitter. |
| `entities.py` | Extracts structured code entities. |
| `relationships.py` | Identifies relationships between entities. |
| `dependency_graph.py` | Builds and queries the dependency graph. |
| `importance.py` | Calculates entity importance using weighted PageRank. |
| `evidence.py` | Generates source-code evidence records. |
| `impact.py` | Identifies entities impacted by code changes. |
| `models.py` | Defines code intelligence data models. |
| `indexer.py` | Coordinates scanning, extraction, relationships, and evidence generation. |
| `service.py` | Exposes the Code Intelligence service and integrates the components. |

---

## 3. System Workflow

The Code Intelligence pipeline follows these steps:

1. **Repository Scanning:** The scanner discovers supported source files and records their paths, languages, and sizes.

2. **Language Filtering:** The indexer currently performs entity extraction on Python files.

3. **Parsing:** Python source files are parsed using Tree-sitter.

4. **Entity Extraction:** Classes, functions, methods, and imports are identified.

5. **Entity Identification:** Each entity receives a deterministic identifier, qualified name, and SHA-256 body hash.

6. **Relationship Extraction:** Relationships such as imports, inheritance, containment, and function calls are identified.

7. **Dependency Analysis:** Relationships are used to construct a dependency graph.

8. **Importance Scoring:** Weighted PageRank calculates the relative importance of code entities.

9. **Evidence Generation:** Source snippets and their associated entity references are generated.

10. **Change Detection:** The service compares successive indexing results and identifies added, modified, and deleted entities.

11. **Impact Analysis:** The analyzer identifies direct and indirect dependents of changed entities.

12. **Service Output:** Structured results are made available to other ProjectMind components.

---

## 4. Repository Scanning and Parsing

### 4.1 Repository Scanner

**File:** `scanner.py`
**Class:** `RepositoryScanner`

The scanner recursively traverses the project directory and discovers files based on their extensions.

Supported file extensions:

| Language | Extensions |
|---|---|
| Python | `.py` |
| JavaScript | `.js`, `.jsx` |
| TypeScript | `.ts`, `.tsx` |
| Java | `.java` |
| Go | `.go` |
| C | `.c`, `.h` |
| C++ | `.cpp`, `.hpp` |

The scanner uses configured exclusion patterns to avoid indexing unwanted files and directories.

Each discovered file is represented by a `ScannedFile` object.

**Important:** Recognizing a language during scanning does not mean that its entities are parsed. The current entity-extraction pipeline supports Python only.

### 4.2 Python Parser

**File:** `parser.py`
**Class:** `PythonParser`

The parser uses Tree-sitter to generate a syntax tree from Python source code.

This syntax tree provides the structural information required by the entity and relationship extractors.

---

## 5. Code Entity Extraction

**File:** `entities.py`
**Class:** `PythonEntityExtractor`

The extractor identifies:

- Files
- Classes
- Functions
- Methods
- Import statements

It traverses the syntax tree while tracking enclosing class scopes.

### 5.1 Qualified Names

Qualified names identify entities within their enclosing class hierarchy.

Examples:

- `login`
- `AuthService.login`
- `Outer.Inner.calculate`

### 5.2 Stable Entity IDs

Entity identifiers are generated using SHA-1 from:

`file_path:entity_type:qualified_name`

The first 12 hexadecimal characters are used as the identifier.

This avoids using source-code line numbers or byte offsets as the entity identity.

### 5.3 Body Hashing

Each entity receives a SHA-256 hash calculated from its source-code bytes.

The hash is used to determine whether an entity's implementation has changed between indexing operations.

File entities receive a hash of their complete source content.

---

## 6. Relationship Extraction

**File:** `relationships.py`
**Class:** `RelationshipExtractor`

The module identifies four relationship types.

| Relationship | Meaning |
|---|---|
| `CONTAINS` | A class contains a method. |
| `IMPORTS` | A Python file imports another repository-local Python file. |
| `INHERITS` | A class inherits from another resolved class. |
| `CALLS` | A function or method calls another resolved local callable. |

### Relationship direction

The graph follows this convention:

`A â†’ B` means A depends on B.

For example, if function A calls function B, the relationship is:

`A --CALLS--> B`

Therefore, if B changes, A may be impacted.

### CALLS resolution

The implementation attempts to resolve:

- Direct local function calls.
- Calls through `self` and `cls`.
- Calls through a class name.
- Recursive calls.

Unresolved or ambiguous calls are ignored rather than creating speculative relationships.

---

## 7. Dependency Graph

**File:** `dependency_graph.py`
**Class:** `DependencyGraph`

The dependency graph uses NetworkX's `MultiDiGraph`.

It supports multiple relationship types between the same entities.

Available operations:

| Method | Purpose |
|---|---|
| `get_dependencies()` | Retrieves entities that a given entity depends on. |
| `get_dependents()` | Retrieves entities that depend on a given entity. |
| `get_transitive_dependents()` | Retrieves dependents across multiple graph levels. |
| `get_relationships()` | Retrieves relationships associated with an entity. |

Relationship-type filtering is supported.

Traversal is cycle-safe.

---

## 8. Importance Scoring

**File:** `importance.py`
**Class:** `ImportanceScorer`

The module uses weighted PageRank through NetworkX to calculate the relative importance of code entities.

Configured relationship weights:

| Relationship | Weight |
|---|---:|
| IMPORTS | 3.0 |
| INHERITS | 3.0 |
| CALLS | 2.0 |
| CONTAINS | Excluded |

The resulting scores are normalized and sorted in descending order.

Each `EntityImportance` record contains:

- Entity ID
- Importance score
- Incoming relationship count
- Outgoing relationship count

These scores are subsequently used by change-impact analysis.

---

## 9. Git Change Tracking

**File:** `service.py`
**Method:** `get_git_changes()`

The service uses Git commands through Python's subprocess module.

It compares the specified Git reference against `HEAD`.

Supported file changes:

- Added
- Modified
- Deleted
- Renamed

The returned `GitChange` object contains:

- File path
- Change type
- Lines added
- Lines deleted
- Change summary
- Commit hash
- Commit message
- Timestamp

The implementation reports committed changes. Uncommitted working-tree changes are not included.

The commit metadata attached to the changes is obtained from the latest `HEAD` commit.

---

## 10. Entity-Level Change Detection

**File:** `service.py`
**Method:** `get_entity_changes()`

The service compares the entities from the previous successful indexing operation with those from the latest operation.

Entity identity is determined using the stable entity ID.

The comparison identifies:

| Change type | Condition |
|---|---|
| ADDED | Entity exists in the latest index but not in the previous index. |
| MODIFIED | Entity exists in both indexes but its body hash differs. |
| DELETED | Entity existed in the previous index but is absent from the latest index. |

Unchanged entities are not returned.

A rename generally appears as a deleted entity and a newly added entity because the qualified name contributes to the entity ID.

The previous entity snapshot is maintained in memory.

---

## 11. Code Evidence Extraction

**File:** `evidence.py`
**Class:** `EvidenceExtractor`

The evidence extractor generates source-code evidence for indexed entities.

Each evidence record includes:

- Evidence ID
- Associated entity ID
- Source file
- Starting line
- Ending line
- Source snippet
- Entity body hash
- Programming language

The snippet is extracted from the same source text used during indexing.

The evidence ID is generated deterministically using the entity ID, body hash, and line range.

Entities with missing source files or invalid line ranges are skipped.

The service exposes evidence through:

`get_evidence()`

---

## 12. Change-Impact Analysis

**File:** `impact.py`
**Class:** `ImpactAnalyzer`

The analyzer identifies entities that may be affected when another entity changes.

It uses the dependency relationships and importance scores.

Because A â†’ B means A depends on B, a change in B can impact A.

### 12.1 Impact Types

| Type | Meaning |
|---|---|
| DIRECT | The entity directly depends on the changed entity. |
| INDIRECT | The entity depends on the changed entity through one or more intermediate entities. |

### 12.2 Hop Control

The analyzer supports configurable traversal depth:

| `max_hops` | Behavior |
|---|---|
| `1` | Direct dependents only. |
| `2` | Direct and second-level dependents. |
| `3` | Dependents up to three levels. |
| `None` | All reachable dependents. |

### 12.3 Severity Classification

The current implementation uses these rules:

| Condition | Severity |
|---|---|
| Direct impact and importance score â‰¥ 0.8 | HIGH |
| Importance score â‰¥ 0.5 | MEDIUM |
| Other cases | LOW |

The result includes the changed entity ID, impacted entity ID, impact type, severity, importance score, and relationship types along the shortest discovered paths.

Deleted entities are skipped because their previous dependency relationships are not retained in the current graph.

The service exposes impact analysis through:

`get_change_impacts(max_hops=None)`

---

## 13. Data Models

**File:** `models.py`

The following models form the main internal data structures.

### CodeEntity

Represents a file or code entity.

Fields:

- `entity_id`
- `type`
- `name`
- `qualified_name`
- `body_hash`
- `file`
- `line_start`
- `line_end`
- `language`

### CodeRelationship

Represents a directed relationship between two code entities.

Fields:

- `source_entity_id`
- `target_entity_id`
- `relationship_type`

### ScannedFile

Represents a discovered source file.

Fields:

- `path`
- `language`
- `size_bytes`

### EntityImportance

Represents the importance score of an entity.

Fields:

- `entity_id`
- `score`
- `incoming_relationships`
- `outgoing_relationships`

### EntityChange

Represents an entity-level change.

Fields:

- `entity_id`
- `name`
- `qualified_name`
- `file`
- `entity_type`
- `change_type`
- `previous_body_hash`
- `current_body_hash`

### CodeEvidence

Represents traceable source-code evidence.

Fields:

- `evidence_id`
- `entity_id`
- `file`
- `line_start`
- `line_end`
- `snippet`
- `body_hash`
- `language`

### EntityImpact

Represents the impact of a change on another entity.

Fields:

- `changed_entity_id`
- `impacted_entity_id`
- `impact_type`
- `severity`
- `importance_score`
- `relationship_types`

---

## 14. Service API and Integration

**File:** `service.py`
**Class:** `CodeIntelligenceService`

The service implements the shared abstract `CodeIntelligence` interface.

### Shared interface methods

| Method | Purpose |
|---|---|
| `index_project(project_root)` | Indexes a project repository. |
| `get_file_summary(file_path)` | Returns a file summary. |
| `get_related_code(query, limit=5)` | Retrieves matching indexed code chunks. |
| `get_git_changes(since_commit="HEAD~1")` | Returns committed Git changes. |
| `get_last_indexed()` | Returns the latest indexing timestamp. |

### Additional concrete service methods

| Method | Purpose |
|---|---|
| `get_evidence()` | Returns evidence generated during the latest indexing. |
| `get_entity_changes()` | Returns entity changes detected during the latest indexing. |
| `get_change_impacts(max_hops=None)` | Returns impacted entities. |

The additional methods are currently concrete extensions. They are not declared as abstract methods in the shared `CodeIntelligence` interface.

### Basic usage

```python
from projectmind.code_intelligence.service import (
    CodeIntelligenceService,
)

service = CodeIntelligenceService("./my-project")

result = service.index_project("./my-project")

print(result.files_indexed)
print(result.files_skipped)

summary = service.get_file_summary("src/main.py")

chunks = service.get_related_code("authentication", limit=5)

git_changes = service.get_git_changes("HEAD~1")

evidence = service.get_evidence()

entity_changes = service.get_entity_changes()

impacts = service.get_change_impacts(max_hops=2)
```

### Integration guidance

**Member 2 â€” Project Memory**

Can use entity and evidence information to associate project knowledge with source-code references. The concrete methods `get_evidence()` and `get_entity_changes()` provide additional information beyond the shared abstract interface.

**Member 3 â€” Context and Retrieval**

Can consume code chunks through `get_related_code()` and use file summaries to provide relevant code context for a task.

**Member 4 â€” Platform and Agent Integration**

Can instantiate `CodeIntelligenceService` and register it through the shared `ProjectMindCore` registry. The five shared abstract interface methods are available through the `CodeIntelligence` contract.

For the additional evidence, entity-change, and impact methods, integration must use the concrete service or an agreed extension contract.

---

## 15. Known Limitations

The following limitations are important for future development and integration.

1. **Language support:** The scanner recognizes multiple programming languages, but the current entity extraction pipeline supports Python only.

2. **Incremental indexing:** Entity-level changes are detected by comparing successive indexes. The indexer still scans and processes the repository again rather than selectively reprocessing changed files.

3. **Snapshot persistence:** Previous entity snapshots are stored in memory and are not persisted across application restarts.

4. **Git tracking:** The current Git change method tracks committed changes between a specified reference and `HEAD`. Uncommitted working-tree changes are not included.

5. **Relationship resolution:** CALLS resolution is conservative. Imported aliases and arbitrary object calls may not be resolved.

6. **Deleted entity impact:** The analyzer cannot reconstruct the previous dependency graph of deleted entities, so deleted entities are skipped during impact analysis.

7. **Shared interface extensions:** Evidence, entity-change, and impact methods are concrete service methods and are not currently declared in the shared abstract interface.

8. **Importance interpretation:** PageRank scores represent relative graph importance based on the configured relationship weights; they are not a direct measurement of code quality or execution criticality.

---

## 16. Testing and Verification

The Code Intelligence module includes dedicated tests for:

- Repository scanning
- Python parsing
- Entity extraction
- Relationship extraction
- Dependency graph traversal
- Importance scoring
- Indexing
- Evidence extraction
- Change-impact analysis
- Git change tracking
- Service integration
- Service audit behavior

**Latest reported test results:**

| Test group | Result |
|---|---:|
| New service audit tests | 3 passed |
| Complete Code Intelligence suite | 68 passed |

These results were reported after the latest service corrections.

---

## 17. Conclusion

The Member 1 Code Intelligence module provides the repository-understanding foundation of ProjectMind.

It converts source code into structured entities, relationships, importance scores, evidence records, and change-impact information.

The module exposes the shared Code Intelligence interface while providing additional concrete capabilities for evidence extraction, entity-level change detection, and impact analysis.

It is designed to provide structured and traceable code information to the ProjectMind memory, retrieval, and platform integration components.

**End of Member 1 Technical Handoff Document.**