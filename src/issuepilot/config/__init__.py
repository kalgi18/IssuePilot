"""Application configuration loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

HardwareProfile = Literal["low", "balanced", "high"]
UIMode = Literal["beginner", "advanced"]
LLMProviderName = Literal["ollama"]
EmbeddingProviderName = Literal["sentence_transformers", "ollama"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "IssuePilot"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    github_token: str | None = None

    llm_provider: LLMProviderName = "ollama"
    llm_model: str = "auto"
    ollama_base_url: str = "http://localhost:11434"

    embedding_provider: EmbeddingProviderName = "sentence_transformers"
    embedding_model: str = "auto"

    reranking_enabled: bool = True
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    hardware_profile: HardwareProfile = "balanced"
    default_ui_mode: UIMode = "beginner"

    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    repository_storage: Path = Path("./data/repositories")
    faiss_storage: Path = Path("./data/faiss")
    max_repository_size_mb: int = Field(default=500, ge=1)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        self.repository_storage.mkdir(parents=True, exist_ok=True)
        self.faiss_storage.mkdir(parents=True, exist_ok=True)
        Path("data").mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
