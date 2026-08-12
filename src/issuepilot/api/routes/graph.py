"""Dependency graph API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db import get_db
from issuepilot.db.models import Repository
from issuepilot.graph import load_graph_from_db

router = APIRouter()


@router.get("/repositories/{repository_id}/graph")
async def repository_graph(
    repository_id: int,
    file_path: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    repo = await db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    graph = await load_graph_from_db(db, repository_id)
    if file_path:
        seed = f"{file_path}::{symbol or file_path}"
        payload = graph.subgraph_payload([seed], radius=1)
        payload["neighbors"] = graph.neighbors(file_path, symbol)
        return {"repository_id": repository_id, **payload}

    # Without a seed, return a small sample of edges (never full mega-graph dump).
    edges = list(graph.graph.edges(data=True))[:100]
    nodes = set()
    for u, v, _ in edges:
        nodes.add(u)
        nodes.add(v)
    return {
        "repository_id": repository_id,
        "nodes": [
            {
                "id": n,
                "file": graph.graph.nodes[n].get("file"),
                "symbol": graph.graph.nodes[n].get("symbol"),
            }
            for n in nodes
        ],
        "edges": [
            {"source": u, "target": v, "edge_type": d.get("edge_type")}
            for u, v, d in edges
        ],
        "truncated": True,
        "total_edges": graph.graph.number_of_edges(),
    }
