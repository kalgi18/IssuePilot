"""Orchestrate the analysis workflow via LangGraph when available."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.workflow import nodes
from issuepilot.workflow.state import AnalysisState

logger = logging.getLogger(__name__)

NodeFn = Callable[[AsyncSession, AnalysisState], Awaitable[AnalysisState]]

PIPELINE: list[tuple[str, NodeFn]] = [
    ("ensure_repository_index", nodes.node_ensure_index),
    ("analyze_issue", nodes.node_analyze_issue),
    ("retrieve_and_rerank", nodes.node_retrieve),
    ("expand_dependency_graph", nodes.node_expand_graph),
    ("find_related_tests", nodes.node_find_tests),
    ("find_similar_implementations", nodes.node_find_similar),
    ("generate_plan", nodes.node_generate_plan),
    ("validate_references", nodes.node_validate_and_repair),
    ("persist", nodes.node_persist),
]


async def run_analysis_workflow(
    db: AsyncSession,
    initial: AnalysisState,
    *,
    on_progress: Callable[[AnalysisState], Awaitable[None]] | None = None,
) -> AnalysisState:
    """
    Run the IssuePilot analysis pipeline.

    Uses LangGraph StateGraph when installed; otherwise runs the same nodes sequentially.
    """
    try:
        from langgraph.graph import END, START, StateGraph  # noqa: F401

        return await _run_langgraph(db, initial, on_progress=on_progress)
    except Exception as exc:
        logger.info("LangGraph path unavailable (%s); using sequential runner", exc)
        return await _run_sequential(db, initial, on_progress=on_progress)


async def _run_sequential(
    db: AsyncSession,
    state: AnalysisState,
    *,
    on_progress: Callable[[AnalysisState], Awaitable[None]] | None = None,
) -> AnalysisState:
    for name, fn in PIPELINE:
        try:
            state = await fn(db, state)
            if on_progress:
                await on_progress(state)
        except Exception as exc:
            logger.exception("Workflow node %s failed", name)
            errors = list(state.get("errors") or [])
            errors.append(f"{name}: {exc}")
            state = {**state, "errors": errors}
            if on_progress:
                await on_progress(state)
            if name in {"generate_plan", "validate_references", "persist"}:
                break
    return state


async def _run_langgraph(
    db: AsyncSession,
    initial: AnalysisState,
    *,
    on_progress: Callable[[AnalysisState], Awaitable[None]] | None = None,
) -> AnalysisState:
    from langgraph.graph import END, START, StateGraph

    graph: StateGraph = StateGraph(dict)

    def make_node(fn: NodeFn):
        async def _inner(state: dict[str, Any]) -> dict[str, Any]:
            new_state = await fn(db, state)  # type: ignore[arg-type]
            if on_progress:
                await on_progress(new_state)  # type: ignore[arg-type]
            return dict(new_state)

        return _inner

    prev: Any = START
    for name, fn in PIPELINE:
        graph.add_node(name, make_node(fn))
        graph.add_edge(prev, name)
        prev = name
    graph.add_edge(prev, END)
    app = graph.compile()
    result = await app.ainvoke(dict(initial))
    return result  # type: ignore[return-value]
