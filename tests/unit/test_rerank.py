"""Reranker unit tests."""

from __future__ import annotations

import pytest

from issuepilot.retrieval.fusion import RetrievalCandidate
from issuepilot.retrieval.rerank import NoOpReranker


def _cand(cid: int, rrf: float, content: str = "code") -> RetrievalCandidate:
    return RetrievalCandidate(
        chunk_id=cid,
        file_path=f"f{cid}.py",
        symbol=f"sym{cid}",
        start_line=1,
        end_line=10,
        content=content,
        rrf_score=rrf,
    )


@pytest.mark.asyncio
async def test_noop_reranker_preserves_order_by_rrf() -> None:
    reranker = NoOpReranker()
    out = await reranker.rerank("q", [_cand(1, 0.1), _cand(2, 0.9), _cand(3, 0.5)], top_k=2)
    assert [c.chunk_id for c in out] == [2, 3]
    assert reranker.name == "noop"
