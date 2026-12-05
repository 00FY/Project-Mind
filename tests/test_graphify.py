"""Graph adapter contracts plus real optional-dependency integration tests."""

import builtins
import importlib.util
import json
from hashlib import sha256

import pytest
from click.testing import CliRunner
from fastmcp import Client
from projectmind.code_intelligence.service import CodeIntelligenceService
from projectmind.core.interfaces import get_core, set_core
from projectmind.core.workflows import index_and_learn
from projectmind.graph.service import GraphifyService
from projectmind.platform.cli.main import cli
from projectmind.platform.config.settings import load_settings, reset_settings
from projectmind.platform.mcp.server import create_server
from projectmind.retrieval.service import RetrievalService

HAS_GRAPHIFY = importlib.util.find_spec("graphify") is not None
real_graphify = pytest.mark.skipif(not HAS_GRAPHIFY, reason="Install projectmind[graph]")


@pytest.fixture
def saved_graph(tmp_path):
    (tmp_path / "api.py").write_text(
        "from storage import fetch_user\n\ndef login():\n    return fetch_user()\n",
        encoding="utf-8",
    )
    (tmp_path / "storage.py").write_text("def fetch_user():\n    return 42\n", encoding="utf-8")
    service = GraphifyService(tmp_path, tmp_path / ".projectmind")
    service.output_dir.mkdir(parents=True)
    data = {
        "nodes": [
            {"id": "login", "label": "login", "source_file": "api.py", "source_location": "L3"},
            {
                "id": "fetch",
                "label": "fetch_user",
                "source_file": "storage.py",
                "source_location": "L1",
            },
        ],
        "links": [
            {
                "source": "login",
                "target": "fetch",
                "relation": "calls",
                "confidence": "EXTRACTED",
                "source_file": "api.py",
                "source_location": "L4",
            }
        ],
        "projectmind": {
            "schema_version": 1,
            "root": str(tmp_path),
            "files": {
                name: sha256((tmp_path / name).read_bytes()).hexdigest()
                for name in ("api.py", "storage.py")
            },
            "built_at": "2026-12-05T00:00:00+00:00",
            "graphify_version": "fixture",
            "scope": "test fixture",
            "html_available": False,
        },
    }
    service.graph_path.write_text(json.dumps(data), encoding="utf-8")
    return service


def test_persisted_graph_query_and_directed_path(saved_graph):
    reopened = GraphifyService(saved_graph.root, saved_graph.output_dir.parent)
    result = reopened.query("login")
    assert {node["id"] for node in result["nodes"]} == {"login", "fetch"}
    assert result["edges"][0]["relation"] == "calls"
    assert reopened.path("login", "fetch_user")["found"]
    assert not reopened.path("fetch_user", "login")["found"]


@pytest.mark.parametrize("change", ["modify", "add", "delete"])
def test_stale_graph_is_not_used(saved_graph, change):
    root = saved_graph.root
    if change == "modify":
        (root / "storage.py").write_text("def fetch_user():\n    return 43\n")
    elif change == "add":
        (root / "new.py").write_text("def another():\n    pass\n")
    else:
        (root / "storage.py").unlink()
    assert saved_graph.status()["stale"]
    with pytest.raises(RuntimeError, match="stale"):
        saved_graph.query("login")
    with pytest.raises(RuntimeError, match="stale"):
        saved_graph.path("login", "fetch")


def test_retrieval_adds_nonlexical_graph_neighbor_and_obeys_budget(saved_graph):
    service = RetrievalService(graph_service=saved_graph)
    context = service.get_context("login", token_budget=1000)
    assert {chunk.file_path for chunk in context.code_chunks} == {"api.py", "storage.py"}
    assert context.token_count <= 1000
    assert "Graphify supplied" in context.retrieval_notes
    with pytest.raises(ValueError, match="required task warnings"):
        service.get_context("login", 0)
    assert not service.get_context("login", 1000, include_code=False).code_chunks


def test_stale_retrieval_falls_back_with_visible_note(saved_graph):
    (saved_graph.root / "storage.py").write_text("# changed\n")
    service = RetrievalService(
        code_intelligence=CodeIntelligenceService(saved_graph.root), graph_service=saved_graph
    )
    context = service.get_context("login", 1000)
    assert context.code_chunks
    assert "Graphify skipped" in context.retrieval_notes
    assert "stale" in context.retrieval_notes


