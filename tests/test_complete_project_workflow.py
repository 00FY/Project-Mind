"""Exercise all four members together using real local services."""

import json
from datetime import UTC, datetime

import pytest
from click.testing import CliRunner
from fastmcp import Client
from projectmind.core.interfaces import get_core, set_core
from projectmind.core.workflows import (
    analyze_changes,
    index_and_learn,
    remember_decision,
    set_constitution,
)
from projectmind.memory.enums import MemoryStatus
from projectmind.platform.cli.main import cli
from projectmind.platform.config.settings import reset_settings
from projectmind.platform.mcp.server import create_server


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "auth.py").write_text("def authenticate():\n    return True\n", encoding="utf-8")
    (tmp_path / "design.md").write_text("Use SQLite for local storage.\n", encoding="utf-8")
    runner = CliRunner()
    assert runner.invoke(cli, ["init", "--name", "workflow"]).exit_code == 0
    reset_settings()
    set_core(None)
    core = get_core()
    yield tmp_path, core
    core.project_memory.repository.close()


def event():
    return {
        "schema_version": 1,
        "commit": "test-commit",
        "file": "auth.py",
        "change": "MODIFIED",
        "committed_at": datetime.now(UTC).isoformat(),
        "affected_symbols": [],
    }


def test_index_persists_memory_and_is_idempotent(project):
    root, core = project
    index_and_learn(core, str(root))
    repository = core.project_memory.repository
    first = repository.list_memories()
    assert first
    assert all(
        repository.get_evidence(ref).content_hash for memory in first for ref in memory.evidence
    )
    index_and_learn(core, str(root))
    assert {m.id for m in repository.list_memories()} == {m.id for m in first}
    assert core.context_retriever.get_context("authenticate", 1000).code_chunks
    repository.close()
    set_core(None)
    reopened = get_core()
    assert reopened.project_memory.search_knowledge("authenticate")
    reopened.project_memory.repository.close()


def test_impact_requires_verification_and_history_survives(project):
    root, core = project
    index_and_learn(core, str(root))
    repository = core.project_memory.repository
    (root / "auth.py").write_text("def authenticate():\n    return False\n", encoding="utf-8")
    index_and_learn(core, str(root))
    report = analyze_changes(core, [event()])
    assert report["reports"][0]["impacted"]
    assert all(m.status == MemoryStatus.ACTIVE for m in repository.list_memories())
    verified = analyze_changes(core, [event()], verify=True)
    assert verified["verification"]
    assert any(m.status == MemoryStatus.NEEDS_REVIEW for m in repository.list_memories())
    context = core.context_retriever.get_context("authenticate", 1000)
    assert not context.knowledge_items
    assert any(w.category == "memory" for w in context.warnings)
    assert len(repository.list_audit_runs()) == 2
    core.project_memory.audit_memory()
    assert len(repository.list_audit_runs()) == 3


def test_constitution_and_decision_replacement(project):
    _, core = project
    set_constitution(core, {"goal": "Local project memory", "constraints": ["Keep storage local"]})
    assert core.project_memory.get_project_summary().goals == ["Local project memory"]
    first = remember_decision(core, "database", "Use SQLite", "design.md", "Local operation")
    assert first["action"] == "ADD"
    pending = remember_decision(core, "database", "Use PostgreSQL", "design.md")
    assert pending["requires_review"]
    replaced = remember_decision(core, "database", "Use PostgreSQL", "design.md", replace=True)
    assert replaced["action"] == "SUPERSEDE"
    assert (
        core.project_memory.repository.get_memory(first["memory_id"]).status
        == MemoryStatus.HISTORICAL
    )
    assert core.project_memory.repository.list_transition_logs(first["memory_id"])


@pytest.mark.asyncio
async def test_mcp_exposes_complete_workflow(project):
    async with Client(create_server()) as client:
        tools = {tool.name for tool in await client.list_tools()}
        assert {
            "remember_project_decision",
            "set_project_constitution",
            "analyze_memory_changes",
            "get_memory_history",
        } <= tools
        indexed = await client.call_tool("index_project", {})
        assert indexed.structured_content["files_indexed"] == 1
        saved = await client.call_tool(
            "set_project_constitution", {"constitution": {"goal": "Test MCP"}}
        )
        assert saved.structured_content["version"] == 1
        report = await client.call_tool("analyze_memory_changes", {"events": [event()]})
        assert report.structured_content["reports"]
        history = await client.call_tool("get_memory_history", {})
        assert history.structured_content["audit_runs"]


def test_cli_constitution_and_decision(project):
    root, _ = project
    (root / "constitution.json").write_text(json.dumps({"goal": "CLI project"}), encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(cli, ["constitution", "--file", "constitution.json"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(
        cli,
        [
            "remember",
            "--subject",
            "database",
            "--content",
            "Use SQLite",
            "--evidence-file",
            "design.md",
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["action"] == "ADD"
    result = runner.invoke(cli, ["history"])
    assert result.exit_code == 0
