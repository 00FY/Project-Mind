"""Persistent, source-grounded Graphify graphs for ProjectMind.

Only build() needs the optional dependency. Queries use the exported JSON and
NetworkX. Graph relationships are evidence for exploration, never memory facts
or automatic validity transitions.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import sys
from contextlib import redirect_stdout
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import networkx as nx

from projectmind.code_intelligence.scanner import RepositoryScanner
from projectmind.core.interfaces import CodeChunk

logger = logging.getLogger(__name__)
INSTALL_MESSAGE = 'Graphify is optional. Install it with: pip install -e ".[graph]"'


class GraphifyService:
    """One project-bound, code-only graph, stored under ProjectMind's memory directory."""

    def __init__(
        self,
        project_root: Path | str,
        memory_dir: Path | str,
        exclude_patterns: list[str] | None = None,
    ) -> None:
        self.root = Path(project_root).resolve()
        self.output_dir = Path(memory_dir).resolve() / "graphify"
        self.graph_path = self.output_dir / "graph.json"
        self.exclude_patterns = list(exclude_patterns or [])

    def _excluded(self, path: Path) -> bool:
        relative = path.relative_to(self.root)
        if path.is_symlink() or any(
            part
            in {
                ".git",
                ".venv",
                "venv",
                "node_modules",
                "__pycache__",
                "graphify-out",
                ".projectmind",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
                "secrets",
            }
            for part in relative.parts
        ):
            return True
        if path == self.output_dir.parent or self.output_dir.parent in path.parents:
            return True
        if path.name.startswith(".env"):
            return True
        return any(
            RepositoryScanner._matches_pattern(relative.as_posix(), pattern)
            for pattern in self.exclude_patterns
        )

    def _files(self) -> list[Path]:
        files = []
        for directory, names, filenames in os.walk(self.root, followlinks=False):
            parent = Path(directory)
            names[:] = sorted(name for name in names if not self._excluded(parent / name))
            for name in sorted(filenames):
                path = parent / name
                if (
                    path.suffix.lower() in RepositoryScanner.LANGUAGE_MAP
                    and not self._excluded(path)
                    and path.resolve().is_relative_to(self.root)
                ):
                    files.append(path)
        return sorted(files)

    def _manifest(self) -> dict[str, str]:
        return {
            path.relative_to(self.root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in self._files()
        }

    def build(self) -> dict[str, Any]:
        """Re-extract all selected code (AST cache reused), including deletions.

        Build in a staging directory so failure cannot overwrite the saved graph.
        No LLM, network, document extraction, or global Graphify CLI state is used.
        """
        try:
            from graphify.build import build_from_json
            from graphify.cluster import cluster
            from graphify.export import to_json
            from graphify.extract import extract
        except ImportError as exc:
            raise RuntimeError(INSTALL_MESSAGE) from exc

        self.output_dir.mkdir(parents=True, exist_ok=True)
        manifest = self._manifest()
        files = [self.root / name for name in manifest]
        with TemporaryDirectory(prefix="build-", dir=self.output_dir) as staging:
            stage = Path(staging)
            # Graphify progress belongs on stderr, particularly during MCP stdio.
            with redirect_stdout(sys.stderr):
                extraction = (
                    extract(files, root=self.root, cache_root=self.output_dir, parallel=False)
                    if files
                    else {"nodes": [], "edges": []}
                )
                if files and not extraction.get("nodes"):
                    raise RuntimeError("Graphify extracted no nodes; preserving the saved graph.")
                graph = build_from_json(extraction, root=self.root, directed=True, dedup=False)
                communities = (
                    cluster(graph)
                    if graph.number_of_edges()
                    else {i: [node] for i, node in enumerate(graph.nodes)}
                )
                if not to_json(
                    graph,
                    communities,
                    str(stage / "graph.json"),
                    original_links=extraction["edges"],
                ):
                    raise RuntimeError("Graphify refused to export the graph.")
                from projectmind.graph.view import export_html

                html_written = export_html(graph, communities, stage / "graph.html")
            if manifest != self._manifest():
                raise RuntimeError("Source files changed during graph build. Run indexing again.")
            data = json.loads((stage / "graph.json").read_text(encoding="utf-8"))
            data["projectmind"] = {
                "schema_version": 1,
                "root": str(self.root),
                "files": manifest,
                "built_at": datetime.now(UTC).isoformat(),
                "graphify_version": version("graphifyy"),
                "scope": "code-only AST extraction; no semantic document extraction",
                "html_available": bool(html_written),
            }
            (stage / "graph.json").write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf-8"
            )
            self._validate(data)
            # JSON is the authoritative snapshot. HTML is only an optional export.
            if html_written:
                os.replace(stage / "graph.html", self.output_dir / "graph.html")
            elif (self.output_dir / "graph.html").exists():
                (self.output_dir / "graph.html").unlink()
            os.replace(stage / "graph.json", self.graph_path)
        return self.status()

    def _validate(self, data: dict) -> None:
        if not isinstance(data, dict):
            raise ValueError("Graph must be a JSON object.")
        metadata = data.get("projectmind", {})
        if (
            not isinstance(metadata, dict)
            or metadata.get("schema_version") != 1
            or metadata.get("root") != str(self.root)
            or not isinstance(metadata.get("files"), dict)
        ):
            raise ValueError("Graph belongs to another project or has an unsupported format.")
        nodes, edges = data.get("nodes"), data.get("links")
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise ValueError("Graph must contain nodes and links lists.")
        ids = {node["id"] for node in nodes}
        if len(ids) != len(nodes):
            raise ValueError("Graph contains duplicate node IDs.")
        if any(edge["source"] not in ids or edge["target"] not in ids for edge in edges):
            raise ValueError("Graph contains links with missing endpoints.")

    def _load(self, require_current: bool = True) -> dict:
        try:
            data = json.loads(self.graph_path.read_text(encoding="utf-8"))
            self._validate(data)
            if require_current and data["projectmind"]["files"] != self._manifest():
                raise RuntimeError(
                    "Graph is stale: source files changed. Run projectmind graph build."
                )
            return cast(dict, data)
        except FileNotFoundError as exc:
            raise RuntimeError("No saved graph. Run projectmind graph build first.") from exc
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise RuntimeError(f"Cannot read project graph: {exc}") from exc

    def status(self) -> dict[str, Any]:
        if not self.graph_path.exists():
            return {"available": False, "stale": False, "graph_path": str(self.graph_path)}
        data = self._load(require_current=False)
        metadata = data["projectmind"]
        return {
            "available": True,
            "stale": metadata["files"] != self._manifest(),
            "files": len(metadata["files"]),
            "nodes": len(data["nodes"]),
            "edges": len(data["links"]),
            "built_at": metadata["built_at"],
            "graphify_version": metadata["graphify_version"],
            "scope": metadata["scope"],
            "graph_path": str(self.graph_path),
            "html_path": str(self.output_dir / "graph.html")
            if metadata["html_available"]
            else None,
        }

    @staticmethod
    def _terms(text: str) -> set[str]:
        text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
        return {
            word.lower()
            for word in re.findall(r"[A-Za-z0-9]+", text)
            if len(word) > 2
            and word.lower()
            not in {
                "the",
                "how",
                "does",
                "what",
                "where",
                "from",
                "with",
                "explain",
                "project",
                "code",
                "function",
                "show",
                "this",
                "that",
                "and",
            }
        }

    def _seeds(self, data: dict, query: str) -> list[str]:
        terms = self._terms(query)
        ranked = []
        for node in data["nodes"]:
            label = str(node.get("label", ""))
            score = 3 * len(terms & self._terms(label))
            score += len(terms & self._terms(str(node.get("source_file", ""))))
            if query == node["id"]:
                score += 100
            if score:
                ranked.append((-score, str(node["id"])))
        return [node_id for _, node_id in sorted(ranked)[:5]]

    @staticmethod
    def _network(data: dict) -> nx.MultiDiGraph:
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(node["id"] for node in data["nodes"])
        for edge in data["links"]:
            graph.add_edge(
                edge["source"],
                edge["target"],
                **{
                    key: value
                    for key, value in edge.items()
                    if key not in {"source", "target", "key"}
                },
            )
        return graph

    def query(self, query: str, max_hops: int = 1, limit: int = 20) -> dict[str, Any]:
        """Match graph vocabulary and explore both callers and callees, with bounded output."""
        if not query.strip() or not 0 <= max_hops <= 3 or not 1 <= limit <= 100:
            raise ValueError(
                "Provide a query, max_hops between 0 and 3, and limit between 1 and 100."
            )
        data = self._load()
        seeds = self._seeds(data, query)
        graph = self._network(data).to_undirected()
        selected = list(seeds[:limit])
        frontier = list(selected)
        for _ in range(max_hops):
            following = []
            for node_id in frontier:
                for neighbor in sorted(graph.neighbors(node_id)):
                    if neighbor not in selected and len(selected) < limit:
                        selected.append(neighbor)
                        following.append(neighbor)
            frontier = following
        by_id = {node["id"]: node for node in data["nodes"]}
        return {
            "query": query,
            "seed_ids": seeds,
            "nodes": [by_id[key] for key in selected],
            "edges": [
                edge
                for edge in data["links"]
                if edge["source"] in selected and edge["target"] in selected
            ][:200],
            "traversal": "both directions; edge source/target preserve recorded direction",
            "limitations": "Static relationships are exploration evidence, not proof of runtime behavior.",
        }

    def path(self, source: str, target: str, max_hops: int = 8) -> dict[str, Any]:
        """Return a directed shortest path using exact IDs or unambiguous labels."""
        if not 1 <= max_hops <= 20:
            raise ValueError("max_hops must be between 1 and 20.")
        data = self._load()
        by_id = {node["id"]: node for node in data["nodes"]}

        def resolve(value: str) -> str:
            if value in by_id:
                return value
            matches = [
                node["id"]
                for node in data["nodes"]
                if str(node.get("label", "")).strip(".()").casefold()
                == value.strip(".()").casefold()
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"Node '{value}' is missing or ambiguous. Use an exact ID from graph query. Matches: {matches[:10]}"
                )
            return str(matches[0])

        start, end = resolve(source), resolve(target)
        graph = self._network(data)
        paths = nx.single_source_shortest_path(graph, start, cutoff=max_hops)
        ids = paths.get(end, [])
        edges = [
            edge
            for left, right in zip(ids, ids[1:], strict=False)
            for edge in data["links"]
            if edge["source"] == left and edge["target"] == right
        ]
        return {
            "found": bool(ids),
            "directed": True,
            "nodes": [by_id[key] for key in ids],
            "edges": edges,
            "max_hops": max_hops,
        }

    def related_code(self, query: str, limit: int = 5) -> list[CodeChunk]:
        """Read bounded source windows only after verifying the saved snapshot."""
        if limit < 1:
            return []
        result = self.query(query, max_hops=1, limit=30)
        manifest = self._load()["projectmind"]["files"]
        chunks: list[CodeChunk] = []
        seen = set()
        for node in result["nodes"]:
            if node.get("file_type") == "rationale":
                continue  # Comments are useful graph nodes, not separate code windows.
            relative = str(node.get("source_file", ""))
            path = (self.root / relative).resolve()
            if (
                relative not in manifest
                or not path.is_relative_to(self.root)
                or self._excluded(path)
            ):
                continue
            location = re.fullmatch(r"L(\d+)(?:[-:]L?(\d+))?", str(node.get("source_location", "")))
            if not location or not path.is_file():
                continue
            content = path.read_bytes()
            if sha256(content).hexdigest() != manifest[relative]:
                raise RuntimeError("Graph source changed during retrieval. Rebuild the graph.")
            source = content.decode("utf-8", errors="replace")
            lines = source.splitlines()
            start = int(location[1])
            end = min(start + 39, len(lines))
            if path.suffix == ".py":
                try:
                    definitions = [
                        item
                        for item in ast.walk(ast.parse(source))
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                        and item.lineno == start
                    ]
                    if definitions:
                        end = min(definitions[0].end_lineno or end, start + 79)
                except SyntaxError:
                    pass
            identity = (relative, start)
            if not 1 <= start <= end or identity in seen:
                continue
            seen.add(identity)
            seed = node["id"] in result["seed_ids"]
            chunks.append(
                CodeChunk(
                    file_path=relative,
                    start_line=start,
                    end_line=end,
                    content="\n".join(lines[start - 1 : end]),
                    language=RepositoryScanner.LANGUAGE_MAP.get(path.suffix.lower(), "unknown"),
                    relevance_score=0.8 if seed else 0.5,
                    summary=f"Graphify {'match' if seed else 'neighbor'}: {node.get('label', node['id'])}",
                )
            )
            if len(chunks) >= limit:
                break
        return chunks
