"""Display labels stay distinct, source-grounded and under user control."""

import json
import shutil
import subprocess

import networkx as nx
import pytest
from projectmind.graph.view import _SCRIPT, display_nodes, export_html


@pytest.fixture
def graph():
    graph = nx.DiGraph()
    graph.add_node(
        "class",
        label="Encoder",
        file_type="code",
        _callable=True,
        _callable_class=True,
        source_file="src/encoder.py",
        source_location="L2",
    )
    graph.add_node(
        "method",
        label=".fit()",
        file_type="code",
        _callable=True,
        source_file="src/encoder.py",
        source_location="L5",
    )
    graph.add_node(
        "copy",
        label=".fit()",
        file_type="code",
        _callable=True,
        source_file="results/encoder.py",
        source_location="L5",
    )
    graph.add_node("import", label="numpy", file_type="external")
    graph.add_edge("class", "method", relation="method")
    for node in ("class", "method", "copy"):
        graph.add_edge(node, "import", relation="imports")
    return graph


def test_methods_are_qualified_without_changing_graph(graph):
    display = display_nodes(graph)
    assert display["method"]["label"] == "Encoder.fit()"
    assert display["method"]["important"]
    assert not display["import"]["important"]
    assert graph.nodes["method"]["label"] == ".fit()"


def test_repeated_names_include_source_and_line(graph):
    graph.nodes["method"]["label"] = "Encoder"
    graph.remove_edge("class", "method")
    display = display_nodes(graph)
    assert display["class"]["label"] == "Encoder\nsrc/encoder.py:L2"
    assert display["method"]["label"] == "Encoder\nsrc/encoder.py:L5"


def test_label_modes_and_hover_execute_in_javascript(graph):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is used only for this browser-control behavior check")
    payload = json.dumps(display_nodes(graph)).replace("<", "\\u003c")
    script = _SCRIPT.replace("__PROJECTMIND_DISPLAY_NODES__", payload)
    script = script.removeprefix('\n<script id="projectmind-label-script">').removesuffix(
        "\n</script>\n"
    )
    harness = """
const assert = require('node:assert/strict');
const events = {}, changes = {};
const selector = {value: 'important', addEventListener: (name, fn) => changes[name] = fn};
const document = {getElementById: () => selector, documentElement: {}};
const getComputedStyle = () => ({getPropertyValue: () => '#111'});
const MutationObserver = class {observe() {}};
const RAW_NODES = ['class', 'method', 'copy', 'import'].map(id => ({id, font: {size: 0}}));
const state = {};
const nodesDS = {update: updates => updates.forEach(node => state[node.id] = node)};
const themeLabelColor = '#fff';
const network = {on: (name, fn) => events[name] = fn, setOptions() {}};
"""
    assertions = """
assert.equal(state.method.font.size, 14);
assert.equal(state.import.font.size, 0);
selector.value = 'all'; changes.change();
assert.equal(state.import.font.size, 14);
selector.value = 'selected'; changes.change();
assert.equal(state.method.font.size, 0);
events.hoverNode({node: 'method'});
assert.equal(state.method.font.size, 17);
events.blurNode();
assert.equal(state.method.font.size, 0);
events.selectNode({nodes: ['import']});
assert.equal(state.import.font.size, 17);
assert.ok(state.method.title.includes('src/encoder.py'));
"""
    result = subprocess.run(
        [node, "-e", harness + script + assertions], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_real_export_adds_controls_and_escapes_source_names(graph, tmp_path):
    pytest.importorskip("graphify")
    graph.nodes["copy"]["label"] = "</script><script>bad()</script>"
    target = tmp_path / "graph.html"
    assert export_html(graph, {0: list(graph)}, target)
    html = target.read_text(encoding="utf-8")
    assert 'id="projectmind-label-mode"' in html
    assert "All project symbols" in html
    assert "Encoder.fit()" in html
    assert "</script><script>bad()" not in html
    assert graph.nodes["method"]["label"] == ".fit()"
