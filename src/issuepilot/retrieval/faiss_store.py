"""FAISS vector store wrapper (local, free)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np


class FaissVectorStore:
    """IndexFlatIP over L2-normalized vectors (cosine similarity via inner product)."""

    def __init__(self, dimension: int):
        import faiss

        self.dimension = dimension
        self._faiss = faiss
        self.index = faiss.IndexIDMap(faiss.IndexFlatIP(dimension))
        self._ids: list[int] = []

    @property
    def size(self) -> int:
        return int(self.index.ntotal)

    def add(self, ids: list[int], vectors: np.ndarray) -> None:
        if len(ids) == 0:
            return
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[1] != self.dimension:
            raise ValueError(f"Expected (*, {self.dimension}) vectors")
        id_arr = np.asarray(ids, dtype=np.int64)
        self.index.add_with_ids(vectors, id_arr)
        self._ids.extend(ids)

    def remove(self, ids: list[int]) -> None:
        if not ids:
            return
        id_arr = np.asarray(ids, dtype=np.int64)
        self.index.remove_ids(id_arr)
        remove_set = set(ids)
        self._ids = [i for i in self._ids if i not in remove_set]

    def search(self, query: np.ndarray, top_k: int = 10) -> list[tuple[int, float]]:
        if self.size == 0:
            return []
        q = np.asarray(query, dtype=np.float32)
        if q.ndim == 1:
            q = q.reshape(1, -1)
        k = min(top_k, self.size)
        scores, indices = self.index.search(q, k)
        results: list[tuple[int, float]] = []
        for idx, score in zip(indices[0], scores[0], strict=True):
            if idx == -1:
                continue
            results.append((int(idx), float(score)))
        return results

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._faiss.write_index(self.index, str(path))

    @classmethod
    def load(cls, path: Path, dimension: int) -> FaissVectorStore:
        import faiss

        store = cls(dimension)
        store.index = faiss.read_index(str(path))
        return store

    def to_meta(self) -> dict[str, Any]:
        return {"dimension": self.dimension, "size": self.size}
