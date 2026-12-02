# Integrated ProjectMind workflow

This integration combines Member 1 at `00a4663`, Member 2 at `9e4d787` (`member2-level3`), Member 3's work already on main at `8f9296b`, and Member 4's platform orchestration. It supersedes the pending Member 2 status in the earlier Member 1 integration document.

## Delivered behavior

- `index` / MCP `index_project` index Python code and persist grounded architecture and relationship memories. Reindexing is idempotent. Extraction uses file-qualified subjects so equal short names in different files are distinct.
- New evidence receives a fingerprint when it is created. Reindexing preserves existing fingerprints and does not reactivate stale memories.
- `constitution --file` / `set_project_constitution` validate goals, requirements, architecture, constraints, decisions and non-goals using Member 2's constitution model. Each save appends an immutable version. Goals, decisions and constraints feed the project summary and context.
- `remember` / `remember_project_decision` store explicit final decisions and rationale with local file evidence. A changed decision requires explicit replacement; previous knowledge and transition history remain available.
- `impact --file` / `analyze_memory_changes` match schema-v1 changes against evidence and direct/transitive dependencies. Analysis alone does not change validity. Explicit verification can move affected memories to NEEDS_REVIEW, with persisted transition reasons.
- `audit` / `audit_project` verify evidence, evaluate stale/contradictory/duplicate/obsolete candidates and apply supported lifecycle findings. Audit output and impact results persist in SQLite and are available through `history` / `get_memory_history`.
- Member 3 retrieves current memories and relevant code, deduplicates results, estimates token costs and applies a budget. Relevant stale/contradicted memories produce warnings instead of entering current factual context. Constitution constraints can also produce task warnings.
- A new CLI process rebuilds code lazily for code retrieval; memory remains persistent. MCP entity-change comparisons still require successive indexes in the same server session.

The optional capabilities remain separate from the original code intelligence abstract interface, so existing adapters and deterministic test doubles continue to work.

## ChangeEvent example

Save a JSON array such as this to `changes.json`:

```json
[
  {
    "schema_version": 1,
    "commit": "actual-commit-id",
    "base_commit": "actual-base-commit-id",
    "committed_at": "2026-12-02T17:00:00+00:00",
    "file": "src/auth.py",
    "change": "MODIFIED",
    "affected_symbols": [
      {
        "qualified_name": "src.auth.authenticate",
        "symbol_kind": "function",
        "change": "MODIFIED"
      }
    ]
  }
]
```

Use actual project paths, qualified names, timestamps and commit IDs. `RENAMED` events require `old_path`. Working-tree events may use an explicit working-tree label; that label does not assert that Git contains a commit. The analyzer validates the event schema and path policy, but does not independently authenticate externally supplied change descriptions.

```bash
projectmind impact --file changes.json
projectmind impact --file changes.json --verify
projectmind history
```

For MCP, call `index_project`, then `analyze_memory_changes(events=[...], verify=false)`. Opt into verification when you want evidence checks and review transitions.

## Reliability and runtime fixes

The merge reconciles Member 2's older entity fixtures with Member 1's required qualified names and body hashes, preserves Member 3's retrieval changes, and keeps configured project/database roots consistent.

SQLite operations use a reentrant lock around complete repository operations and transactions. The shared connection permits worker-thread use. MCP tools are serialized around multi-service workflows, preventing concurrent calls from interleaving index and memory operations. Real MCP client tests exercise indexing, persistence, constitution updates and impact/history tools across the transport.

Diagnostics use stderr, including Rich logging, so stdout remains available for JSON commands and MCP stdio messages. Routine MCP diagnostics omit task/query text. Persisted audit records remain local in the project database. Integration logs contain counts, operation outcomes and run IDs rather than code snippets.

Ruff imports/formatting and MyPy issues were corrected in memory and retrieval modules. CI now checks the entire package with MyPy and fails on type errors; the previous non-blocking type-check exception was removed.

## Verification

The combined suite contains 479 tests, including five new tests of real four-member workflows: persistence/reopening/idempotency, impact verification and warnings, constitution and decision replacement, MCP transport, and CLI operations. The suite passes on Python 3.11.9 and Python 3.12.12. Ruff lint/format checks and MyPy across 66 source files pass.

`python scripts/demo_projectmind.py` exercises real subprocess CLI commands against an isolated temporary project. It demonstrates code and memory retrieval, decision creation, a source edit, evidence verification, a NEEDS_REVIEW transition and persisted audit history. It requires no external model or vector service.

## Boundaries

Python is the supported entity-extraction language. Entity-change snapshots and dependency graphs are not persisted between sessions, and deleted entities lack a historical dependency graph. Extracted evidence currently uses conservative file fingerprints, so unrelated edits in the same file can require review. Review is not a claim that a memory is false.

Constitution values and final decisions must be supplied explicitly. Broader natural-language extraction uses optional provider interfaces and is not a universal autonomous understanding guarantee. Conversation-provider calls, semantic embeddings, Qdrant and cross-encoder models require explicit configuration and their dependencies. No live external-model/service deployment or measured token/cost reduction is claimed by the local integration tests. Token counts remain estimates.

This deliverable is the integrated local CLI/MCP system described above. It does not add a hosted chatbot UI or deploy external services.
