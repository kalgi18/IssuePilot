"""Repository ingestion service — metadata, clone, safe scan (Phase 2)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.config import get_settings
from issuepilot.db.models import Issue, Repository
from issuepilot.github import GitHubAPIError, GitHubClient, GitHubRateLimitError, parse_issue_ref
from issuepilot.indexing.clone import (
    RepositorySizeError,
    clone_or_update_repository,
    walk_repository_files,
)

logger = logging.getLogger(__name__)


async def upsert_repository_from_github(
    db: AsyncSession,
    repo_url: str,
    *,
    clone: bool = False,
) -> tuple[Repository, dict[str, Any]]:
    """Fetch GitHub metadata, optionally clone, and upsert the Repository row."""
    async with GitHubClient() as gh:
        meta = await gh.fetch_repository_metadata(repo_url)

    result = await db.execute(
        select(Repository).where(
            Repository.owner == meta["owner"],
            Repository.name == meta["name"],
        )
    )
    repo = result.scalar_one_or_none()
    if not repo:
        repo = Repository(owner=meta["owner"], name=meta["name"], url=meta["url"])
        db.add(repo)

    repo.default_branch = meta.get("default_branch")
    repo.commit_sha = meta.get("commit_sha")
    repo.url = meta["url"]

    scan_info: dict[str, Any] = {}
    if clone:
        repo.index_status = "cloning"
        await db.flush()
        try:
            clone_result = clone_or_update_repository(
                owner=meta["owner"],
                name=meta["name"],
                clone_url=meta["clone_url"],
                commit_sha=meta.get("commit_sha"),
            )
            repo.local_path = str(clone_result.local_path)
            repo.commit_sha = clone_result.commit_sha
            files = walk_repository_files(clone_result.local_path)
            scan_info = {
                "files_scanned": len(files),
                "reused_clone": clone_result.reused_existing,
                "commit_sha": clone_result.commit_sha,
                "message": (
                    f"Cloned and scanned {len(files)} text files. "
                    "AST indexing arrives in Phase 3."
                ),
            }
            repo.index_status = "scanned"
            repo.index_progress = scan_info
        except RepositorySizeError as exc:
            repo.index_status = "failed"
            repo.index_progress = {"message": str(exc)}
            raise
        except Exception as exc:
            logger.exception("Clone failed for %s/%s", meta["owner"], meta["name"])
            repo.index_status = "failed"
            repo.index_progress = {"message": f"Clone failed: {exc}"}
            raise
    else:
        if repo.index_status in (None, "pending"):
            repo.index_status = "pending"
            repo.index_progress = {
                "message": "Registered. Call POST /index to clone and scan.",
            }

    await db.flush()
    await db.refresh(repo)
    return repo, {**meta, **scan_info}


async def fetch_and_store_issue(
    db: AsyncSession,
    repo: Repository,
    issue_ref: str,
) -> Issue:
    parsed = parse_issue_ref(issue_ref)
    if parsed.number is None:
        raise ValueError("Could not determine issue number")

    async with GitHubClient() as gh:
        try:
            bundle = await gh.fetch_issue_bundle(repo.owner, repo.name, parsed.number)
        except GitHubRateLimitError:
            raise
        except GitHubAPIError:
            raise

    result = await db.execute(
        select(Issue).where(Issue.repository_id == repo.id, Issue.number == bundle["number"])
    )
    issue = result.scalar_one_or_none()
    if not issue:
        issue = Issue(repository_id=repo.id, number=bundle["number"])
        db.add(issue)

    issue.title = bundle["title"]
    issue.body = bundle.get("body")
    issue.labels_json = bundle.get("labels") or []
    issue.comments_json = bundle.get("comments") or []
    issue.html_url = bundle.get("html_url")
    issue.state = bundle.get("state")
    await db.flush()
    await db.refresh(issue)
    return issue


def get_storage_settings_summary() -> dict[str, Any]:
    cfg = get_settings()
    return {
        "repository_storage": str(cfg.repository_storage),
        "max_repository_size_mb": cfg.max_repository_size_mb,
        "github_token_configured": bool(cfg.github_token),
    }
