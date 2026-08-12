"""Hybrid retrieval: dense + BM25 + symbol + path with RRF fusion."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.config import get_settings
from issuepilot.db.models import CodeChunk, Symbol
from issuepilot.retrieval.bm25 import BM25Index
from issuepilot.retrieval.embeddings import EmbeddingProvider, HashEmbeddingProvider
from issuepilot.retrieval.faiss_store import FaissVectorStore
from issuepilot.retrieval.fusion import RetrievalCandidate, merge_candidates

logger = logging.getLogger(__name__)

_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")


class HybridRetriever:
    def __init__(
        self,
        *,
        repository_id: int,
        embedder: EmbeddingProvider | None = None,
        vector_store: FaissVectorStore | None = None,
        bm25: BM25Index | None = None,
    ):
        self.repository_id = repository_id
        self.embedder = embedder or HashEmbeddingProvider()
        self.vector_store = vector_store
        self.bm25 = bm25 or BM25Index()
        self._chunk_rows: dict[int, CodeChunk] = {}

    async def build_from_db(self, db: AsyncSession) -> None:
        result = await db.execute(
            select(CodeChunk).where(CodeChunk.repository_id == self.repository_id)
        )
        chunks = list(result.scalars().all())
        self._chunk_rows = {c.id: c for c in chunks if c.id is not None}

        docs = [(c.id, _index_text(c)) for c in chunks]
        self.bm25.build(docs)

        if self.vector_store is None:
            self.vector_store = FaissVectorStore(self.embedder.dimension)

        # Embed only chunks missing embedding_id linkage in-memory rebuild:
        texts = [_index_text(c) for c in chunks]
        if texts:
            vectors = await self.embedder.embed_documents(texts)
            ids = [c.id for c in chunks]
            # Rebuild cleanly for Phase 4 simplicity.
            self.vector_store = FaissVectorStore(self.embedder.dimension)
            self.vector_store.add(ids, vectors)
            for c, _ in zip(chunks, vectors, strict=True):
                c.embedding_id = c.id
            await db.flush()

    async def search(
        self,
        db: AsyncSession,
        queries: list[str],
        *,
        top_k: int = 20,
    ) -> list[RetrievalCandidate]:
        if not self._chunk_rows:
            await self.build_from_db(db)

        dense_hits: dict[int, float] = {}
        bm25_hits: dict[int, float] = {}
        symbol_hits: dict[int, float] = {}
        path_hits: dict[int, float] = {}

        for query in queries:
            q = query.strip()
            if not q:
                continue
            # Dense
            if self.vector_store and self.vector_store.size > 0:
                qvec = await self.embedder.embed_query(q)
                for cid, score in self.vector_store.search(qvec, top_k=top_k):
                    dense_hits[cid] = max(dense_hits.get(cid, 0.0), score)
            # BM25
            for cid, score in self.bm25.search(q, top_k=top_k):
                bm25_hits[cid] = max(bm25_hits.get(cid, 0.0), score)
            # Symbol + path
            for cid, score in await self._symbol_search(db, q, top_k=top_k):
                symbol_hits[cid] = max(symbol_hits.get(cid, 0.0), score)
            for cid, score in self._path_search(q, top_k=top_k):
                path_hits[cid] = max(path_hits.get(cid, 0.0), score)

        dense = sorted(dense_hits.items(), key=lambda x: x[1], reverse=True)[: top_k * 2]
        bm25 = sorted(bm25_hits.items(), key=lambda x: x[1], reverse=True)[: top_k * 2]
        symbol = sorted(symbol_hits.items(), key=lambda x: x[1], reverse=True)[: top_k * 2]
        path = sorted(path_hits.items(), key=lambda x: x[1], reverse=True)[: top_k * 2]

        return merge_candidates(
            chunk_rows=self._chunk_rows,
            dense=dense,
            bm25=bm25,
            symbol=symbol,
            path=path,
        )[:top_k]

    async def _symbol_search(
        self, db: AsyncSession, query: str, *, top_k: int
    ) -> list[tuple[int, float]]:
        tokens = [t.lower() for t in _IDENT_RE.findall(query)]
        if not tokens:
            return []
        result = await db.execute(
            select(Symbol).where(Symbol.repository_id == self.repository_id)
        )
        symbols = list(result.scalars().all())
        scored: list[tuple[int, float]] = []
        # Map symbol hits back to chunks by file+name
        for sym in symbols:
            name = (sym.name or "").lower()
            best = 0.0
            for tok in tokens:
                if name == tok:
                    best = max(best, 1.0)
                elif tok in name:
                    best = max(best, 0.6)
            if best <= 0:
                continue
            for cid, chunk in self._chunk_rows.items():
                if chunk.file_path == sym.file_path and (
                    chunk.symbol == sym.name
                    or (
                        chunk.start_line <= sym.start_line <= chunk.end_line
                    )
                ):
                    scored.append((cid, best))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def _path_search(self, query: str, *, top_k: int) -> list[tuple[int, float]]:
        q = query.lower().replace("\\", "/")
        tokens = [t for t in re.split(r"[^\w./-]+", q) if t]
        scored: list[tuple[int, float]] = []
        for cid, chunk in self._chunk_rows.items():
            path = chunk.file_path.lower()
            score = 0.0
            for tok in tokens:
                if tok in path:
                    score += 1.0
            if score:
                scored.append((cid, score))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]


def _index_text(chunk: CodeChunk) -> str:
    parts = [
        chunk.file_path or "",
        chunk.symbol or "",
        chunk.symbol_type or "",
        chunk.content or "",
    ]
    return "\n".join(parts)


def faiss_path_for_repo(repository_id: int, commit_sha: str | None) -> Path:
    settings = get_settings()
    sha = (commit_sha or "unknown")[:12]
    return settings.faiss_storage / f"repo_{repository_id}_{sha}.faiss"


def candidates_to_json(candidates: list[RetrievalCandidate]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": c.chunk_id,
            "file_path": c.file_path,
            "symbol": c.symbol,
            "start_line": c.start_line,
            "end_line": c.end_line,
            "language": c.language,
            "dense_score": c.dense_score,
            "bm25_score": c.bm25_score,
            "symbol_score": c.symbol_score,
            "path_score": c.path_score,
            "rrf_score": c.rrf_score,
            "sources": c.sources,
            "rerank_score": c.meta.get("rerank_score"),
            "content_preview": c.content[:400],
        }
        for c in candidates
    ]