def test_graph_cannot_cross_project_roots(saved_graph, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    service = GraphifyService(other, saved_graph.output_dir.parent)
    with pytest.raises(RuntimeError, match="another project"):
        service.query("login")


def test_exclusions(saved_graph):
    secret = saved_graph.root / "secrets"
    secret.mkdir()
    (secret / "credentials.py").write_text("TOKEN = 'not-real'\n")
    (saved_graph.root / ".env.py").write_text("TOKEN = 'not-real'\n")
    ignored = saved_graph.root / "copied"
    ignored.mkdir()
    (ignored / "copy.py").write_text("# copied\n")
    saved_graph.exclude_patterns = ["**/copied/**"]
    assert {path.name for path in saved_graph._files()} == {"api.py", "storage.py"}


def test_missing_dependency_has_install_hint(saved_graph, monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.startswith("graphify"):
            raise ImportError("not installed")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    with pytest.raises(RuntimeError, match=r"\[graph\]"):
        saved_graph.build()
    assert saved_graph.query("login")["nodes"]  # Saved queries do not require Graphify.


def test_ambiguous_labels_require_exact_id(saved_graph):
    data = json.loads(saved_graph.graph_path.read_text())
    data["nodes"].append({"id": "other-login", "label": "login"})
    saved_graph.graph_path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="ambiguous"):
        saved_graph.path(".login()", "fetch_user")


def test_invalid_graph_reports_error(saved_graph):
    saved_graph.graph_path.write_text('{"nodes": []}')
    with pytest.raises(RuntimeError, match="Cannot read"):
        saved_graph.status()


def test_graph_nodes_cannot_read_unindexed_files(saved_graph):
    (saved_graph.root / "private.txt").write_text("private text")
    data = json.loads(saved_graph.graph_path.read_text())
    data["nodes"][1]["source_file"] = "private.txt"
    saved_graph.graph_path.write_text(json.dumps(data))
    assert {chunk.file_path for chunk in saved_graph.related_code("login")} == {"api.py"}


@pytest.mark.parametrize("hops,limit", [(-1, 10), (4, 10), (1, 0), (1, 101)])
def test_graph_query_limits(saved_graph, hops, limit):
    with pytest.raises(ValueError):
        saved_graph.query("login", hops, limit)


def test_cli_saved_graph_commands(saved_graph, monkeypatch):
    monkeypatch.chdir(saved_graph.root)
    runner = CliRunner()
    result = runner.invoke(cli, ["graph", "query", "login"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["edges"][0]["relation"] == "calls"
    result = runner.invoke(cli, ["graph", "path", "login", "fetch_user"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["found"]


@real_graphify
def test_real_build_preserves_calls_and_rebuild_prunes_deleted_files(saved_graph):
    status = saved_graph.build()
    assert status["available"] and not status["stale"]
    assert status["html_path"]
    data = json.loads(saved_graph.graph_path.read_text())
    assert any(edge["relation"] == "calls" for edge in data["links"])
    assert all(
        not str(node.get("source_file", "")).startswith(str(saved_graph.root))
        for node in data["nodes"]
    )
    (saved_graph.root / "storage.py").unlink()
    rebuilt = saved_graph.build()
    assert not rebuilt["stale"] and rebuilt["files"] == 1
    assert (
        "storage.py" not in json.loads(saved_graph.graph_path.read_text())["projectmind"]["files"]
    )


@real_graphify
def test_failed_build_preserves_saved_graph(saved_graph, monkeypatch):
    import graphify.extract

    before = saved_graph.graph_path.read_bytes()

    def fail(*args, **kwargs):
        raise RuntimeError("extraction failed")

    monkeypatch.setattr(graphify.extract, "extract", fail)
    with pytest.raises(RuntimeError, match="extraction failed"):
        saved_graph.build()
    assert saved_graph.graph_path.read_bytes() == before


@real_graphify
def test_empty_extraction_does_not_overwrite_graph(saved_graph, monkeypatch):
    import graphify.extract

    before = saved_graph.graph_path.read_bytes()
    monkeypatch.setattr(
        graphify.extract, "extract", lambda *args, **kwargs: {"nodes": [], "edges": []}
    )
    with pytest.raises(RuntimeError, match="no nodes"):
        saved_graph.build()
    assert saved_graph.graph_path.read_bytes() == before


@real_graphify
def test_deleting_all_source_files_produces_empty_current_graph(saved_graph):
    (saved_graph.root / "api.py").unlink()
    (saved_graph.root / "storage.py").unlink()
    status = saved_graph.build()
    assert status["files"] == 0 and status["nodes"] == 0
    assert not status["stale"]
    assert not saved_graph.query("login")["nodes"]


@real_graphify
def test_index_cli_and_configured_retrieval(saved_graph, monkeypatch):
    monkeypatch.chdir(saved_graph.root)
    runner = CliRunner()
    result = runner.invoke(cli, ["index", "--graphify"])
    assert result.exit_code == 0, result.output
    assert (
        json.loads(saved_graph.graph_path.read_text())["projectmind"]["graphify_version"]
        == "0.9.97"
    )
    (saved_graph.root / "projectmind.toml").write_text("[graph]\nenabled = true\n")
    reset_settings()
    set_core(None)
    core = get_core()
    assert core.graph_service is not None
    assert core.context_retriever.get_context("login", 1500).code_chunks
    assert index_and_learn(core, str(saved_graph.root)).graph_result["available"]
    core.project_memory.repository.close()


@real_graphify
@pytest.mark.asyncio
async def test_mcp_graph_build_query_path_and_context(saved_graph, monkeypatch):
    monkeypatch.chdir(saved_graph.root)
    async with Client(create_server()) as client:
        tools = {tool.name for tool in await client.list_tools()}
        assert {
            "build_project_graph",
            "query_project_graph",
            "get_project_graph_path",
            "get_project_graph_status",
        } <= tools
        built = await client.call_tool("index_project", {"graphify": True})
        assert built.data["graph"]["available"]
        queried = await client.call_tool("query_project_graph", {"query": "login"})
        assert queried.data["nodes"]
        path = await client.call_tool(
            "get_project_graph_path", {"source": "login", "target": "fetch_user"}
        )
        assert path.data["found"]
        context = await client.call_tool(
            "get_project_context", {"task": "login", "token_budget": 1500}
        )
        assert "Graphify supplied" in context.data["retrieval_notes"]
        assert context.data["token_count"] <= 1500
    get_core().project_memory.repository.close()


def test_config_defaults_and_environment(tmp_path, monkeypatch):
    config = tmp_path / "projectmind.toml"
    config.write_text("")
    assert not load_settings(config).graph.enabled
    config.write_text("[graph]\nenabled = true\n")
    assert load_settings(config).graph.enabled
    monkeypatch.setenv("PROJECTMIND_GRAPH_ENABLED", "false")
    assert not load_settings(config).graph.enabled
