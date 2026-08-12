"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from issuepilot import __version__
from issuepilot.api.routes import analyses, graph, health, models, repositories, search, settings
from issuepilot.config import get_settings
from issuepilot.db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    await init_db()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title=cfg.app_name,
        description=(
            "Open Source Contribution Assistant — convert GitHub issues into "
            "repository-grounded implementation plans. No paid API required."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, prefix="/api", tags=["health"])
    app.include_router(repositories.router, prefix="/api", tags=["repositories"])
    app.include_router(search.router, prefix="/api", tags=["search"])
    app.include_router(graph.router, prefix="/api", tags=["graph"])
    app.include_router(analyses.router, prefix="/api", tags=["analyses"])
    app.include_router(models.router, prefix="/api", tags=["models"])
    app.include_router(settings.router, prefix="/api", tags=["settings"])
    return app


app = create_app()


def run() -> None:
    import uvicorn

    cfg = get_settings()
    uvicorn.run(
        "issuepilot.api.main:app",
        host=cfg.api_host,
        port=cfg.api_port,
        reload=cfg.app_env == "development",
    )


if __name__ == "__main__":
    run()
