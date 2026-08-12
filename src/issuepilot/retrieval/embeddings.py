"""Embedding provider protocols and local Sentence Transformers implementation."""

from __future__ import annotations

import asyncio
from typing import Protocol, runtime_checkable

import numpy as np

from issuepilot.config import Settings, get_settings

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


@runtime_checkable
class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    async def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    async def embed_query(self, text: str) -> np.ndarray: ...


class SentenceTransformerEmbeddingProvider:
    """Local free embeddings via Sentence Transformers (CPU-capable)."""

    def __init__(self, model_name: str | None = None, batch_size: int = 32):
        self._model_name = model_name or DEFAULT_EMBEDDING_MODEL
        self._batch_size = batch_size
        self._model = None
        self._dimension: int | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self._ensure_model()
        assert self._dimension is not None
        return self._dimension

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(self._model_name)
        # Probe dimension
        vec = self._model.encode(["dimension probe"], normalize_embeddings=True)
        self._dimension = int(vec.shape[1])

    async def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)

        def _run() -> np.ndarray:
            self._ensure_model()
            assert self._model is not None
            vectors = self._model.encode(
                texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            return np.asarray(vectors, dtype=np.float32)

        return await asyncio.to_thread(_run)

    async def embed_query(self, text: str) -> np.ndarray:
        vectors = await self.embed_documents([text])
        return vectors[0]


class HashEmbeddingProvider:
    """Deterministic lightweight embedder for tests (not for production quality)."""

    def __init__(self, dimension: int = 64):
        self._dimension = dimension

    @property
    def model_name(self) -> str:
        return "hash-test-embedder"

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_documents(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self._dimension), dtype=np.float32)
        for i, text in enumerate(texts):
            for token in text.lower().split():
                idx = hash(token) % self._dimension
                out[i, idx] += 1.0
            norm = np.linalg.norm(out[i])
            if norm > 0:
                out[i] /= norm
        return out

    async def embed_query(self, text: str) -> np.ndarray:
        return (await self.embed_documents([text]))[0]


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    model = cfg.embedding_model
    if model in {"auto", "", None}:
        model = DEFAULT_EMBEDDING_MODEL
    if cfg.embedding_provider == "sentence_transformers":
        batch = 16 if cfg.hardware_profile == "low" else 32
        return SentenceTransformerEmbeddingProvider(model_name=model, batch_size=batch)
    # Future: OllamaEmbeddingProvider
    return SentenceTransformerEmbeddingProvider(model_name=model)
