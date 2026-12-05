# ProjectMind

A local-first project intelligence and persistent memory layer for AI coding assistants.

[System architecture and research-paper figure](docs/figures/README.md)

ProjectMind understands Python code, stores evidence-backed project knowledge in SQLite, verifies knowledge after changes, and assembles relevant context within an estimated token budget. Compatible assistants access it through MCP. A chat interface or an LLM is not required to run the local workflow.

## Install

Requires Python 3.11 or 3.12 and Git for committed-change queries.

```bash
git clone https://github.com/00FY/Project-Mind.git
cd Project-Mind
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## Optional Graphify code graph

Install `pip install -e ".[graph]"`, then run these commands from an initialized target project:

```bash
projectmind index --graphify
projectmind graph query "login"
projectmind context "Explain login" --graphify --json-output
projectmind graph view
```

This adds a saved code relationship graph, related-code retrieval, directed path queries,
an interactive HTML export and four MCP tools. It uses local AST extraction. The feature
is optional, and stale graphs are excluded from retrieval until rebuilt.
See [setup, MCP usage and limitations](docs/member4/GRAPHIFY_INTEGRATION.md).

## Use it with your project

Run these commands from the codebase you want ProjectMind to understand:

```bash
projectmind init --name "My project"
projectmind index
projectmind query "authentication"
projectmind context "change authentication" --json-output
projectmind audit --json-output
projectmind history
projectmind doctor --json-output
```

Indexing creates grounded architecture and relationship memories. Reindexing is idempotent and preserves existing evidence baselines. Context queries can rebuild the in-memory code index in a new CLI process; persistent knowledge remains in SQLite.

Import your actual goals and rules using a JSON constitution:

```json
{
  "goal": "Describe the actual project goal",
  "requirements": [],
  "architecture": [],
  "constraints": ["Keep project memory local"],
  "decisions": ["Use SQLite for local persistence"],
  "non_goals": []
}
```

```bash
projectmind constitution --file constitution.json
projectmind remember --subject database --content "Use SQLite" --evidence-file docs/design.md --rationale "Local operation"
```

Use `remember --replace` only when you intend to supersede a decision. The old decision remains historical. An unconfirmed replacement produces a review result.

`projectmind impact --file changes.json` accepts a JSON array of schema-v1 ChangeEvents. Add `--verify` to verify affected evidence and persist conservative review transitions. Impact matching alone does not change memory status. See [the integrated workflow](docs/member4/COMPLETE_INTEGRATION.md) for the event format and boundaries.

## Connect an assistant

```bash
projectmind connect claude --dry-run
projectmind connect claude
projectmind serve
```

The MCP server exposes 13 tools: `index_project`, `get_code_intelligence_details`, `get_project_summary`, `search_project_knowledge`, `get_relevant_code`, `get_project_context`, `get_project_warnings`, `audit_project`, `get_project_status`, `set_project_constitution`, `remember_project_decision`, `analyze_memory_changes`, and `get_memory_history`.

Call `index_project` in the running MCP session before inspecting changes or analyzing dependency impacts. The tool also persists extracted code knowledge. A separate CLI process does not seed the server's previous entity snapshot.

## Demonstration and checks

```bash
python scripts/demo_projectmind.py
pytest tests -q
ruff check projectmind tests
ruff format --check projectmind tests
mypy projectmind --ignore-missing-imports
python -m build
```

The demonstration uses a temporary sample project and real local services. It stores a decision, retrieves code and memories, changes source, verifies impacts, and reads persisted audit history.

## Team responsibilities

- Member 1: code entities, source evidence, dependencies, change detection, and code importance.
- Member 2: persistent knowledge, extraction, constitution, evidence verification, scoring, auditing, and lifecycle history.
- Member 3: retrieval, ranking, deduplication, warnings, and token-budgeted context assembly.
- Member 4: interfaces, CLI, MCP, agent adapters, configuration, diagnostics, orchestration, and integration testing.

## Supported scope

Python entity extraction and local SQLite/BM25 operation work without external AI services. Optional semantic retrieval, Qdrant storage, and cross-encoder reranking require their extras and explicit setup; see [retrieval setup](docs/embedding-retrieval.md). Conversation extraction provides an optional provider interface; final decisions can also be recorded explicitly through CLI/MCP.

Entity change snapshots are session-local. Code search uses name matching by default. Token counts are estimates. Hash changes show that evidence needs review; they do not establish that every associated claim is false. Deleted entities do not retain a historical dependency graph. A configured external model, live Qdrant deployment, and measured token/cost savings are separate from the verified local workflow.
