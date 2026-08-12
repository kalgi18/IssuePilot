"""Chunker and incremental indexing tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from issuepilot.db import Base
from issuepilot.db.models import CodeChunk, Repository
from issuepilot.indexing.chunker import chunk_file
from issuepilot.indexing.clone import CloneResult, WalkedFile
from issuepilot.indexing.hashing import hash_file, hash_text
from issuepilot.indexing.indexer import index_repository


def test_chunk_python_symbols(tmp_path: Path) -> None:
    path = tmp_path / "mod.py"
    path.write_text(
        "import os\n\n"
        "class Greeter:\n"
        "    def hello(self, name: str) -> str:\n"
        "        return f'hi {name}'\n\n"
        "def run() -> None:\n"
        "    print(Greeter().hello('x'))\n",
        encoding="utf-8",
    )
    chunks = chunk_file(relative_path="mod.py", absolute_path=path)
    symbols = {c.symbol for c in chunks if c.symbol}
    assert "Greeter" in symbols
    assert "run" in symbols
    assert any(c.start_line >= 1 and c.end_line >= c.start_line for c in chunks)


def test_text_fallback_for_unknown(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("line1\nline2\n", encoding="utf-8")
    chunks = chunk_file(relative_path="notes.txt", absolute_path=path)
    assert len(chunks) >= 1
    assert chunks[0].symbol_type in {"module", "text_window"}


def test_hash_stable(tmp_path: Path) -> None:
    path = tmp_path / "a.py"
    path.write_bytes(b"x=1\n")
    assert hash_file(path) == hash_text("x=1\n")
    assert hash_file(path) == hash_file(path)


@pytest.fixture
async def db_session(tmp_path, monkeypatch):
    db_path = tmp_path / "idx.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setenv("REPOSITORY_STORAGE", str(tmp_path / "repos"))
    from issuepilot.config import get_settings

    get_settings.cache_clear()
    async with factory() as session:
        yield session
        await session.commit()
    await engine.dispose()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_incremental_index_reuses_unchanged(
    db_session: AsyncSession, tmp_path, monkeypatch
) -> None:
    from issuepilot.indexing import indexer as indexer_mod

    repo_dir = tmp_path / "localrepo"
    repo_dir.mkdir()
    file_a = repo_dir / "a.py"
    file_a.write_text("def one():\n    return 1\n", encoding="utf-8")

    repo = Repository(
        owner="local",
        name="demo",
        url="https://github.com/local/demo",
        index_status="pending",
    )
    db_session.add(repo)
    await db_session.flush()

    class FakeGH:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def fetch_repository_metadata(self, url: str):
            return {
                "owner": "local",
                "name": "demo",
                "url": url,
                "default_branch": "main",
                "commit_sha": "sha1",
                "clone_url": url,
            }

    monkeypatch.setattr(indexer_mod, "GitHubClient", lambda: FakeGH())
    monkeypatch.setattr(
        indexer_mod,
        "clone_or_update_repository",
        lambda **kwargs: CloneResult(
            local_path=repo_dir,
            commit_sha="sha1",
            default_branch="main",
            reused_existing=False,
        ),
    )

    def _walk(root):
        return [
            WalkedFile(
                path=file_a,
                relative_path="a.py",
                size_bytes=file_a.stat().st_size,
                mtime=file_a.stat().st_mtime,
            )
        ]

    monkeypatch.setattr(indexer_mod, "walk_repository_files", _walk)

    first = await index_repository(db_session, repo)
    assert first["added"] == 1
    assert first["chunks_indexed"] >= 1

    second = await index_repository(db_session, repo)
    assert second["reused"] == 1
    assert second["added"] == 0
    assert second["updated"] == 0

    file_a.write_text("def one():\n    return 2\n", encoding="utf-8")
    third = await index_repository(db_session, repo)
    assert third["updated"] == 1

    result = await db_session.execute(
        select(CodeChunk).where(CodeChunk.repository_id == repo.id)
    )
    assert result.scalars().first() is not None
