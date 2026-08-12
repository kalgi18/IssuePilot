"""Search API endpoints for hybrid retrieval."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db import get_db
from issuepilot.db.models import Repository
from issuepilot.retrieval.embeddings import HashEmbeddingProvider, create_embedding_provider
from issuepilot.retrieval.hybrid import HybridRetriever, candidates_to_json
from issuepilot.retrieval.rerank import NoOpReranker, create_reranker
from issuepilot.config import get_settings

router = APIRouter()


class SearchRequest(BaseModel):
    queries: list[str] = Field(..., min_length=1)
    top_k: int = Field(default=10, ge=1, le=50)
    use_hash_embedder: bool = Field(
        default=False,
        description="Force deterministic hash embedder (useful for CI without model weights).",
    )
    rerank: bool | None = Field(
        default=None,
        description="Override reranking. None uses server settings / hardware profile.",
    )


@router.post("/repositories/{repository_id}/search")
async def search_repository(
    repository_id: int,
    payload: SearchRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    repo = await db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    settings = get_settings()
    if payload.use_hash_embedder or settings.app_env == "test":
        embedder = HashEmbeddingProvider()
    else:
        try:
            embedder = create_embedding_provider(settings)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Embedding model unavailable: {exc}. "
                    "Install sentence-transformers or use use_hash_embedder=true."
                ),
            ) from exc

    retriever = HybridRetriever(repository_id=repository_id, embedder=embedder)
    try:
        pool = max(payload.top_k * 3, payload.top_k)
        results = await retriever.search(db, payload.queries, top_k=pool)
        query_text = " ".join(payload.queries)
        if payload.rerank is False:
            reranker = NoOpReranker()
        elif payload.rerank is True:
            reranker = create_reranker(settings)
        else:
            reranker = create_reranker(settings)
        results = await reranker.rerank(query_text, results, top_k=payload.top_k)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Retrieval failed: {exc}") from exc

    return {
        "repository_id": repository_id,
        "queries": payload.queries,
        "reranker": getattr(reranker, "name", "unknown"),
        "results": candidates_to_json(results),
    }
