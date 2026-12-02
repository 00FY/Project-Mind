# ProjectMind â€” Code Intelligence
## Known Limitations and Future Improvements

**Module:** Member 1 â€” Code Intelligence
**Branch:** `feature/anushree-foundation`

---

## 1. Purpose

This document records the known limitations of the current Code Intelligence implementation and identifies possible future improvements.

Its purpose is to:

- Communicate the current implementation boundaries.
- Prevent incorrect assumptions during integration.
- Identify areas requiring further development.
- Provide a roadmap for future enhancements.

The limitations below are based on the current Member 1 source implementation.

## 2. Current Limitations

### 2.1 Limited Language Parsing

**Current implementation:**

The repository scanner recognizes Python, JavaScript, TypeScript, Java, Go, C, and C++ file extensions.

However, the entity extraction pipeline currently uses `PythonEntityExtractor`. Non-Python files are discovered but skipped during entity extraction.

**Impact:**

Code entities and relationships are not generated for non-Python files.

**Future improvement:**

Introduce language-specific parsers and entity extractors for additional programming languages.

### 2.2 Full Repository Re-indexing

**Current implementation:**

The indexer scans and processes the repository whenever indexing is requested.

Entity-level changes are detected by comparing the latest entities with the previous in-memory entity snapshot.

**Impact:**

Unchanged files may be processed again, increasing indexing time for larger repositories.

**Future improvement:**

Implement selective incremental indexing using file-level hashes and Git change information. Reprocess only changed files and their relevant dependencies.

### 2.3 In-Memory Snapshot Storage

**Current implementation:**

Previous entity snapshots and detected entity changes are maintained in the service's memory.

**Impact:**

Previous indexing snapshots are not available after application restart. Entity changes cannot be compared across separate application sessions using the current implementation alone.

**Future improvement:**

Persist indexing snapshots and entity-change records in the project's database.

### 2.4 Committed Git Changes Only

**Current implementation:**

Git change tracking compares a supplied commit reference with `HEAD`.

It supports added, modified, deleted, and renamed files.

**Impact:**

Uncommitted modifications, staged changes, and untracked files are not included in the committed-change comparison.

**Future improvement:**

Add separate working-tree and staged-change detection while preserving the existing committed-change API.

### 2.5 Conservative CALLS Relationship Resolution

**Current implementation:**

The relationship extractor resolves supported local function and method calls, including selected `self`, `cls`, and class-qualified calls.

**Impact:**

Some relationships may remain unresolved, particularly imported aliases and arbitrary object-method calls.

**Future improvement:**

Improve symbol resolution using import maps, scope tracking, type information, and more advanced static analysis.

### 2.6 Deleted Entity Impact Analysis

**Current implementation:**

The impact analyzer skips deleted entities because the current dependency graph contains the latest indexed relationships rather than the deleted entity's historical relationships.

**Impact:**

Potential dependents of a deleted entity cannot be reconstructed from the current graph.

**Future improvement:**

Persist historical dependency graphs or previous relationship snapshots so deleted entities can also be analyzed.

### 2.7 Basic Related-Code Search

**Current implementation:**

`get_related_code()` performs case-insensitive substring matching against entity names.

**Impact:**

The method does not understand semantic similarity, natural-language intent, or conceptual relationships beyond the extracted entity information.

**Future improvement:**

Integrate keyword ranking, BM25, embeddings, or hybrid retrieval through the retrieval component.

### 2.8 Relative Importance Scores

**Current implementation:**

The importance scorer uses weighted PageRank with the configured relationship weights:

| Relationship | Weight |
|---|---:|
| IMPORTS | 3.0 |
| INHERITS | 3.0 |
| CALLS | 2.0 |
| CONTAINS | Excluded |

**Impact:**

The resulting scores represent graph-based relative importance. They do not directly measure code quality, runtime execution frequency, business criticality, or defect risk.

**Future improvement:**

Combine graph importance with additional signals such as change frequency, test coverage, complexity, and runtime usage.

