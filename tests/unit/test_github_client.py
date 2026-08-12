"""GitHub client unit tests with httpx mock transport."""

from __future__ import annotations

import httpx
import pytest

from issuepilot.github.client import GitHubClient, GitHubRateLimitError


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/repos/octocat/Hello-World":
        return httpx.Response(
            200,
            json={
                "name": "Hello-World",
                "full_name": "octocat/Hello-World",
                "default_branch": "master",
                "clone_url": "https://github.com/octocat/Hello-World.git",
                "description": "demo",
                "language": "C",
                "size": 1,
                "private": False,
                "html_url": "https://github.com/octocat/Hello-World",
            },
        )
    if request.url.path == "/repos/octocat/Hello-World/branches/master":
        return httpx.Response(
            200,
            json={"commit": {"sha": "abc123deadbeef"}},
        )
    if request.url.path == "/repos/octocat/Hello-World/issues/1":
        return httpx.Response(
            200,
            json={
                "number": 1,
                "title": "Test issue",
                "body": "Do a thing",
                "state": "open",
                "html_url": "https://github.com/octocat/Hello-World/issues/1",
                "labels": [{"name": "bug", "color": "ff0000"}],
            },
        )
    if request.url.path == "/repos/octocat/Hello-World/issues/1/comments":
        return httpx.Response(200, json=[])
    if request.url.path == "/repos/octocat/Hello-World/rate":
        return httpx.Response(
            403,
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"},
            json={"message": "rate limited"},
        )
    return httpx.Response(404, json={"message": "not found"})


@pytest.mark.asyncio
async def test_fetch_repository_metadata() -> None:
    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.github.com"
    ) as raw:
        client = GitHubClient(client=raw)
        client._owns_client = False
        meta = await client.fetch_repository_metadata(
            "https://github.com/octocat/Hello-World"
        )
    assert meta["owner"] == "octocat"
    assert meta["commit_sha"] == "abc123deadbeef"
    assert meta["default_branch"] == "master"


@pytest.mark.asyncio
async def test_fetch_issue_bundle() -> None:
    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.github.com"
    ) as raw:
        client = GitHubClient(client=raw)
        client._owns_client = False
        issue = await client.fetch_issue_bundle("octocat", "Hello-World", 1)
    assert issue["title"] == "Test issue"
    assert issue["untrusted_content"] is True


@pytest.mark.asyncio
async def test_rate_limit_error() -> None:
    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.github.com"
    ) as raw:
        client = GitHubClient(client=raw)
        client._owns_client = False
        with pytest.raises(GitHubRateLimitError):
            await client._get("/repos/octocat/Hello-World/rate")
