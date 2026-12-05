# Graphify integration — Member 4

ProjectMind can optionally build and query a persistent code relationship graph
using [Graphify](https://github.com/Graphify-Labs/graphify). Member 1's dependency
graph and Member 2's evidence verification remain the existing change-impact
mechanisms. The new graph supplies additional retrieval candidates and explicit
relationship exploration; it does not automatically change memory validity.

## Install

From the ProjectMind repository, using the Python environment that runs ProjectMind:

```powershell
python -m pip install -e ".[graph]"
```

If the environment was created using uv and does not include pip:

```powershell
uv pip install --python .venv\Scripts\python.exe -e ".[dev,graph]"
```

The optional extra pins `graphifyy==0.9.97`; the import name is `graphify`.
That version uses tree-sitter 0.25.x. The base installation does not require
Graphify. Code extraction uses local AST parsing and does not call an LLM.

## Try it in an initialized target project

Run these commands in the project you want to analyse, with the ProjectMind
environment activated. For an uninitialized project, run `projectmind init` first.

```powershell
projectmind index --graphify
projectmind graph status
projectmind graph query "login" --hops 1 --limit 20
projectmind context "Explain login" --graphify --budget 2000 --json-output
projectmind graph view
```

`index --graphify` runs the existing code/memory workflow and builds the graph.
Use `projectmind graph build` to rebuild only the graph. Builds rescan all supported
code files and reuse Graphify's extraction cache. Deleted files are removed on the
next successful build. A failed extraction preserves the saved JSON graph.

To trace a directed path, use exact node IDs from `graph query`, or labels that
identify only one node:

```powershell
projectmind graph path "login" "UserSession"
```

This example is for TaskFlow. Actual IDs and paths depend on the target code.
It follows the recorded constructor call from login to UserSession. Graphify did
not resolve TaskFlow's `self.auth.login(...)` route call in our demonstration;
the integration does not invent that missing edge.
`found: false` means no path was recorded within the requested hop limit. It does
not prove that no runtime relationship exists. Queries explore both incoming and
outgoing edges; path searches follow recorded edge direction. Edge relation and
confidence fields are preserved in the JSON responses.

## Enable it by default for a project

Add or update this section in that project's `projectmind.toml`:

```toml
[graph]
enabled = true
```

Then ordinary `projectmind index` builds the graph and ordinary `projectmind context`
uses it. Alternatively set `$env:PROJECTMIND_GRAPH_ENABLED = "true"` in PowerShell.
The default is disabled. Without the setting, the `--graphify` flags opt in for that
command; a later CLI process needs its own flag. In MCP, opting in enables graph
indexing and context retrieval for the remaining server session.

## MCP tools

The server now exposes four additional tools (17 tools in total):

- `build_project_graph()` — build the configured project's saved code graph.
- `get_project_graph_status()` — counts, snapshot freshness and export paths.
- `query_project_graph(query, max_hops=1, limit=20)` — matching nodes and nearby edges.
- `get_project_graph_path(source, target, max_hops=8)` — directed shortest path.

Existing tools also accept an optional flag:

```python
index_project(graphify=True)
get_project_context("Explain login", token_budget=2000, graphify=True)
```

`build_project_graph` enables graph retrieval in that MCP session. It does not
replace normal code/memory indexing. Build progress goes to stderr so it cannot
corrupt MCP's stdio transport. Graph operations share the existing MCP tool lock.

## Retrieval behavior

1. Member 1 supplies its normal code matches.
2. The graph adapter matches the question against labels, file paths and node IDs.
3. It traverses one hop in either direction and reads bounded source windows.
4. Additional code locations are deduplicated against Member 1's locations.
5. Graph-only candidates remain eligible even if they do not repeat the query words.
6. The existing retrieval scorer, optional reranker and token-budget selector choose
   what fits. Graph neighbors are candidates, not guaranteed inclusions.

`retrieval_notes` reports graph use or why graph retrieval was skipped. Missing,
stale or invalid graphs do not prevent the ordinary context workflow from running.
An explicit graph query/path fails with a useful rebuild message instead of
silently using stale relationships. `--no-code` also excludes graph code.

## Storage and freshness

Artifacts are stored under `<memory_dir>/graphify/`:

- `graph.json` — directed Graphify graph with original relationship records and a
  ProjectMind metadata block containing project root, file hashes and build time.
- `graph.html` — optional interactive Graphify export.
- `graphify-out/cache/` and related cache files — reusable AST extraction data.

Graph reads compare the current selected source files and SHA-256 hashes with the
saved snapshot. Additions, modifications, deletions and changes to effective
exclusions require a rebuild. A graph copied from another project root is rejected.
Retrieval reads only files in the saved manifest and checks their content again
before returning code. The source files are not modified.

Graph data remains local. The generated HTML loads the vis-network JavaScript
library from a CDN, so its interactive display needs internet access. `graph view`
opens the default browser; it does not start a web server or provide chat/login.

The viewer's **Node labels** selector defaults to **Key project nodes**, prioritizing
up to 40 project symbols using their type, location and connections. Choose **All
project symbols**, **Every node**, or **Selected or hovered only** for a different
level of detail. Method names include their owning class when a recorded method
relationship exists; repeated names include their source path and line. Hover or
select any node to reveal its label and source. This is a display heuristic, not
a claim that every architecturally important symbol has been identified. The saved
JSON IDs and query labels are unchanged.

## Current scope and limits

- This first integration selects ProjectMind's supported source extensions:
  Python, JavaScript/JSX, TypeScript/TSX, Java, Go, C/C++ and headers. It does not
  enable every language supported by standalone Graphify.
- Project exclusions apply. Virtual environments, Git internals, dependency
  directories, `.env*`, `secrets`, internal memory storage and symlinks are skipped.
- Documentation/PDF semantic extraction is not connected; no API key is required.
- Static call resolution can miss dynamic calls or uncertain relationships.
- The interactive export may omit or aggregate large graphs according to Graphify's
  visualization limits; the saved JSON is the query source.
- Python definitions use bounded definition ranges; other nodes use source windows.
  The returned range describes the window, not a claim about the full function.
- File hashing and graph loading happen per request; larger repositories may need
  a future caching strategy. No speed or token-saving percentage is claimed.
- Member 2's lifecycle and audit logic do not treat graph connections as verified facts.

## Attribution and checks

Graphify is an external dependency maintained by Graphify Labs, not an algorithm
authored by the ProjectMind team. Version 0.9.97 declares Apache-2.0 and includes its
own license/notice files. This integration calls its extractor, graph builder,
clustering and exporters; it does not copy its source into ProjectMind.

`tests/test_graphify.py` covers saved queries, directed paths, source freshness,
project boundaries, retrieval budgets, optional-dependency behavior, CLI operations
and real Graphify extraction/rebuild/MCP workflows. Real extractor tests are skipped
in the base environment and run in the optional Graphify CI job on Python 3.11/3.12.
