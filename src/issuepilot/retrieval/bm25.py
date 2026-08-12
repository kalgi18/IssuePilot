"""BM25 lexical retrieval over code chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi


_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]+|[0-9]+")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


@dataclass
class BM25Document:
    chunk_id: int
    tokens: list[str]


class BM25Index:
    def __init__(self) -> None:
        self._docs: list[BM25Document] = []
        self._bm25: BM25Okapi | None = None
        self._id_to_pos: dict[int, int] = {}

    @property
    def size(self) -> int:
        return len(self._docs)

    def build(self, documents: list[tuple[int, str]]) -> None:
        self._docs = [BM25Document(chunk_id=cid, tokens=tokenize(text)) for cid, text in documents]
        self._id_to_pos = {d.chunk_id: i for i, d in enumerate(self._docs)}
        corpus = [d.tokens for d in self._docs]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        if not self._bm25 or not self._docs:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(
            ((self._docs[i].chunk_id, float(scores[i])) for i in range(len(scores))),
            key=lambda x: x[1],
            reverse=True,
        )
        return ranked[:top_k]
