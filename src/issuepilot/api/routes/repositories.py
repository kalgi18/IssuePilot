"""Repository registration and indexing (Phase 3: incremental AST index)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db import get_db
from issuepilot.db.models import Repository
from issuepilot.github import GitHubAPIError, GitHubRateLimitError, parse_repository_url
from issuepilot.indexing.clone import RepositorySizeError
from issuepilot.indexing.indexer import index_repository
from issuepilot.indexing.service import upsert_repository_from_github
from issuepilot.schemas import IndexStatusOut, RepositoryCreate, RepositoryOut

router = APIRouter()


@router.get("/repositories", response_model=list[RepositoryOut])
async def list_repositories(db: AsyncSession = Depends(get_db)) -> list[Repository]:
    result = await db.execute(select(Repository).order_by(Repository.created_at.desc()))
    return list(result.scalars().all())


@router.post("/repositories", response_model=RepositoryOut, status_code=201)
async def create_repository(
    payload: RepositoryCreate,
    db: AsyncSession = Depends(get_db),
) -> Repository:
    try:
        parse_repository_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        repo, _meta = await upsert_repository_from_github(db, payload.url, clone=False)
    except GitHubRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return repo


@router.get("/repositories/{repository_id}", response_model=RepositoryOut)
async def get_repository(
    repository_id: int,
    db: AsyncSession = Depends(get_db),
) -> Repository:
    repo = await db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


@router.post("/repositories/{repository_id}/index", response_model=IndexStatusOut)
async def start_index(
    repository_id: int,
    db: AsyncSession = Depends(get_db),
) -> IndexStatusOut:
    repo = await db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        progress = await index_repository(db, repo)
    except RepositorySizeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except GitHubRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return IndexStatusOut(
        repository_id=repo.id,
        status=repo.index_status,
        progress=progress,
    )


@router.get("/repositories/{repository_id}/index/status", response_model=IndexStatusOut)
async def index_status(
    repository_id: int,
    db: AsyncSession = Depends(get_db),
) -> IndexStatusOut:
    repo = await db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return IndexStatusOut(
        repository_id=repo.id,
        status=repo.index_status,
        progress=repo.index_progress or {},
    )
