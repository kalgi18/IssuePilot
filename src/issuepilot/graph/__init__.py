"""Repository dependency graph built from imports and symbols (NetworkX)."""

from __future__ import annotations

import ast
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import networkx as nx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db.models import CodeChunk, Dependency, Repository, Symbol

logger = logging.getLogger(__name__)

EdgeType = Literal["import", "call", "inherit", "test"]


@dataclass
class GraphEdge:
    source_symbol: str
    source_file: str
    target_symbol: str | None
    target_file: str | None
    edge_type: EdgeType


def _module_name_from_path(relative_path: str) -> str:
    p = relative_path.replace("\\", "/")
    if p.endswith(".py"):
        p = p[:-3]
    return p.replace("/", ".")


def extract_python_import_edges(relative_path: str, source: str) -> list[GraphEdge]:
    edges: list[GraphEdge] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return edges

    module = _module_name_from_path(relative_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                edges.append(
                    GraphEdge(
                        source_symbol=module,
                        source_file=relative_path,
                        target_symbol=alias.name,
                        target_file=None,
                        edge_type="import",
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                target = f"{mod}.{alias.name}" if mod else alias.name
                edges.append(
                    GraphEdge(
                        source_symbol=module,
                        source_file=relative_path,
                        target_symbol=target,
                        target_file=None,
                        edge_type="import",
                    )
                )
        elif isinstance(node, ast.ClassDef):
            for base in node.bases:
                base_name = ast.unparse(base) if hasattr(ast, "unparse") else getattr(base, "id", None)
                if base_name:
                    edges.append(
                        GraphEdge(
                            source_symbol=node.name,
                            source_file=relative_path,
                            target_symbol=base_name,
                            target_file=None,
                            edge_type="inherit",
                        )
                    )
    return edges


def infer_test_edges(file_path: str, symbols: list[str]) -> list[GraphEdge]:
    """Heuristic: tests/test_foo.py relates to foo symbols / src/foo.py."""
    path = file_path.replace("\\", "/").lower()
    if not (path.startswith("tests/") or "/test_" in path or path.startswith("test/")):
        return []
    edges: list[GraphEdge] = []
    stem = Path(file_path).stem
    if stem.startswith("test_"):
        target = stem[len("test_") :]
        for sym in symbols:
            edges.append(
                GraphEdge(
                    source_symbol=stem,
                    source_file=file_path,
                    target_symbol=sym if target in sym.lower() else target,
                    target_file=None,
                    edge_type="test",
                )
            )
    return edges


class DependencyGraph:
    def __init__(self) -> None:
        self.graph = nx.DiGraph()

    def add_edge(self, edge: GraphEdge) -> None:
        src = f"{edge.source_file}::{edge.source_symbol}"
        tgt_sym = edge.target_symbol or "unknown"
        tgt = f"{edge.target_file or ''}::{tgt_sym}"
        self.graph.add_node(src, file=edge.source_file, symbol=edge.source_symbol)
        self.graph.add_node(tgt, file=edge.target_file, symbol=edge.target_symbol)
        self.graph.add_edge(src, tgt, edge_type=edge.edge_type)

    def neighbors(
        self,
        file_path: str,
        symbol: str | None,
        *,
        direction: Literal["out", "in", "both"] = "both",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        key = f"{file_path}::{symbol or _module_name_from_path(file_path)}"
        results: list[dict[str, Any]] = []
        if key not in self.graph:
            # fuzzy: any node with matching file+symbol
            candidates = [
                n
                for n, data in self.graph.nodes(data=True)
                if data.get("file") == file_path
                and (symbol is None or data.get("symbol") == symbol)
            ]
            if not candidates:
                return []
            key = candidates[0]

        nodes: list[str] = []
        if direction in {"out", "both"}:
            nodes.extend(self.graph.successors(key))
        if direction in {"in", "both"}:
            nodes.extend(self.graph.predecessors(key))

        for n in nodes[:limit]:
            data = self.graph.nodes[n]
            edge_data = {}
            if self.graph.has_edge(key, n):
                edge_data = self.graph.edges[key, n]
            elif self.graph.has_edge(n, key):
                edge_data = self.graph.edges[n, key]
            results.append(
                {
                    "node": n,
                    "file": data.get("file"),
                    "symbol": data.get("symbol"),
                    "edge_type": edge_data.get("edge_type"),
                }
            )
        return results

    def subgraph_payload(self, seed_nodes: list[str], radius: int = 1) -> dict[str, Any]:
        nodes: set[str] = set()
        for seed in seed_nodes:
            if seed not in self.graph:
                continue
            nodes.add(seed)
            nodes.update(nx.single_source_shortest_path_length(self.graph, seed, cutoff=radius))
            # also inbound
            rev = self.graph.reverse(copy=False)
            nodes.update(nx.single_source_shortest_path_length(rev, seed, cutoff=radius))

        sub = self.graph.subgraph(nodes).copy()
        return {
            "nodes": [
                {
                    "id": n,
                    "file": data.get("file"),
                    "symbol": data.get("symbol"),
                }
                for n, data in sub.nodes(data=True)
            ],
            "edges": [
                {
                    "source": u,
                    "target": v,
                    "edge_type": data.get("edge_type"),
                }
                for u, v, data in sub.edges(data=True)
            ],
        }


async def build_and_store_graph(db: AsyncSession, repo: Repository) -> dict[str, Any]:
    """Build import/inherit/test edges from indexed Python chunks and persist."""
    await db.execute(delete(Dependency).where(Dependency.repository_id == repo.id))

    result = await db.execute(select(CodeChunk).where(CodeChunk.repository_id == repo.id))
    chunks = list(result.scalars().all())

    # Prefer module-level / full-file content for imports.
    by_file: dict[str, str] = {}
    symbols_by_file: dict[str, list[str]] = {}
    for ch in chunks:
        symbols_by_file.setdefault(ch.file_path, [])
        if ch.symbol:
            symbols_by_file[ch.file_path].append(ch.symbol)
        if ch.language != "python":
            continue
        prev = by_file.get(ch.file_path, "")
        if len(ch.content) > len(prev):
            by_file[ch.file_path] = ch.content

    graph = DependencyGraph()
    edge_count = 0
    for path, source in by_file.items():
        edges = extract_python_import_edges(path, source)
        edges.extend(infer_test_edges(path, symbols_by_file.get(path, [])))
        for edge in edges:
            graph.add_edge(edge)
            db.add(
                Dependency(
                    repository_id=repo.id,
                    source_symbol=edge.source_symbol,
                    source_file=edge.source_file,
                    target_symbol=edge.target_symbol,
                    target_file=edge.target_file,
                    edge_type=edge.edge_type,
                )
            )
            edge_count += 1

    await db.flush()
    return {
        "dependencies": edge_count,
        "nodes": graph.graph.number_of_nodes(),
        "edges": graph.graph.number_of_edges(),
    }


async def load_graph_from_db(db: AsyncSession, repository_id: int) -> DependencyGraph:
    graph = DependencyGraph()
    result = await db.execute(
        select(Dependency).where(Dependency.repository_id == repository_id)
    )
    for dep in result.scalars().all():
        graph.add_edge(
            GraphEdge(
                source_symbol=dep.source_symbol,
                source_file=dep.source_file,
                target_symbol=dep.target_symbol,
                target_file=dep.target_file,
                edge_type=dep.edge_type,  # type: ignore[arg-type]
            )
        )
    return graph


def expand_candidates_with_graph(
    graph: DependencyGraph,
    candidates: list[Any],
    *,
    limit_per: int = 5,
) -> list[dict[str, Any]]:
    expansions: list[dict[str, Any]] = []
    for cand in candidates[:10]:
        file_path = getattr(cand, "file_path", None) or cand.get("file_path")
        symbol = getattr(cand, "symbol", None) if not isinstance(cand, dict) else cand.get("symbol")
        if not file_path:
            continue
        neighbors = graph.neighbors(file_path, symbol, limit=limit_per)
        if neighbors:
            expansions.append(
                {
                    "seed_file": file_path,
                    "seed_symbol": symbol,
                    "neighbors": neighbors,
                }
            )
    return expansions
