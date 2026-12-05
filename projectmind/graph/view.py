"""Readable labels and display controls for Graphify's interactive HTML export.

The underlying graph IDs, evidence and query labels are unchanged. This adapter
operates on a copy for display and never modifies the installed Graphify package.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

import networkx as nx


def display_nodes(graph: nx.Graph) -> dict[str, dict[str, Any]]:
    """Qualify methods and repeated names; rank project symbols ahead of imports."""
    owners = {}
    for source, target, data in graph.edges(data=True):
        if data.get("relation") == "method":
            owners[target] = str(graph.nodes[source].get("label", source)).strip(".()")

    names = {}
    for node_id, data in graph.nodes(data=True):
        label = str(data.get("label", node_id))
        if node_id in owners:
            label = f"{owners[node_id]}.{label.lstrip('.')}"
        names[node_id] = label
    repeats = Counter(names.values())

    result: dict[str, dict[str, Any]] = {}
    degrees = dict(graph.degree())
    for node_id, data in graph.nodes(data=True):
        name = names[node_id]
        source = str(data.get("source_file") or "").replace("\\", "/")
        rationale = data.get("file_type") == "rationale"
        local = bool(source) and data.get("file_type") == "code"
        file_node = local and str(data.get("label")) in {source, PurePosixPath(source).name}
        symbol = local and (bool(data.get("_callable")) or file_node)
        if file_node:
            name = source
        elif source and repeats[names[node_id]] > 1:
            location = str(data.get("source_location") or "")
            name = f"{name}\n{source}{':' + location if location else ''}"

        # A display heuristic, not an assertion of architectural importance.
        score = min(degrees[node_id], 30) + (12 if data.get("_callable_class") else 4)
        copied = any(
            part in {"results", "replication-preflight"} for part in PurePosixPath(source).parts
        )
        if source.startswith("src/") and not copied:
            score += 10
        if copied or source.startswith("tests/"):
            score -= 8
        result[str(node_id)] = {
            "label": name,
            "title": f"{name}\n{source}\n{data.get('source_location', '')}".strip(),
            "symbol": symbol,
            "project": local and not rationale,
            "score": score if symbol else -1,
        }

    important = sorted(
        (key for key, value in result.items() if value["symbol"]),
        key=lambda key: (-result[key]["score"], key),
    )[:40]
    for key, value in result.items():
        value["important"] = key in important
    return result


_CONTROLS = """
  <div id="projectmind-label-controls" style="padding:12px;border-bottom:1px solid var(--border)">
    <label for="projectmind-label-mode" style="display:block;margin-bottom:6px;font-size:13px">Node labels</label>
    <select id="projectmind-label-mode" style="width:100%;padding:7px;background:var(--bg);color:var(--text);border:1px solid var(--input-border);border-radius:6px">
      <option value="important">Key project nodes</option>
      <option value="symbols">All project symbols</option>
      <option value="all">Every node</option>
      <option value="selected">Selected or hovered only</option>
    </select>
    <div style="font-size:11px;color:var(--text-3);margin-top:7px;line-height:1.5">Hover or click any node for its name and source. Use search to find a symbol.</div>
  </div>
"""

_SCRIPT = """
<script id="projectmind-label-script">
(() => {
  const metadata = __PROJECTMIND_DISPLAY_NODES__;
  const selector = document.getElementById('projectmind-label-mode');
  let hovered = null;
  let selected = new Set();
  function applyLabels() {
    const mode = selector.value;
    nodesDS.update(RAW_NODES.map(node => {
      const info = metadata[String(node.id)];
      if (!info) return {id: node.id}; // Graphify may aggregate large graphs.
      const active = hovered === node.id || selected.has(node.id);
      const visible = active || mode === 'all' ||
        (mode === 'symbols' && info.symbol) || (mode === 'important' && info.important);
      return {id: node.id, title: info.title, font: Object.assign({}, node.font, {
        size: visible ? (active ? 17 : 14) : 0,
        color: themeLabelColor, strokeWidth: 3,
        strokeColor: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()
      })};
    }));
  }
  selector.addEventListener('change', applyLabels);
  network.on('hoverNode', event => { hovered = event.node; applyLabels(); });
  network.on('blurNode', () => { hovered = null; applyLabels(); });
  network.on('selectNode', event => { selected = new Set(event.nodes); applyLabels(); });
  network.on('deselectNode', event => { selected = new Set(event.nodes); applyLabels(); });
  // Keep label outlines readable after the built-in theme control changes.
  new MutationObserver(applyLabels).observe(document.documentElement,
    {attributes: true, attributeFilter: ['data-theme']});
  network.setOptions({nodes: {scaling: {label: {drawThreshold: 0}}}});
  applyLabels();
})();
</script>
"""


def export_html(graph: nx.Graph, communities: dict, output_path: Path) -> bool:
    """Call the pinned upstream exporter, then add ProjectMind display controls."""
    from graphify.export import to_html

    metadata = display_nodes(graph)
    visual = graph.copy()
    for node_id in visual:
        visual.nodes[node_id]["label"] = metadata[str(node_id)]["label"]
    if not to_html(visual, communities, str(output_path)):
        return False
    html = output_path.read_text(encoding="utf-8")
    if '<div id="search-wrap">' not in html or "const nodesDS =" not in html:
        raise RuntimeError("Graphify HTML format changed; cannot add label controls safely.")
    # Escape '<' so an untrusted source label cannot terminate this script tag.
    payload = json.dumps(metadata, ensure_ascii=True).replace("<", "\\u003c")
    script = _SCRIPT.replace("__PROJECTMIND_DISPLAY_NODES__", payload)
    html = html.replace('<div id="search-wrap">', _CONTROLS + '<div id="search-wrap">', 1)
    html = html.replace("</body>", script + "\n</body>", 1)
    output_path.write_text(html, encoding="utf-8")
    return True
