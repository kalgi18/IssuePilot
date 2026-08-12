"""API smoke tests for Phase 1–2 foundation."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from issuepilot.api.main import create_app
from issuepilot.db import init_db


@pytest.fixture
async def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("REPOSITORY_STORAGE", str(tmp_path / "repos"))
    from issuepilot.config import get_settings

    get_settings.cache_clear()
    import issuepilot.db as db_mod

    db_mod._engine = None
    db_mod._session_factory = None

    await init_db()
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    get_settings.cache_clear()
    db_mod._engine = None
    db_mod._session_factory = None


@pytest.mark.asyncio
async def test_health(client: AsyncClient) -> None:
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app"] == "IssuePilot"
    assert "components" in data
    names = {c["name"] for c in data["components"]}
    assert {"database", "ollama", "github"} <= names


@pytest.mark.asyncio
async def test_create_repository_uses_github_metadata(client: AsyncClient) -> None:
    meta = {
        "owner": "octocat",
        "name": "Hello-World",
        "url": "https://github.com/octocat/Hello-World",
        "default_branch": "master",
        "commit_sha": "abc123",
        "clone_url": "https://github.com/octocat/Hello-World.git",
    }

    with patch(
        "issuepilot.api.routes.repositories.upsert_repository_from_github",
        new_callable=AsyncMock,
    ) as mocked:
        from issuepilot.db.models import Repository

        async def _fake(db, url, clone=False):
            repo = Repository(
                id=1,
                owner="octocat",
                name="Hello-World",
                url=meta["url"],
                default_branch="master",
                commit_sha="abc123",
                index_status="pending",
                index_progress={"message": "Registered"},
            )
            db.add(repo)
            await db.flush()
            await db.refresh(repo)
            return repo, meta

        mocked.side_effect = _fake
        resp = await client.post(
            "/api/repositories",
            json={"url": "https://github.com/octocat/Hello-World"},
        )

    assert resp.status_code == 201
    body = resp.json()
    assert body["owner"] == "octocat"
    assert body["commit_sha"] == "abc123"


@pytest.mark.asyncio
async def test_analyze_fetches_issue(client: AsyncClient) -> None:
    from issuepilot.db.models import Issue, Repository

    with (
        patch(
            "issuepilot.api.routes.analyses.upsert_repository_from_github",
            new_callable=AsyncMock,
        ) as up_repo,
        patch(
            "issuepilot.api.routes.analyses.fetch_and_store_issue",
            new_callable=AsyncMock,
        ) as fetch_issue,
        patch("issuepilot.api.routes.analyses._spawn_background") as create_task,
    ):

        async def _repo(db, url, clone=False):
            repo = Repository(
                owner="octocat",
                name="Hello-World",
                url="https://github.com/octocat/Hello-World",
                commit_sha="abc123",
                index_status="pending",
            )
            db.add(repo)
            await db.flush()
            await db.refresh(repo)
            return repo, {"commit_sha": "abc123"}

        async def _issue(db, repo, issue_ref):
            issue = Issue(
                repository_id=repo.id,
                number=1,
                title="Test issue",
                body="body",
                labels_json=[],
                comments_json=[],
                html_url="https://github.com/octocat/Hello-World/issues/1",
                state="open",
            )
            db.add(issue)
            await db.flush()
            await db.refresh(issue)
            return issue

        up_repo.side_effect = _repo
        fetch_issue.side_effect = _issue

        def _fake_spawn(coro):
            coro.close()
            return None

        create_task.side_effect = _fake_spawn

        resp = await client.post(
            "/api/issues/analyze",
            json={
                "repository_url": "https://github.com/octocat/Hello-World",
                "issue": "1",
                "ui_mode": "beginner",
            },
        )

    assert resp.status_code == 202
    data = resp.json()
    assert data["status"] == "queued"
    assert data["commit_sha"] == "abc123"
    create_task.assert_called_once()



@pytest.mark.asyncio
async def test_settings_and_models(client: AsyncClient) -> None:
    settings = await client.get("/api/settings")
    assert settings.status_code == 200
    assert settings.json()["llm_provider"] == "ollama"

    models = await client.get("/api/models")
    assert models.status_code == 200
    assert "ollama_reachable" in models.json()
