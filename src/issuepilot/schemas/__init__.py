"""Shared Pydantic API schemas (Phase 1 subset; planning schemas expand later)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthComponent(BaseModel):
    name: str
    status: Literal["ok", "degraded", "unavailable"]
    detail: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "unavailable"]
    app: str
    version: str
    components: list[HealthComponent]


class RepositoryCreate(BaseModel):
    url: str = Field(..., description="GitHub repository URL, e.g. https://github.com/owner/repo")


class RepositoryOut(BaseModel):
    id: int
    owner: str
    name: str
    url: str
    default_branch: str | None = None
    commit_sha: str | None = None
    index_status: str
    index_progress: dict[str, Any] | None = None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class IndexStatusOut(BaseModel):
    repository_id: int
    status: str
    progress: dict[str, Any] = Field(default_factory=dict)


class AnalyzeRequest(BaseModel):
    repository_url: str
    issue: str = Field(..., description="Issue URL or number, e.g. #483 or full GitHub URL")
    ui_mode: Literal["beginner", "advanced"] = "beginner"


class AnalysisOut(BaseModel):
    id: int
    repository_id: int
    issue_id: int
    status: str
    commit_sha: str | None = None
    ui_mode: str
    llm_provider: str | None = None
    llm_model: str | None = None
    progress: list[Any] = Field(default_factory=list)
    error_message: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = {"from_attributes": True}


class ModelInfo(BaseModel):
    name: str
    size: str | None = None
    family: str | None = None


class ModelsResponse(BaseModel):
    provider: str
    ollama_reachable: bool
    models: list[ModelInfo]
    recommended: str | None = None
    hardware_profile: str


class SettingsOut(BaseModel):
    llm_provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    reranking_enabled: bool
    hardware_profile: str
    default_ui_mode: str
    github_token_configured: bool
    ollama_base_url: str


class SettingsUpdate(BaseModel):
    llm_model: str | None = None
    embedding_model: str | None = None
    reranking_enabled: bool | None = None
    hardware_profile: Literal["low", "balanced", "high"] | None = None
    default_ui_mode: Literal["beginner", "advanced"] | None = None
