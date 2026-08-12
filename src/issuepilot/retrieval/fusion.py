"""Reciprocal Rank Fusion and hybrid search orchestration."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RetrievalCandidate:
    chunk_id: int
    file_path: str
    symbol: str | None
    start_line: int
    end_line: int
    content: str
    language: str | None = None
    dense_score: float | None = None
    bm25_score: float | None = None
    symbol_score: float | None = None
    path_score: float | None = None
    rrf_score: float = 0.0
    sources: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[tuple[int, float]]],
    *,
    k: int = 60,
) -> dict[int, float]:
    """
    Fuse multiple ranked lists with RRF.

    ranked_lists maps source name -> list of (chunk_id, score) already sorted desc.
    """
    fused: dict[int, float] = defaultdict(float)
    for _source, ranking in ranked_lists.items():
        for rank, (chunk_id, _score) in enumerate(ranking, start=1):
            fused[chunk_id] += 1.0 / (k + rank)
    return dict(fused)


def merge_candidates(
    *,
    chunk_rows: dict[int, Any],
    dense: list[tuple[int, float]],
    bm25: list[tuple[int, float]],
    symbol: list[tuple[int, float]],
    path: list[tuple[int, float]],
) -> list[RetrievalCandidate]:
    fused_scores = reciprocal_rank_fusion(
        {
            "dense": dense,
            "bm25": bm25,
            "symbol": symbol,
            "path": path,
        }
    )
    dense_map = dict(dense)
    bm25_map = dict(bm25)
    symbol_map = dict(symbol)
    path_map = dict(path)

    candidates: list[RetrievalCandidate] = []
    for chunk_id, rrf in fused_scores.items():
        row = chunk_rows.get(chunk_id)
        if row is None:
            continue
        sources = []
        if chunk_id in dense_map:
            sources.append("dense")
        if chunk_id in bm25_map:
            sources.append("bm25")
        if chunk_id in symbol_map:
            sources.append("symbol")
        if chunk_id in path_map:
            sources.append("path")
        candidates.append(
            RetrievalCandidate(
                chunk_id=chunk_id,
                file_path=row.file_path,
                symbol=row.symbol,
                start_line=row.start_line,
                end_line=row.end_line,
                content=row.content,
                language=row.language,
                dense_score=dense_map.get(chunk_id),
                bm25_score=bm25_map.get(chunk_id),
                symbol_score=symbol_map.get(chunk_id),
                path_score=path_map.get(chunk_id),
                rrf_score=rrf,
                sources=sources,
            )
        )
    candidates.sort(key=lambda c: c.rrf_score, reverse=True)
    return candidates
