"""Local rerankers — CrossEncoder when available, NoOp for low-resource machines."""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol, runtime_checkable

from issuepilot.config import Settings, get_settings
from issuepilot.retrieval.fusion import RetrievalCandidate

logger = logging.getLogger(__name__)

DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@runtime_checkable
class Reranker(Protocol):
    @property
    def name(self) -> str: ...

    async def rerank(
        self,
        query: str,
        candidates: list[RetrievalCandidate],
        *,
        top_k: int | None = None,
    ) -> list[RetrievalCandidate]: ...


class NoOpReranker:
    """Pass-through reranker for low-resource / disabled mode."""

    @property
    def name(self) -> str:
        return "noop"

    async def rerank(
        self,
        query: str,
        candidates: list[RetrievalCandidate],
        *,
        top_k: int | None = None,
    ) -> list[RetrievalCandidate]:
        ranked = sorted(candidates, key=lambda c: c.rrf_score, reverse=True)
        return ranked if top_k is None else ranked[:top_k]


class CrossEncoderReranker:
    """Local Sentence Transformers cross-encoder reranker (CPU-capable, optional)."""

    def __init__(self, model_name: str | None = None):
        self._model_name = model_name or DEFAULT_RERANKER_MODEL
        self._model = None

    @property
    def name(self) -> str:
        return f"cross-encoder:{self._model_name}"

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(self._model_name)

    async def rerank(
        self,
        query: str,
        candidates: list[RetrievalCandidate],
        *,
        top_k: int | None = None,
    ) -> list[RetrievalCandidate]:
        if not candidates:
            return []

        def _run() -> list[RetrievalCandidate]:
            self._ensure_model()
            assert self._model is not None
            pairs = [
                [query, f"{c.file_path}\n{c.symbol or ''}\n{c.content[:1500]}"]
                for c in candidates
            ]
            scores = self._model.predict(pairs)
            rescored: list[RetrievalCandidate] = []
            for cand, score in zip(candidates, scores, strict=True):
                cand.meta["rerank_score"] = float(score)
                cand.meta["reranker"] = self.name
                # Blend lightly with RRF so fusion signal is not discarded entirely.
                cand.rrf_score = 0.7 * float(score) + 0.3 * cand.rrf_score
                rescored.append(cand)
            rescored.sort(key=lambda c: c.meta.get("rerank_score", c.rrf_score), reverse=True)
            return rescored if top_k is None else rescored[:top_k]

        return await asyncio.to_thread(_run)


def create_reranker(settings: Settings | None = None) -> Reranker:
    cfg = settings or get_settings()
    if not cfg.reranking_enabled or cfg.hardware_profile == "low":
        return NoOpReranker()
    try:
        return CrossEncoderReranker(model_name=cfg.reranker_model or DEFAULT_RERANKER_MODEL)
    except Exception as exc:  # noqa: BLE001
        logger.warning("CrossEncoder unavailable (%s); using NoOpReranker", exc)
        return NoOpReranker()
