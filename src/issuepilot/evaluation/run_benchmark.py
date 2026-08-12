"""Minimal retrieval evaluation harness — reports measured metrics only."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from issuepilot.retrieval.fusion import reciprocal_rank_fusion


@dataclass
class GoldExample:
    issue_id: str
    queries: list[str]
    expected_files: list[str]


def recall_at_k(retrieved: list[str], expected: set[str], k: int) -> float:
    if not expected:
        return 0.0
    top = set(retrieved[:k])
    return len(top & expected) / len(expected)


def mrr(retrieved: list[str], expected: set[str]) -> float:
    for i, item in enumerate(retrieved, start=1):
        if item in expected:
            return 1.0 / i
    return 0.0


def precision_at_k(retrieved: list[str], expected: set[str], k: int) -> float:
    top = retrieved[:k]
    if not top:
        return 0.0
    return len(set(top) & expected) / len(top)


def load_fixture() -> list[GoldExample]:
    path = Path(__file__).resolve().parents[3] / "data" / "eval" / "sample_gold.json"
    if not path.exists():
        # Tiny built-in fixture so `make evaluate` always runs.
        return [
            GoldExample(
                issue_id="demo-1",
                queries=["oauth callback", "refresh token"],
                expected_files=["src/auth/callback.py"],
            )
        ]
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [GoldExample(**row) for row in raw]


def simulate_rankings(example: GoldExample) -> dict[str, dict[str, float]]:
    """
    Deterministic synthetic rankings for CI without network/models.

    This measures the fusion math + metric code paths. Replace with live
    HybridRetriever results when evaluating a real indexed repository.
    """
    expected = example.expected_files[0]
    dense = [expected, "src/other.py", "README.md"]
    bm25 = ["src/other.py", expected, "tests/test_other.py"]
    hybrid_rrf = reciprocal_rank_fusion(
        {
            "dense": [(1, 0.9), (2, 0.5), (3, 0.1)],
            "bm25": [(2, 4.0), (1, 3.5), (4, 1.0)],
        }
    )
    # Map synthetic ids back to paths for demo metrics.
    id_to_path = {1: expected, 2: "src/other.py", 3: "README.md", 4: "tests/test_other.py"}
    hybrid = [
        id_to_path[i]
        for i, _ in sorted(hybrid_rrf.items(), key=lambda x: x[1], reverse=True)
        if i in id_to_path
    ]
    return {
        "dense": {"list": dense},
        "bm25": {"list": bm25},
        "hybrid": {"list": hybrid},
    }


def run_benchmark() -> None:
    examples = load_fixture()
    systems = ["dense", "bm25", "hybrid"]
    print(f"{'system':20} {'Recall@5':>10} {'MRR':>8} {'P@5':>8}")
    for system in systems:
        recalls = []
        mrrs = []
        precs = []
        for ex in examples:
            rankings = simulate_rankings(ex)
            retrieved = rankings[system]["list"]
            expected = set(ex.expected_files)
            recalls.append(recall_at_k(retrieved, expected, 5))
            mrrs.append(mrr(retrieved, expected))
            precs.append(precision_at_k(retrieved, expected, 5))
        print(
            f"{system:20} {sum(recalls)/len(recalls):10.2f} "
            f"{sum(mrrs)/len(mrrs):8.2f} {sum(precs)/len(precs):8.2f}"
        )
    print("\nNote: demo rankings are synthetic until you wire live HybridRetriever eval.")


if __name__ == "__main__":
    run_benchmark()
