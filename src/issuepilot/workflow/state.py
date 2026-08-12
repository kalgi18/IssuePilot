"""LangGraph (or sequential fallback) analysis workflow state."""

from __future__ import annotations

from typing import Any, TypedDict

from issuepilot.planning.schemas import ImplementationPlan, IssueAnalysis
from issuepilot.retrieval.fusion import RetrievalCandidate


class AnalysisState(TypedDict, total=False):
    analysis_id: int
    repository_id: int
    issue_id: int
    repository_url: str
    owner: str
    name: str
    commit_sha: str | None
    issue_number: int
    issue_title: str
    issue_body: str
    issue_labels: list[Any]
    issue_comments: list[Any]
    index_status: str
    index_progress: dict[str, Any]
    issue_analysis: dict[str, Any]
    queries: list[str]
    candidates: list[dict[str, Any]]
    graph_expansions: list[dict[str, Any]]
    related_tests: list[dict[str, Any]]
    similar_implementations: list[dict[str, Any]]
    plan: dict[str, Any]
    validation_issues: list[dict[str, Any]]
    overall_confidence: float
    progress: list[dict[str, Any]]
    errors: list[str]
    llm_model: str
    ui_mode: str


def append_progress(state: AnalysisState, step: str, message: str) -> list[dict[str, Any]]:
    progress = list(state.get("progress") or [])
    progress.append({"step": step, "message": message})
    return progress
