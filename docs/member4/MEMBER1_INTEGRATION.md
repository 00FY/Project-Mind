# Member 1 platform integration

This integration starts from main at 8f9296b and merges Member 1 branch feature/anushree-foundation at 00a4663. It preserves the Member 3 work already merged into main and the earlier CI corrections. It is the first Member 4 integration stage; it does not complete Member 2's pending extraction and verification pipeline.

## Delivered integration

The existing five-method CodeIntelligence abstract interface remains compatible with older services and test doubles. The optional CodeIntelligenceInsights protocol adds access to evidence, entity changes, potential impacts and an independent DependencyGraph snapshot. ProjectMindCore.code_insights checks whether a registered service supports these capabilities and raises an explicit error otherwise.

CodeIntelligenceService.get_dependency_graph returns a graph built from the current entities and relationships. Consumers can query direct dependencies, direct dependents, transitive dependents and relationship types. The returned graph copies the records, so another indexing operation does not mutate an earlier graph snapshot.

The core factory now uses the configured project root and database path. Service initialization failures emit diagnostic exception types instead of being silently swallowed. Default and generated configurations exclude .venv and venv directories. Existing explicit exclusion lists remain authoritative.

The merge keeps Member 1's stable IDs, qualified names, hashes, evidence, CALLS analysis and committed Git changes. It also preserves main's multi-word code-name matching needed by Member 3. Dependencies retain rank-bm25, optional embedding/Qdrant extras, and add Member 1's NumPy 2 and SciPy requirements. Python source formatting and imports were brought into the existing Ruff policy.

## MCP workflow

The server now exposes nine tools. The original seven tools are unchanged, and two new tools provide Member 1 integration.

1. Initialize the project with projectmind init and start projectmind serve from the configured project.
2. Call index_project with no arguments. It indexes only the configured root and returns file counts, errors, duration and timestamp.
3. Call get_relevant_code or get_project_context. They consume the same indexed service instance through the existing Member 1 and Member 3 contracts.
4. Call get_code_intelligence_details to inspect source evidence, entity changes and potential code impacts. Pass entity_id to include dependency information; max_hops limits change-impact traversal only.
5. Modify source and call index_project again in the same running server. A subsequent inspection compares the new entity snapshot with the previous one.

Inspection returns a run_id and logs counts without logging source snippets or memory contents. Source snippets are available in the explicit tool result as evidence. Dependency and impact results are inputs for later verification, not proof that any memory is invalid. This integration does not create, rewrite or change the lifecycle status of Member 2 memories.

Legacy CodeIntelligence services can still index and retrieve code. They receive an explicit unsupported-capability error if an integration consumer requests the optional insights interface.

## Verified boundaries and limitations

Entity extraction remains Python-only. Other recognized source languages are scanned but skipped. Entity snapshots remain in memory, and the first index reports existing entities as added. Restarting the MCP server loses the previous snapshot. Running projectmind index in a separate CLI process does not populate a different running MCP server; use the server's index_project tool for that session.

Git change tracking compares committed refs against HEAD. Uncommitted/staged changes are not part of that Git API, although reindexing reads current source files. Deleted entities cannot be assigned historical dependents because the old dependency graph is not retained. Code search is name-based rather than semantic; Member 3's optional retrieval layers remain separate.

Member 2's verification must decide whether affected evidence makes a memory stale, contradicted or review-required. Impact detection alone must not cause lifecycle transitions.

## Member 2 next integration stage

The supplied handoff reports models, SQLite persistence, validation, evidence, temporal fields and impact-analysis foundations. The fetched member2-memory-integration branch remains at 1c17046 and contains no newer unmerged commit. The handoff's newer ChangeEvent and ChangeImpactAnalyzer work is not present in the fetched memory package and must be pushed or supplied before it can be integrated and tested.

Remaining coordination includes project constitution population, knowledge/decision extraction, scoring, verification and auditing, safe lifecycle evolution, ChangeEvent mapping, evidence-to-memory association, dependency expansion, persisted audit history, and end-to-end tests. Some foundation models and repository operations already exist on main; this list is a verification/integration backlog, not a claim that all underlying components are absent.

The new optional insights interface supplies the graph and evidence boundary needed for that stage. Automatic verification and audit history are deliberately outside this Member 1 integration.

## Member 3 repository status

Member 3 has pushed semantic retrieval, service integration, Qdrant storage, cross-encoder reranking and context optimization branches. Those branches are ancestors of fetched main at 8f9296b, whose latest merge is PR 5 from member3-context-optimization. The latest context commit is dc512a4. This verifies pushed/merged source status; it does not establish a configured external Qdrant service or downloaded embedding model.

## Verification

The merge baseline passed the reported 68 Member 1 tests and the full 172-test suite. Added platform tests cover real Member 1 indexing, Member 3 context retrieval, evidence/graph/change inspection, unchanged Member 2 memory state, legacy-contract compatibility, configured root/database selection, and MCP protocol transport.

Ruff and formatting checks pass. Explicit Member 1/core/platform type checking with follow-imports=silent passes across 29 files. The normal broader MyPy command also traverses Member 3's semantic module and still reports eight existing typing errors there; the workflow currently treats that step as non-blocking. Those errors are separate from this integration and were not hidden by changing the CI configuration.

Final local verification on 2 December 2026: 178 tests passed on Python 3.11.9 and Python 3.12.12. Ruff lint and formatting passed across all source/test files. The wheel and source archive built successfully and passed Twine checks. CLI help, init, real source indexing and doctor passed on both versions. These are local Windows results; hosted CI is a separate verification step.
