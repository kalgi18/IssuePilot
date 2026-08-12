"""Retrieval package — hybrid dense/BM25/symbol search."""

from issuepilot.retrieval.embeddings import (
    EmbeddingProvider,
    HashEmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
    create_embedding_provider,
)
from issuepilot.retrieval.fusion import RetrievalCandidate, reciprocal_rank_fusion
from issuepilot.retrieval.hybrid import HybridRetriever, candidates_to_json
from issuepilot.retrieval.rerank import CrossEncoderReranker, NoOpReranker, create_reranker

__all__ = [
    "EmbeddingProvider",
    "HashEmbeddingProvider",
    "SentenceTransformerEmbeddingProvider",
    "create_embedding_provider",
    "RetrievalCandidate",
    "reciprocal_rank_fusion",
    "HybridRetriever",
    "candidates_to_json",
    "CrossEncoderReranker",
    "NoOpReranker",
    "create_reranker",
]
