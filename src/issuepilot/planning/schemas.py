"""Structured planning schemas — never trust unconstrained LLM text as state."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RelevantCodeLocation(BaseModel):
    file_path: str
    symbol: str | None = None
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    relevance_reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_chunk_id: int | None = None


class IssueAnalysis(BaseModel):
    issue_type: Literal["bug", "feature", "refactor", "docs", "test", "unknown"] = "unknown"
    summary: str
    current_behavior: str | None = None
    expected_behavior: str | None = None
    acceptance_criteria: list[str] = Field(default_factory=list)
    mentioned_files: list[str] = Field(default_factory=list)
    mentioned_symbols: list[str] = Field(default_factory=list)
    error_strings: list[str] = Field(default_factory=list)
    technical_concepts: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ImplementationStep(BaseModel):
    order: int = Field(ge=1)
    title: str
    file_path: str
    symbol: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    change_summary: str
    reasoning: str
    evidence: str
    confidence: float = Field(ge=0.0, le=1.0)


class TestRecommendation(BaseModel):
    kind: Literal["existing", "suggested"]
    file_path: str | None = None
    description: str
    related_symbol: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class Risk(BaseModel):
    description: str
    severity: Literal["low", "medium", "high"] = "medium"
    mitigation: str | None = None


class EdgeCase(BaseModel):
    description: str
    handling_suggestion: str | None = None


class SimilarImplementation(BaseModel):
    file_path: str
    symbol: str | None = None
    why_similar: str
    confidence: float = Field(ge=0.0, le=1.0)


class ImplementationPlan(BaseModel):
    issue_summary: str
    root_cause_or_required_behavior: str
    repository_areas: list[str] = Field(default_factory=list)
    relevant_files: list[RelevantCodeLocation] = Field(default_factory=list)
    relevant_symbols: list[str] = Field(default_factory=list)
    similar_implementations: list[SimilarImplementation] = Field(default_factory=list)
    dependency_notes: list[str] = Field(default_factory=list)
    implementation_strategy: str
    steps: list[ImplementationStep] = Field(default_factory=list)
    tests_to_update: list[TestRecommendation] = Field(default_factory=list)
    tests_to_add: list[TestRecommendation] = Field(default_factory=list)
    edge_cases: list[EdgeCase] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    commands_to_run: list[str] = Field(default_factory=list)
    expected_result: str | None = None
    unknowns: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    confidence_notes: str = Field(
        default="Confidence is a heuristic combining retrieval agreement and model certainty."
    )
