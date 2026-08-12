"""Retrieval unit tests (hash embedder — no model download required)."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from issuepilot.db import Base
from issuepilot.db.models import CodeChunk, Repository, Symbol
from issuepilot.retrieval.bm25 import BM25Index
from issuepilot.retrieval.embeddings import HashEmbeddingProvider
from issuepilot.retrieval.fusion import reciprocal_rank_fusion
from issuepilot.retrieval.hybrid import HybridRetriever


def test_rrf_prefers_agreement() -> None:
    fused = reciprocal_rank_fusion(
        {
            "dense": [(1, 0.9), (2, 0.8), (3, 0.1)],
            "bm25": [(2, 5.0), (1, 4.0), (4, 1.0)],
        }
    )
    # Chunks 1 and 2 appear in both lists → should outrank unique low items.
    assert fused[1] > fused[3]
    assert fused[2] > fused[4]


def test_bm25_finds_token() -> None:
    idx = BM25Index()
    idx.build(
        [
            (1, "oauth callback handler refresh token"),
            (2, "unrelated database migration"),
        ]
    )
    hits = idx.search("refresh token oauth", top_k=2)
    assert hits[0][0] == 1


@pytest.fixture
async def db_session(tmp_path):
    db_path = tmp_path / "ret.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.commit()
    await engine.dispose()


@pytest.mark.asyncio
async def test_hybrid_merges_channels(db_session: AsyncSession) -> None:
    repo = Repository(owner="o", name="r", url="https://github.com/o/r", index_status="ready")
    db_session.add(repo)
    await db_session.flush()

    chunks = [
        CodeChunk(
            file_id=1,
            repository_id=repo.id,
            file_path="src/auth/callback.py",
            language="python",
            symbol="handle_callback",
            symbol_type="function_definition",
            start_line=10,
            end_line=40,
            content="def handle_callback(request):\n    validate refresh token\n",
            content_hash="a",
        ),
        CodeChunk(
            file_id=1,
            repository_id=repo.id,
            file_path="src/db/migrate.py",
            language="python",
            symbol="migrate",
            symbol_type="function_definition",
            start_line=1,
            end_line=20,
            content="def migrate():\n    alter table\n",
            content_hash="b",
        ),
    ]
    # IndexedFile FK is not enforced strictly for this unit test — set file_id dummy.
    # Create a minimal IndexedFile to satisfy FK if needed.
    from issuepilot.db.models import IndexedFile

    f = IndexedFile(
        repository_id=repo.id,
        path="src/auth/callback.py",
        content_hash="x",
        language="python",
    )
    db_session.add(f)
    await db_session.flush()
    for c in chunks:
        c.file_id = f.id
        db_session.add(c)
    await db_session.flush()

    db_session.add(
        Symbol(
            repository_id=repo.id,
            name="handle_callback",
            kind="function_definition",
            file_path="src/auth/callback.py",
            start_line=10,
            end_line=40,
        )
    )
    await db_session.flush()

    retriever = HybridRetriever(
        repository_id=repo.id,
        embedder=HashEmbeddingProvider(dimension=64),
    )
    results = await retriever.search(
        db_session,
        ["OAuth callback refresh token", "handle_callback", "src/auth/callback.py"],
        top_k=5,
    )
    assert results
    assert results[0].file_path.endswith("callback.py")
    assert "bm25" in results[0].sources or "dense" in results[0].sources or "symbol" in results[0].sources
