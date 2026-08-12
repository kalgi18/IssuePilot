"""Health and readiness endpoints."""

from __future__ import annotations

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from issuepilot import __version__
from issuepilot.config import get_settings
from issuepilot.db import get_engine
from issuepilot.schemas import HealthComponent, HealthResponse

router = APIRouter()


async def _check_db() -> HealthComponent:
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return HealthComponent(name="database", status="ok", detail="sqlite reachable")
    except Exception as exc:  # noqa: BLE001 — surface health detail
        return HealthComponent(name="database", status="unavailable", detail=str(exc))


async def _check_ollama() -> HealthComponent:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code == 200:
                data = resp.json()
                count = len(data.get("models", []))
                return HealthComponent(
                    name="ollama",
                    status="ok",
                    detail=f"{count} model(s) available",
                )
            return HealthComponent(
                name="ollama",
                status="degraded",
                detail=f"HTTP {resp.status_code}",
            )
    except Exception:
        return HealthComponent(
            name="ollama",
            status="unavailable",
            detail="Ollama not reachable - install from https://ollama.com and run `ollama serve`",
        )


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    components = [await _check_db(), await _check_ollama()]
    github = HealthComponent(
        name="github",
        status="ok",
        detail="token configured" if settings.github_token else "anonymous (lower rate limits)",
    )
    components.append(github)

    if any(c.status == "unavailable" and c.name == "database" for c in components):
        status = "unavailable"
    elif any(c.status != "ok" for c in components):
        status = "degraded"
    else:
        status = "ok"

    return HealthResponse(
        status=status,
        app=settings.app_name,
        version=__version__,
        components=components,
    )