### 2.9 Git Commit Metadata

**Current implementation:**

The Git change service obtains commit metadata from the latest `HEAD` commit and attaches it to the returned file-change records.

**Impact:**

The metadata does not necessarily identify the individual commit that last modified each changed file.

**Future improvement:**

Retrieve per-file commit metadata when required by the application.

### 2.10 Shared Interface Extensions

**Current implementation:**

The shared `CodeIntelligence` interface declares five abstract methods:

- `index_project()`
- `get_file_summary()`
- `get_related_code()`
- `get_git_changes()`
- `get_last_indexed()`

The following methods are additional concrete methods of `CodeIntelligenceService`:

- `get_evidence()`
- `get_entity_changes()`
- `get_change_impacts()`

**Impact:**

Components accessing the service exclusively through the shared abstract interface cannot assume that the three additional methods are available.

**Future improvement:**

Coordinate with Member 4 to define an optional extension protocol or revise the shared interface if the integration team requires these capabilities.

---

## 3. Future Enhancement Roadmap

The following improvements can be considered after the current Member 1 implementation is integrated.

| Priority | Enhancement | Expected benefit |
|---|---|---|
| High | Persistent indexing snapshots | Change comparison across application restarts |
| High | Incremental indexing | Faster processing of large repositories |
| High | Historical dependency graphs | Impact analysis for deleted entities |
| High | Multi-language entity extraction | Broader programming-language coverage |
| Medium | Improved CALLS resolution | More complete dependency relationships |
| Medium | Working-tree Git tracking | Detection of uncommitted changes |
| Medium | Semantic code retrieval | Better task-oriented code search |
| Medium | Per-file Git metadata | More precise change history |
| Low | Additional importance signals | More comprehensive entity prioritization |

These are proposed future improvements and are not claimed as completed features.

---

## 4. Integration Considerations

Other ProjectMind members should observe the following conditions when integrating Code Intelligence:

1. Run `index_project()` before requesting indexed entities, evidence, or related code.

2. Treat non-Python files as scanned files, not as fully parsed code entities.

3. Do not assume that entity snapshots survive application restarts.

4. Interpret `get_git_changes()` as committed-change tracking.

5. Treat `get_related_code()` as basic name-based matching rather than semantic retrieval.

6. Use the concrete `CodeIntelligenceService` instance when accessing evidence, entity changes, or impact analysis.

7. Interpret importance scores as relative graph-based scores.

8. Do not assume that deleted entities have historical dependency information available.

---

## 5. Current Implementation Status

The following capabilities are implemented in the Member 1 module:

| Capability | Status |
|---|---|
| Repository scanning | Implemented |
| Python parsing | Implemented |
| Entity extraction | Implemented |
| Stable entity identification | Implemented |
| Qualified names | Implemented |
| Body hashing | Implemented |
| CONTAINS relationships | Implemented |
| IMPORTS relationships | Implemented |
| INHERITS relationships | Implemented |
| CALLS relationships | Implemented |
| Dependency graph | Implemented |
| Weighted PageRank importance scoring | Implemented |
| Git committed-change tracking | Implemented |
| Entity-level change detection | Implemented |
| Code evidence extraction | Implemented |
| Direct impact analysis | Implemented |
| Indirect impact analysis | Implemented |
| Service-level impact integration | Implemented |

### Testing status

Latest reported verification:

- Service audit tests: 3 passed.
- Complete Code Intelligence test suite: 68 passed.

These are the results reported after the latest service corrections.

---

## 6. Conclusion

The current Code Intelligence module establishes the repository-understanding foundation of ProjectMind.

It provides structured code entities, dependency relationships, importance scores, Git change information, source evidence, and change-impact results.

The documented limitations primarily concern broader language coverage, persistent incremental processing, historical analysis, and advanced retrieval.

These limitations do not change the implemented scope of Member 1. They provide a clear direction for future development while allowing the current module to be integrated with the other ProjectMind components.

**End of Member 1 Limitations and Future Improvements Document.**