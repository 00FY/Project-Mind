"""Member 4 integration tests using real Member 1, 2 and 3 implementations."""

from pathlib import Path

import pytest
from projectmind.code_intelligence.service import CodeIntelligenceService
from projectmind.core.interfaces import ProjectMindCore, get_core, set_core
from projectmind.memory.enums import MemoryStatus, MemoryType
from projectmind.memory.models import Memory, utc_now
from projectmind.memory.project_memory import SQLiteProjectMemory
from projectmind.memory.repository import MemoryRepository
from projectmind.platform.config.settings import load_settings
from projectmind.platform.mcp.server import create_server
from projectmind.retrieval.service import RetrievalService

from tests.test_mcp import _get_tool


@pytest.fixture()
def integrated_project(project_dir: Path, monkeypatch):
    monkeypatch.chdir(project_dir)
    load_settings(project_dir / "projectmind.toml")
    source = project_dir / "logic.py"
    source.write_text(
        "def helper():\n    return 1\n\ndef caller():\n    return helper()\n", encoding="utf-8"
    )
    code = CodeIntelligenceService(project_dir)
    with MemoryRepository(project_dir / ".projectmind" / "projectmind.db") as repository:
        now = utc_now()
        repository.create_memory(
            Memory(
                id="fact-1",
                type=MemoryType.FACT,
                content="Helper is used by caller",
                created_at=now,
                updated_at=now,
            )
        )
        memory = SQLiteProjectMemory(repository)
        retrieval = RetrievalService(code_intelligence=code, project_memory=memory)
        core = ProjectMindCore(
            code_intelligence=code, project_memory=memory, context_retriever=retrieval
        )
        set_core(core)
        yield source, code, core, create_server()


def test_mcp_indexes_real_code_and_supplies_member3_context(integrated_project):
    _, code, core, server = integrated_project
    result = _get_tool(server, "index_project")()
    assert result["files_indexed"] == 1
    assert result["errors"] == []
    report = _get_tool(server, "get_code_intelligence_details")()
    assert report["evidence"]
    assert report["memory_verification_required"] is True
    assert report["run_id"]
    assert all(item["body_hash"] and item["snippet"] for item in report["evidence"])
    chunks = _get_tool(server, "get_relevant_code")(query="How does helper work?")
    assert any("def helper" in chunk["content"] for chunk in chunks)
    context = _get_tool(server, "get_project_context")(task="helper", token_budget=2000)
    assert context["code_chunks"]
    assert context["token_count"] <= 2000
    assert core.code_insights is code


def test_change_inspection_exposes_graph_without_invalidating_memory(integrated_project):
    source, code, core, server = integrated_project
    index = _get_tool(server, "index_project")
    inspect = _get_tool(server, "get_code_intelligence_details")
    index()
    helper = next(entity for entity in code.entities if entity.name == "helper")
    original_graph = core.code_insights.get_dependency_graph()
    source.write_text(
        "def helper():\n    return 2\n\ndef caller():\n    return helper()\n", encoding="utf-8"
    )
    index()
    report = inspect(entity_id=helper.entity_id, max_hops=1)
    assert any(
        change["entity_id"] == helper.entity_id and change["change_type"] == "modified"
        for change in report["entity_changes"]
    )
    dependents = report["dependency_analysis"]["direct_dependents"]
    assert any(entity["name"] == "caller" for entity in dependents)
    assert any(
        impact["changed_entity_id"] == helper.entity_id for impact in report["change_impacts"]
    )
    assert core.project_memory.repository.get_memory("fact-1").status == MemoryStatus.ACTIVE
    # An earlier graph remains an independent snapshot after reindexing.
    assert original_graph.get_dependents(helper.entity_id)


def test_inspection_requires_indexing_and_valid_depth(integrated_project):
    _, _, _, server = integrated_project
    inspect = _get_tool(server, "get_code_intelligence_details")
    with pytest.raises(RuntimeError, match="index_project"):
        inspect()
    with pytest.raises(ValueError, match="max_hops"):
        inspect(max_hops=0)


def test_legacy_code_services_remain_supported(stub_core):
    assert stub_core.code_intelligence
    with pytest.raises(RuntimeError, match="does not support"):
        _ = stub_core.code_insights


def test_core_uses_configured_root_and_database(tmp_path: Path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    (target / ".projectmind").mkdir()
    config = tmp_path / "projectmind.toml"
    config.write_text(
        '[project]\nroot = "'
        + target.as_posix()
        + '"\n[database]\npath = ".projectmind/custom.db"\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    load_settings(config)
    core = get_core()
    assert core.code_intelligence.project_root == target
    assert Path(core.project_memory.repository.db_path) == target / ".projectmind/custom.db"
    core.project_memory.repository.close()


@pytest.mark.asyncio
async def test_member1_tools_over_mcp_transport(integrated_project):
    from fastmcp import Client

    _, _, _, server = integrated_project
    async with Client(server) as client:
        tools = {tool.name for tool in await client.list_tools()}
        assert {"index_project", "get_code_intelligence_details", "get_project_context"} <= tools
        result = await client.call_tool("index_project", {})
        assert not result.is_error
        assert result.structured_content["files_indexed"] == 1
        details = await client.call_tool("get_code_intelligence_details", {})
        assert details.structured_content["evidence"]
        assert details.structured_content["memory_verification_required"] is True
