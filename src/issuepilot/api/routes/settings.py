"""Settings read/update endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from issuepilot.config import Settings, get_settings
from issuepilot.schemas import SettingsOut, SettingsUpdate

router = APIRouter()


def _to_out(settings: Settings) -> SettingsOut:
    return SettingsOut(
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        embedding_provider=settings.embedding_provider,
        embedding_model=settings.embedding_model,
        reranking_enabled=settings.reranking_enabled,
        hardware_profile=settings.hardware_profile,
        default_ui_mode=settings.default_ui_mode,
        github_token_configured=bool(settings.github_token),
        ollama_base_url=settings.ollama_base_url,
    )


@router.get("/settings", response_model=SettingsOut)
async def get_app_settings() -> SettingsOut:
    return _to_out(get_settings())


@router.put("/settings", response_model=SettingsOut)
async def update_app_settings(payload: SettingsUpdate) -> SettingsOut:
    """
    Update in-process settings for the current run.

    Persistence of settings to SQLite arrives with Phase 9 polish;
    for now we mutate the cached Settings object so the UI can explore options.
    """
    settings = get_settings()
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is not None and hasattr(settings, key):
            object.__setattr__(settings, key, value)
    return _to_out(settings)
