"""Analysis workflow nodes — independently testable."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.config import get_settings
from issuepilot.db.models import CodeChunk, ImplementationPlan as PlanRow
from issuepilot.db.models import Analysis, Issue, Repository, RetrievalTrace
from issuepilot.graph import expand_candidates_with_graph, load_graph_from_db
from issuepilot.indexing.indexer import index_repository
from issuepilot.llm import create_llm_provider
from issuepilot.llm.prompts import render_prompt
from issuepilot.planning.schemas import ImplementationPlan, IssueAnalysis
from issuepilot.planning.validate import repair_plan, validate_plan
from issuepilot.retrieval.embeddings import HashEmbeddingProvider, create_embedding_provider
from issuepilot.retrieval.hybrid import HybridRetriever, candidates_to_json
from issuepilot.retrieval.rerank import create_reranker
from issuepilot.workflow.state import AnalysisState, append_progress

logger = logging.getLogger(__name__)


async def _get_repo_issue(db: AsyncSession, state: AnalysisState) -> tuple[Repository, Issue]:
    repo = await db.get(Repository, state["repository_id"])
    issue = await db.get(Issue, state["issue_id"])
    if not repo or not issue:
        raise RuntimeError("Repository or issue missing for analysis")
    return repo, issue


async def node_ensure_index(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    repo, _issue = await _get_repo_issue(db, state)
    if repo.index_status != "ready" or not repo.local_path:
        progress = append_progress(state, "indexing", "Indexing repository…")
        try:
            stats = await index_repository(db, repo)
            return {
                **state,
                "commit_sha": repo.commit_sha,
                "index_status": repo.index_status,
                "index_progress": stats,
                "progress": append_progress(
                    {**state, "progress": progress},
                    "index_ready",
                    f"Indexed {stats.get('files_scanned', 0)} files "
                    f"({stats.get('reused', 0)} reused)",
                ),
            }
        except Exception as exc:
            errors = list(state.get("errors") or [])
            errors.append(f"Indexing failed: {exc}")
            return {
                **state,
                "progress": append_progress(state, "index_failed", str(exc)),
                "errors": errors,
            }
    return {
        **state,
        "commit_sha": repo.commit_sha,
        "index_status": repo.index_status,
        "index_progress": repo.index_progress or {},
        "progress": append_progress(state, "index_checked", "Repository index ready"),
    }


async def node_analyze_issue(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    llm = await create_llm_provider()
    prompt = render_prompt(
        "issue_analysis.txt",
        title=state.get("issue_title") or "",
        body=state.get("issue_body") or "",
        labels=str(state.get("issue_labels") or []),
        comments=str(state.get("issue_comments") or [])[:4000],
    )
    analysis = await llm.generate_structured(schema=IssueAnalysis, user_prompt=prompt)
    queries = list(analysis.search_queries)
    if analysis.mentioned_files:
        queries.extend(analysis.mentioned_files)
    if analysis.mentioned_symbols:
        queries.extend(analysis.mentioned_symbols)
    if not queries:
        queries = [state.get("issue_title") or "implementation"]
    return {
        **state,
        "issue_analysis": analysis.model_dump(),
        "queries": list(dict.fromkeys(queries))[:12],
        "llm_model": llm.model_name,
        "progress": append_progress(
            state, "issue_analyzed", f"Issue analyzed ({analysis.issue_type})"
        ),
    }


async def node_retrieve(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    settings = get_settings()
    try:
        embedder = create_embedding_provider(settings)
    except Exception:
        embedder = HashEmbeddingProvider()
    retriever = HybridRetriever(repository_id=state["repository_id"], embedder=embedder)
    queries = state.get("queries") or [state.get("issue_title") or ""]
    profile = settings.hardware_profile
    top_k = {"low": 8, "balanced": 16, "high": 24}.get(profile, 16)
    candidates = await retriever.search(db, queries, top_k=top_k * 2)
    reranker = create_reranker(settings)
    candidates = await reranker.rerank(" ".join(queries), candidates, top_k=top_k)
    return {
        **state,
        "candidates": candidates_to_json(candidates),
        "progress": append_progress(
            state,
            "retrieved",
            f"{len(candidates)} candidates via hybrid retrieval ({reranker.name})",
        ),
    }


async def node_expand_graph(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    graph = await load_graph_from_db(db, state["repository_id"])
    expansions = expand_candidates_with_graph(graph, state.get("candidates") or [])
    return {
        **state,
        "graph_expansions": expansions,
        "progress": append_progress(
            state, "graph_expanded", f"{len(expansions)} dependency expansions"
        ),
    }


async def node_find_tests(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    result = await db.execute(
        select(CodeChunk).where(CodeChunk.repository_id == state["repository_id"])
    )
    tests: list[dict[str, Any]] = []
    candidate_files = {c.get("file_path") for c in (state.get("candidates") or [])}
    for chunk in result.scalars().all():
        path = (chunk.file_path or "").replace("\\", "/")
        lower = path.lower()
        if not (
            lower.startswith("tests/")
            or "/test_" in lower
            or lower.startswith("test/")
            or path.endswith("_test.py")
        ):
            continue
        # Prefer tests that share a path token with candidates
        related = any(
            part and part in path
            for cf in candidate_files
            for part in (cf or "").replace("\\", "/").split("/")[-1].split(".")[:1]
        )
        if related or len(tests) < 5:
            tests.append(
                {
                    "file_path": path,
                    "symbol": chunk.symbol,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "kind": "existing",
                }
            )
        if len(tests) >= 12:
            break
    return {
        **state,
        "related_tests": tests,
        "progress": append_progress(state, "tests_found", f"{len(tests)} related tests"),
    }


async def node_find_similar(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    # Use lower-ranked candidates as "similar" analogs after the top hit.
    cands = state.get("candidates") or []
    similar = [
        {
            "file_path": c.get("file_path"),
            "symbol": c.get("symbol"),
            "why_similar": f"Hybrid retrieval sources={c.get('sources')}",
            "confidence": min(0.8, float(c.get("rrf_score") or 0.3)),
        }
        for c in cands[1:6]
    ]
    return {
        **state,
        "similar_implementations": similar,
        "progress": append_progress(state, "similar_found", f"{len(similar)} analogs"),
    }


def _format_evidence(candidates: list[dict[str, Any]]) -> str:
    blocks = []
    for c in candidates[:12]:
        blocks.append(
            "\n".join(
                [
                    f"FILE: {c.get('file_path')}",
                    f"SYMBOL: {c.get('symbol')}",
                    f"LINES: {c.get('start_line')}-{c.get('end_line')}",
                    f"CHUNK_ID: {c.get('chunk_id')}",
                    f"SCORES: dense={c.get('dense_score')} bm25={c.get('bm25_score')} "
                    f"rrf={c.get('rrf_score')} rerank={c.get('rerank_score')}",
                    "CONTENT:",
                    str(c.get("content_preview") or ""),
                    "---",
                ]
            )
        )
    return "\n".join(blocks)


async def node_generate_plan(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    llm = await create_llm_provider()
    prompt = render_prompt(
        "implementation_plan.txt",
        issue_analysis=str(state.get("issue_analysis") or {}),
        evidence=_format_evidence(state.get("candidates") or []),
        dependencies=str(state.get("graph_expansions") or []),
        tests=str(state.get("related_tests") or []),
    )
    plan = await llm.generate_structured(schema=ImplementationPlan, user_prompt=prompt)
    # Attach similar implementations from retrieval if model omitted them.
    if not plan.similar_implementations and state.get("similar_implementations"):
        from issuepilot.planning.schemas import SimilarImplementation

        plan.similar_implementations = [
            SimilarImplementation.model_validate(s)
            for s in state["similar_implementations"]
            if s.get("file_path")
        ]
    return {
        **state,
        "plan": plan.model_dump(),
        "llm_model": llm.model_name,
        "progress": append_progress(state, "plan_generated", "Draft plan generated"),
    }


async def node_validate_and_repair(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    plan = ImplementationPlan.model_validate(state["plan"])
    issues = await validate_plan(db, state["repository_id"], plan)
    if issues:
        plan = await repair_plan(db, state["repository_id"], plan, issues)
        # Optional LLM repair pass when Ollama is up — heuristic already repaired.
        try:
            llm = await create_llm_provider()
            if llm.model_name != "heuristic":
                prompt = render_prompt(
                    "plan_repair.txt",
                    issues=str([i.__dict__ for i in issues]),
                    plan=plan.model_dump_json(),
                    evidence=_format_evidence(state.get("candidates") or []),
                )
                plan = await llm.generate_structured(
                    schema=ImplementationPlan, user_prompt=prompt
                )
                issues2 = await validate_plan(db, state["repository_id"], plan)
                if issues2:
                    plan = await repair_plan(db, state["repository_id"], plan, issues2)
                    issues = issues2
        except Exception as exc:
            logger.warning("LLM repair skipped: %s", exc)

    return {
        **state,
        "plan": plan.model_dump(),
        "validation_issues": [i.__dict__ for i in issues],
        "overall_confidence": plan.overall_confidence,
        "progress": append_progress(
            state,
            "validated",
            f"Plan validated ({len(issues)} issues repaired/removed)"
            if issues
            else "Plan citations validated",
        ),
    }


async def node_persist(db: AsyncSession, state: AnalysisState) -> AnalysisState:
    analysis = await db.get(Analysis, state["analysis_id"])
    if not analysis:
        raise RuntimeError("Analysis row missing")
    analysis.status = "completed"
    analysis.commit_sha = state.get("commit_sha")
    analysis.llm_model = state.get("llm_model")
    analysis.progress_json = state.get("progress") or []
    analysis.error_message = "; ".join(state.get("errors") or []) or None

    plan_data = state.get("plan") or {}
    existing = await db.execute(
        select(PlanRow).where(PlanRow.analysis_id == analysis.id)
    )
    plan_row = existing.scalar_one_or_none()
    if plan_row:
        plan_row.plan_json = plan_data
        plan_row.overall_confidence = state.get("overall_confidence")
    else:
        db.add(
            PlanRow(
                analysis_id=analysis.id,
                plan_json=plan_data,
                overall_confidence=state.get("overall_confidence"),
            )
        )

    trace = await db.execute(
        select(RetrievalTrace).where(RetrievalTrace.analysis_id == analysis.id)
    )
    trace_row = trace.scalar_one_or_none()
    payload = {
        "candidates": state.get("candidates") or [],
        "queries": state.get("queries") or [],
        "graph_expansions": state.get("graph_expansions") or [],
    }
    if trace_row:
        trace_row.candidates_json = payload
        trace_row.selected_chunks_json = state.get("candidates") or []
        trace_row.scores_json = {
            "overall_confidence": state.get("overall_confidence"),
            "validation_issues": state.get("validation_issues") or [],
        }
    else:
        db.add(
            RetrievalTrace(
                analysis_id=analysis.id,
                candidates_json=payload,
                selected_chunks_json=state.get("candidates") or [],
                scores_json={
                    "overall_confidence": state.get("overall_confidence"),
                    "validation_issues": state.get("validation_issues") or [],
                },
            )
        )
    await db.flush()
    return {
        **state,
        "progress": append_progress(state, "completed", "Analysis complete"),
    }
