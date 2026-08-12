"""Incremental repository indexer — reuse unchanged files by content hash."""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db.models import CodeChunk, IndexedFile, Repository, Symbol
from issuepilot.indexing.chunker import chunk_file
from issuepilot.indexing.clone import (
    clone_or_update_repository,
    walk_repository_files,
)
from issuepilot.indexing.hashing import hash_file
from issuepilot.indexing.languages import detect_language
from issuepilot.github import GitHubClient

logger = logging.getLogger(__name__)


async def index_repository(
    db: AsyncSession,
    repo: Repository,
    *,
    force_full: bool = False,
) -> dict[str, Any]:
    """
    Clone/update the repository and incrementally index files into SQLite.

    Unchanged content hashes reuse existing chunks (no re-parse).
    Modified/new files are re-chunked; deleted files drop chunks/symbols.
    """
    started = time.perf_counter()
    repo.index_status = "indexing"
    repo.index_progress = {
        "message": "Fetching repository metadata…",
        "files_scanned": 0,
        "reused": 0,
        "updated": 0,
        "added": 0,
        "deleted": 0,
        "symbols_discovered": 0,
        "chunks_indexed": 0,
    }
    await db.flush()

    async with GitHubClient() as gh:
        meta = await gh.fetch_repository_metadata(repo.url)

    repo.default_branch = meta.get("default_branch")
    clone_result = clone_or_update_repository(
        owner=repo.owner,
        name=repo.name,
        clone_url=meta["clone_url"],
        commit_sha=meta.get("commit_sha"),
    )
    repo.local_path = str(clone_result.local_path)
    repo.commit_sha = clone_result.commit_sha

    files = walk_repository_files(clone_result.local_path)
    existing_result = await db.execute(
        select(IndexedFile).where(IndexedFile.repository_id == repo.id)
    )
    existing_by_path = {f.path: f for f in existing_result.scalars().all()}
    seen_paths: set[str] = set()

    reused = updated = added = 0
    symbols_discovered = 0
    chunks_indexed = 0

    for walked in files:
        seen_paths.add(walked.relative_path)
        content_hash = hash_file(walked.path)
        prior = existing_by_path.get(walked.relative_path)
        language = detect_language(walked.path)

        if prior and prior.content_hash == content_hash and not force_full:
            reused += 1
            prior.status = "indexed"
            prior.size_bytes = walked.size_bytes
            prior.mtime = walked.mtime
            prior.language = language
            continue

        # Reindex this file: delete old chunks/symbols for path, then insert new.
        if prior:
            await _delete_file_artifacts(db, repo.id, prior)
            prior.content_hash = content_hash
            prior.size_bytes = walked.size_bytes
            prior.mtime = walked.mtime
            prior.language = language
            prior.status = "indexed"
            indexed = prior
            updated += 1
        else:
            indexed = IndexedFile(
                repository_id=repo.id,
                path=walked.relative_path,
                content_hash=content_hash,
                language=language,
                size_bytes=walked.size_bytes,
                mtime=walked.mtime,
                status="indexed",
            )
            db.add(indexed)
            await db.flush()
            added += 1

        chunks = chunk_file(
            relative_path=walked.relative_path,
            absolute_path=walked.path,
        )
        for ch in chunks:
            db.add(
                CodeChunk(
                    file_id=indexed.id,
                    repository_id=repo.id,
                    commit_sha=repo.commit_sha,
                    file_path=ch.file_path,
                    language=ch.language,
                    symbol=ch.symbol,
                    symbol_type=ch.symbol_type,
                    start_line=ch.start_line,
                    end_line=ch.end_line,
                    parent_symbol=ch.parent_symbol,
                    imports_json=ch.imports,
                    exports_json=ch.exports,
                    content=ch.content,
                    content_hash=ch.content_hash,
                )
            )
            chunks_indexed += 1
            if ch.symbol:
                db.add(
                    Symbol(
                        repository_id=repo.id,
                        name=ch.symbol,
                        kind=ch.symbol_type or "symbol",
                        file_path=ch.file_path,
                        start_line=ch.start_line,
                        end_line=ch.end_line,
                        signature=ch.content.splitlines()[0][:500] if ch.content else None,
                    )
                )
                symbols_discovered += 1

        # Periodic progress updates
        if (reused + updated + added) % 25 == 0:
            repo.index_progress = {
                "message": f"Indexing… scanned {reused + updated + added}/{len(files)}",
                "files_scanned": len(files),
                "reused": reused,
                "updated": updated,
                "added": added,
                "deleted": 0,
                "symbols_discovered": symbols_discovered,
                "chunks_indexed": chunks_indexed,
            }
            await db.flush()

    # Delete artifacts for removed files.
    deleted = 0
    for path, prior in existing_by_path.items():
        if path not in seen_paths:
            await _delete_file_artifacts(db, repo.id, prior)
            await db.delete(prior)
            deleted += 1

    elapsed = time.perf_counter() - started
    progress = {
        "message": "Repository indexed",
        "files_scanned": len(files),
        "reused": reused,
        "updated": updated,
        "added": added,
        "deleted": deleted,
        "symbols_discovered": symbols_discovered,
        "chunks_indexed": chunks_indexed,
        "commit_sha": repo.commit_sha,
        "elapsed_seconds": round(elapsed, 2),
        "reused_clone": clone_result.reused_existing,
    }
    repo.index_status = "ready"
    repo.index_progress = progress

    # Build dependency graph from indexed Python sources.
    try:
        from issuepilot.graph import build_and_store_graph

        graph_stats = await build_and_store_graph(db, repo)
        progress["dependencies"] = graph_stats.get("dependencies", 0)
        progress["graph_nodes"] = graph_stats.get("nodes", 0)
        repo.index_progress = progress
    except Exception:
        logger.exception("Dependency graph build failed for repo %s", repo.id)

    await db.flush()
    await db.refresh(repo)
    return progress


async def _delete_file_artifacts(
    db: AsyncSession,
    repository_id: int,
    indexed: IndexedFile,
) -> None:
    await db.execute(delete(CodeChunk).where(CodeChunk.file_id == indexed.id))
    await db.execute(
        delete(Symbol).where(
            Symbol.repository_id == repository_id,
            Symbol.file_path == indexed.path,
        )
    )
    await db.flush()
