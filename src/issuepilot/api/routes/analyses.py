"""Analysis endpoints — runs grounded LangGraph/sequential workflow."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from issuepilot.config import get_settings
from issuepilot.db import get_db, get_session_factory
from issuepilot.db.models import Analysis, ImplementationPlan, Issue, Repository, RetrievalTrace
from issuepilot.github import GitHubAPIError, GitHubRateLimitError, parse_issue_ref, parse_repository_url
from issuepilot.indexing.service import fetch_and_store_issue, upsert_repository_from_github
from issuepilot.schemas import AnalysisOut, AnalyzeRequest
from issuepilot.workflow import run_analysis_workflow
from issuepilot.workflow.state import AnalysisState

logger = logging.getLogger(__name__)
router = APIRouter()

# In-memory progress fanout for SSE (single-process local app).
_PROGRESS: dict[int, list[dict]] = {}


def _spawn_background(coro):
    """Indirection so tests can patch without breaking asyncio globally."""
    return asyncio.create_task(coro)


def _to_out(analysis: Analysis) -> AnalysisOut:
    return AnalysisOut(
        id=analysis.id,
        repository_id=analysis.repository_id,
        issue_id=analysis.issue_id,
        status=analysis.status,
        commit_sha=analysis.commit_sha,
        ui_mode=analysis.ui_mode,
        llm_provider=analysis.llm_provider,
        llm_model=analysis.llm_model,
        progress=analysis.progress_json or [],
        error_message=analysis.error_message,
        created_at=analysis.created_at,
        completed_at=analysis.completed_at,
    )


@router.get("/analyses", response_model=list[AnalysisOut])
async def list_analyses(db: AsyncSession = Depends(get_db)) -> list[AnalysisOut]:
    result = await db.execute(select(Analysis).order_by(Analysis.created_at.desc()).limit(50))
    return [_to_out(a) for a in result.scalars().all()]


async def _run_workflow_background(analysis_id: int) -> None:
    factory = get_session_factory()
    async with factory() as db:
        try:
            analysis = await db.get(Analysis, analysis_id)
            if not analysis:
                return
            issue = await db.get(Issue, analysis.issue_id)
            repo = await db.get(Repository, analysis.repository_id)
            if not issue or not repo:
                analysis.status = "failed"
                analysis.error_message = "Missing issue or repository"
                await db.commit()
                return

            analysis.status = "running"
            await db.commit()

            initial: AnalysisState = {
                "analysis_id": analysis.id,
                "repository_id": repo.id,
                "issue_id": issue.id,
                "repository_url": repo.url,
                "owner": repo.owner,
                "name": repo.name,
                "commit_sha": repo.commit_sha,
                "issue_number": issue.number,
                "issue_title": issue.title,
                "issue_body": issue.body or "",
                "issue_labels": issue.labels_json or [],
                "issue_comments": issue.comments_json or [],
                "index_status": repo.index_status,
                "progress": analysis.progress_json or [],
                "ui_mode": analysis.ui_mode,
                "errors": [],
            }

            async def on_progress(state: AnalysisState) -> None:
                _PROGRESS[analysis_id] = list(state.get("progress") or [])
                row = await db.get(Analysis, analysis_id)
                if row:
                    row.progress_json = list(state.get("progress") or [])
                    row.llm_model = state.get("llm_model")
                    row.commit_sha = state.get("commit_sha")
                    await db.commit()

            final_state = await run_analysis_workflow(db, initial, on_progress=on_progress)
            analysis = await db.get(Analysis, analysis_id)
            if analysis:
                if final_state.get("errors") and not final_state.get("plan"):
                    analysis.status = "failed"
                    analysis.error_message = "; ".join(final_state.get("errors") or [])
                else:
                    analysis.status = "completed"
                analysis.progress_json = final_state.get("progress") or []
                analysis.llm_model = final_state.get("llm_model")
                from datetime import datetime, timezone

                analysis.completed_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception as exc:
            logger.exception("Background analysis %s failed", analysis_id)
            await db.rollback()
            async with factory() as db2:
                analysis = await db2.get(Analysis, analysis_id)
                if analysis:
                    analysis.status = "failed"
                    analysis.error_message = str(exc)
                    await db2.commit()


@router.post("/issues/analyze", response_model=AnalysisOut, status_code=202)
async def analyze_issue(
    payload: AnalyzeRequest,
    db: AsyncSession = Depends(get_db),
) -> AnalysisOut:
    try:
        parse_repository_url(payload.repository_url)
        parse_issue_ref(payload.issue)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    settings = get_settings()
    progress: list[dict] = []

    try:
        repo, meta = await upsert_repository_from_github(
            db, payload.repository_url, clone=False
        )
        progress.append(
            {
                "step": "repository_loaded",
                "message": f"Loaded {repo.owner}/{repo.name}",
                "commit_sha": meta.get("commit_sha"),
            }
        )
        issue = await fetch_and_store_issue(db, repo, payload.issue)
        progress.append(
            {
                "step": "issue_fetched",
                "message": f"Fetched issue #{issue.number}: {issue.title}",
            }
        )
    except GitHubRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    progress.append({"step": "queued", "message": "Analysis workflow queued"})

    analysis = Analysis(
        issue_id=issue.id,
        repository_id=repo.id,
        commit_sha=repo.commit_sha,
        status="queued",
        ui_mode=payload.ui_mode,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        progress_json=progress,
    )
    db.add(analysis)
    await db.flush()
    await db.refresh(analysis)
    await db.commit()
    _PROGRESS[analysis.id] = list(progress)

    _spawn_background(_run_workflow_background(analysis.id))
    return _to_out(analysis)


@router.get("/analyses/{analysis_id}", response_model=AnalysisOut)
async def get_analysis(
    analysis_id: int,
    db: AsyncSession = Depends(get_db),
) -> AnalysisOut:
    analysis = await db.get(Analysis, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return _to_out(analysis)


@router.get("/analyses/{analysis_id}/plan")
async def get_plan(analysis_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    analysis = await db.get(Analysis, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    result = await db.execute(
        select(ImplementationPlan).where(ImplementationPlan.analysis_id == analysis_id)
    )
    plan = result.scalar_one_or_none()
    return {
        "analysis_id": analysis_id,
        "status": analysis.status,
        "plan": plan.plan_json if plan else None,
        "overall_confidence": plan.overall_confidence if plan else None,
    }


@router.get("/analyses/{analysis_id}/retrieval")
async def get_retrieval(analysis_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    analysis = await db.get(Analysis, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    result = await db.execute(
        select(RetrievalTrace).where(RetrievalTrace.analysis_id == analysis_id)
    )
    trace = result.scalar_one_or_none()
    return {
        "analysis_id": analysis_id,
        "trace": {
            "candidates": trace.candidates_json if trace else {},
            "selected_chunks": trace.selected_chunks_json if trace else [],
            "scores": trace.scores_json if trace else {},
        },
    }


@router.get("/analyses/{analysis_id}/graph")
async def get_analysis_graph(analysis_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    from issuepilot.graph import load_graph_from_db

    analysis = await db.get(Analysis, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    graph = await load_graph_from_db(db, analysis.repository_id)
    result = await db.execute(
        select(RetrievalTrace).where(RetrievalTrace.analysis_id == analysis_id)
    )
    trace = result.scalar_one_or_none()
    seeds = []
    selected = (trace.selected_chunks_json if trace else []) or []
    for c in selected[:8]:
        if isinstance(c, dict) and c.get("file_path"):
            seeds.append(f"{c['file_path']}::{c.get('symbol') or c['file_path']}")
    payload = graph.subgraph_payload(seeds, radius=1) if seeds else {
        "nodes": [],
        "edges": [],
    }
    return {"analysis_id": analysis_id, **payload}


@router.get("/analyses/{analysis_id}/issue")
async def get_analysis_issue(
    analysis_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    analysis = await db.get(Analysis, analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    issue = await db.get(Issue, analysis.issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    return {
        "number": issue.number,
        "title": issue.title,
        "body": issue.body,
        "labels": issue.labels_json or [],
        "comments": issue.comments_json or [],
        "state": issue.state,
        "html_url": issue.html_url,
        "untrusted_content": True,
    }


@router.get("/analyses/{analysis_id}/events")
async def analysis_events(analysis_id: int) -> EventSourceResponse:
    async def event_generator():
        last_len = 0
        for _ in range(300):  # ~5 minutes at 1s
            progress = _PROGRESS.get(analysis_id) or []
            if len(progress) != last_len:
                last_len = len(progress)
                yield {"event": "progress", "data": str(progress)}
            # Check DB completion periodically
            factory = get_session_factory()
            async with factory() as db:
                analysis = await db.get(Analysis, analysis_id)
                if analysis and analysis.status in {"completed", "failed"}:
                    yield {
                        "event": "done",
                        "data": analysis.status,
                    }
                    return
            await asyncio.sleep(1)
        yield {"event": "timeout", "data": "still running"}

    return EventSourceResponse(event_generator())
