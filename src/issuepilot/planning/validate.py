"""Citation validation — reject invented files/symbols/lines."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from issuepilot.db.models import CodeChunk, IndexedFile, Symbol
from issuepilot.planning.schemas import ImplementationPlan, RelevantCodeLocation


@dataclass
class ValidationIssue:
    field: str
    message: str
    value: str | None = None


async def file_exists(db: AsyncSession, repository_id: int, file_path: str) -> bool:
    result = await db.execute(
        select(IndexedFile.id).where(
            IndexedFile.repository_id == repository_id,
            IndexedFile.path == file_path,
        )
    )
    return result.scalar_one_or_none() is not None


async def symbol_exists(
    db: AsyncSession,
    repository_id: int,
    *,
    file_path: str | None,
    symbol: str,
) -> bool:
    stmt = select(Symbol.id).where(
        Symbol.repository_id == repository_id,
        Symbol.name == symbol,
    )
    if file_path:
        stmt = stmt.where(Symbol.file_path == file_path)
    result = await db.execute(stmt)
    return result.scalar_one_or_none() is not None


async def line_range_valid(
    db: AsyncSession,
    repository_id: int,
    *,
    file_path: str,
    start_line: int | None,
    end_line: int | None,
) -> bool:
    if start_line is None or end_line is None:
        return True
    if start_line < 1 or end_line < start_line:
        return False
    result = await db.execute(
        select(CodeChunk.id).where(
            CodeChunk.repository_id == repository_id,
            CodeChunk.file_path == file_path,
            CodeChunk.start_line <= end_line,
            CodeChunk.end_line >= start_line,
        )
    )
    return result.scalar_one_or_none() is not None


async def validate_plan(
    db: AsyncSession,
    repository_id: int,
    plan: ImplementationPlan,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    async def check_location(
        *,
        field: str,
        file_path: str,
        symbol: str | None,
        start_line: int | None,
        end_line: int | None,
    ) -> None:
        if not await file_exists(db, repository_id, file_path):
            issues.append(
                ValidationIssue(
                    field=field,
                    message="Referenced file does not exist in the indexed repository",
                    value=file_path,
                )
            )
            return
        if symbol and not await symbol_exists(
            db, repository_id, file_path=file_path, symbol=symbol
        ):
            issues.append(
                ValidationIssue(
                    field=field,
                    message="Referenced symbol was not found in the index for this file",
                    value=f"{file_path}::{symbol}",
                )
            )
        if not await line_range_valid(
            db,
            repository_id,
            file_path=file_path,
            start_line=start_line,
            end_line=end_line,
        ):
            issues.append(
                ValidationIssue(
                    field=field,
                    message="Referenced line range does not overlap any indexed chunk",
                    value=f"{file_path}:{start_line}-{end_line}",
                )
            )

    for i, loc in enumerate(plan.relevant_files):
        await check_location(
            field=f"relevant_files[{i}]",
            file_path=loc.file_path,
            symbol=loc.symbol,
            start_line=loc.start_line,
            end_line=loc.end_line,
        )

    for i, step in enumerate(plan.steps):
        await check_location(
            field=f"steps[{i}]",
            file_path=step.file_path,
            symbol=step.symbol,
            start_line=step.start_line,
            end_line=step.end_line,
        )

    for i, sim in enumerate(plan.similar_implementations):
        if not await file_exists(db, repository_id, sim.file_path):
            issues.append(
                ValidationIssue(
                    field=f"similar_implementations[{i}]",
                    message="Similar implementation file not in index",
                    value=sim.file_path,
                )
            )

    for i, test in enumerate(plan.tests_to_update):
        if test.kind == "existing" and test.file_path:
            if not await file_exists(db, repository_id, test.file_path):
                issues.append(
                    ValidationIssue(
                        field=f"tests_to_update[{i}]",
                        message="Existing test file not found in index",
                        value=test.file_path,
                    )
                )

    return issues


async def repair_plan(
    db: AsyncSession,
    repository_id: int,
    plan: ImplementationPlan,
    issues: list[ValidationIssue],
) -> ImplementationPlan:
    """Drop unverifiable citations rather than inventing replacements."""
    bad_files = {
        i.value
        for i in issues
        if i.value and "::" not in i.value and ":" not in i.value.split("/")[-1]
    }
    # Also include plain file paths from "file does not exist" issues.
    bad_files |= {
        i.value
        for i in issues
        if i.value and "does not exist" in i.message
    }
    bad_symbols = {
        i.value.split("::", 1)[1]
        for i in issues
        if i.value and "::" in i.value
    }

    kept_files: list[RelevantCodeLocation] = []
    for loc in plan.relevant_files:
        if loc.file_path in bad_files:
            continue
        if loc.symbol and loc.symbol in bad_symbols:
            loc.symbol = None
            loc.confidence = min(loc.confidence, 0.4)
        kept_files.append(loc)
    plan.relevant_files = kept_files

    kept_steps = []
    for step in plan.steps:
        if step.file_path in bad_files:
            continue
        if not await file_exists(db, repository_id, step.file_path):
            continue
        if step.symbol and step.symbol in bad_symbols:
            step.symbol = None
            step.confidence = min(step.confidence, 0.4)
        kept_steps.append(step)
    plan.steps = kept_steps

    plan.similar_implementations = [
        s for s in plan.similar_implementations if s.file_path not in bad_files
    ]
    plan.tests_to_update = [
        t
        for t in plan.tests_to_update
        if not (t.kind == "existing" and t.file_path and t.file_path in bad_files)
    ]

    if issues:
        plan.overall_confidence = max(0.1, plan.overall_confidence * 0.7)
        extras = [f"Removed unverifiable reference: {i.value}" for i in issues if i.value]
        plan.unknowns = list(dict.fromkeys([*plan.unknowns, *extras]))
    return plan
