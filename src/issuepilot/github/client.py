"""GitHub REST client — public repos work without a token; PAT optional for rate limits."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from issuepilot.config import Settings, get_settings
from issuepilot.github.parsing import ParsedRepo, parse_repository_url

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"


class GitHubAPIError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubRateLimitError(GitHubAPIError):
    pass


class GitHubClient:
    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None):
        self.settings = settings or get_settings()
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> GitHubClient:
        if self._client is None:
            headers = {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "IssuePilot/0.1",
            }
            if self.settings.github_token:
                headers["Authorization"] = f"Bearer {self.settings.github_token}"
            self._client = httpx.AsyncClient(
                base_url=GITHUB_API,
                headers=headers,
                timeout=30.0,
            )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _require_client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("GitHubClient must be used as an async context manager")
        return self._client

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        client = self._require_client()
        resp = await client.get(path, params=params)
        remaining = resp.headers.get("X-RateLimit-Remaining")
        if resp.status_code == 403 and remaining == "0":
            reset = resp.headers.get("X-RateLimit-Reset")
            raise GitHubRateLimitError(
                f"GitHub API rate limit exceeded. Resets at epoch {reset}. "
                "Set GITHUB_TOKEN for higher limits.",
                status_code=403,
            )
        if resp.status_code == 404:
            raise GitHubAPIError("GitHub resource not found", status_code=404)
        if resp.status_code >= 400:
            # Never include Authorization header material in errors.
            detail = resp.text[:300]
            raise GitHubAPIError(
                f"GitHub API error HTTP {resp.status_code}: {detail}",
                status_code=resp.status_code,
            )
        return resp.json()

    async def get_repository(self, owner: str, name: str) -> dict[str, Any]:
        return await self._get(f"/repos/{owner}/{name}")

    async def get_issue(self, owner: str, name: str, number: int) -> dict[str, Any]:
        return await self._get(f"/repos/{owner}/{name}/issues/{number}")

    async def get_issue_comments(
        self, owner: str, name: str, number: int, *, per_page: int = 30
    ) -> list[dict[str, Any]]:
        data = await self._get(
            f"/repos/{owner}/{name}/issues/{number}/comments",
            params={"per_page": per_page},
        )
        return list(data) if isinstance(data, list) else []

    async def fetch_repository_metadata(self, repo_url: str) -> dict[str, Any]:
        parsed = parse_repository_url(repo_url)
        raw = await self.get_repository(parsed.owner, parsed.name)
        default_branch = raw.get("default_branch") or "main"
        # Resolve HEAD commit SHA for the default branch.
        commit_sha = None
        try:
            branch = await self._get(f"/repos/{parsed.owner}/{parsed.name}/branches/{default_branch}")
            commit_sha = (branch.get("commit") or {}).get("sha")
        except GitHubAPIError:
            logger.warning("Could not resolve branch SHA for %s/%s", parsed.owner, parsed.name)

        return {
            "owner": parsed.owner,
            "name": parsed.name,
            "url": parsed.url,
            "default_branch": default_branch,
            "commit_sha": commit_sha,
            "clone_url": raw.get("clone_url") or f"{parsed.url}.git",
            "description": raw.get("description"),
            "language": raw.get("language"),
            "size_kb": raw.get("size"),
            "private": bool(raw.get("private")),
            "html_url": raw.get("html_url") or parsed.url,
        }

    async def fetch_issue_bundle(
        self, owner: str, name: str, number: int
    ) -> dict[str, Any]:
        issue = await self.get_issue(owner, name, number)
        if "pull_request" in issue:
            raise GitHubAPIError(
                f"#{number} is a pull request, not an issue",
                status_code=400,
            )
        comments_raw = await self.get_issue_comments(owner, name, number)
        labels = [
            {"name": lbl.get("name"), "color": lbl.get("color")}
            for lbl in (issue.get("labels") or [])
            if isinstance(lbl, dict)
        ]
        comments = [
            {
                "id": c.get("id"),
                "user": (c.get("user") or {}).get("login"),
                "body": c.get("body"),
                "created_at": c.get("created_at"),
            }
            for c in comments_raw
        ]
        return {
            "number": issue.get("number", number),
            "title": issue.get("title") or f"Issue #{number}",
            "body": issue.get("body"),
            "state": issue.get("state"),
            "html_url": issue.get("html_url"),
            "labels": labels,
            "comments": comments,
            # Explicitly mark untrusted for downstream prompt builders.
            "untrusted_content": True,
        }


async def resolve_repo(url: str) -> ParsedRepo:
    return parse_repository_url(url)
