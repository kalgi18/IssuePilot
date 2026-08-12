"""Citation validation tests."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from issuepilot.db import Base
from issuepilot.db.models import CodeChunk, IndexedFile, Repository, Symbol
from issuepilot.planning.schemas import ImplementationPlan, ImplementationStep, RelevantCodeLocation
from issuepilot.planning.validate import repair_plan, validate_plan


@pytest.fixture
async def db_session(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'v.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.commit()
    await engine.dispose()


@pytest.mark.asyncio
async def test_rejects_invented_file(db_session: AsyncSession) -> None:
    repo = Repository(owner="o", name="r", url="https://github.com/o/r")
    db_session.add(repo)
    await db_session.flush()
    f = IndexedFile(
        repository_id=repo.id, path="src/real.py", content_hash="x", language="python"
    )
    db_session.add(f)
    await db_session.flush()
    db_session.add(
        CodeChunk(
            file_id=f.id,
            repository_id=repo.id,
            file_path="src/real.py",
            symbol="real_fn",
            symbol_type="function_definition",
            start_line=1,
            end_line=10,
            content="def real_fn():\n    return 1\n",
            content_hash="c",
        )
    )
    db_session.add(
        Symbol(
            repository_id=repo.id,
            name="real_fn",
            kind="function_definition",
            file_path="src/real.py",
            start_line=1,
            end_line=10,
        )
    )
    await db_session.flush()

    plan = ImplementationPlan(
        issue_summary="x",
        root_cause_or_required_behavior="y",
        implementation_strategy="z",
        relevant_files=[
            RelevantCodeLocation(
                file_path="src/fake.py",
                symbol="nope",
                start_line=1,
                end_line=2,
                relevance_reason="invented",
                confidence=0.9,
            )
        ],
        steps=[
            ImplementationStep(
                order=1,
                title="change fake",
                file_path="src/fake.py",
                symbol="nope",
                start_line=1,
                end_line=2,
                change_summary="bad",
                reasoning="bad",
                evidence="none",
                confidence=0.9,
            )
        ],
        overall_confidence=0.9,
    )
    issues = await validate_plan(db_session, repo.id, plan)
    assert issues
    repaired = await repair_plan(db_session, repo.id, plan, issues)
    assert repaired.relevant_files == []
    assert repaired.steps == []
    assert repaired.overall_confidence < 0.9
