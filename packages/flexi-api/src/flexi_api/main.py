"""FastAPI app factory + entrypoint."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from flexi_core.runtime import FlexiEngine, PubSub
from flexi_core.utils.logging import configure_logging, get_logger

from flexi_api.routers import agents, agentsets, mcp, runs, stream, tools, workflows
from flexi_api.settings import get_settings

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()
    pubsub = PubSub()
    engine = FlexiEngine(
        db_path=settings.DB_PATH,
        pubsub=pubsub,
        workspace_root=settings.WORKSPACE_DIR,
    )
    await engine.start()
    app.state.engine = engine
    app.state.pubsub = pubsub
    app.state.settings = settings
    log.info(
        "api.started",
        api_host=settings.API_HOST,
        api_port=settings.API_PORT,
        ollama=settings.OLLAMA_HOST,
        db=str(settings.DB_PATH),
    )
    try:
        yield
    finally:
        await engine.stop()
        log.info("api.stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Flexi-Agent API",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS for the Next.js dev server.
    settings = get_settings()
    web_origin = f"http://localhost:{settings.WEB_PORT}"
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[web_origin, "http://127.0.0.1:" + str(settings.WEB_PORT)],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(workflows.router, prefix="/api", tags=["workflows"])
    app.include_router(agents.router, prefix="/api", tags=["agents"])
    app.include_router(agentsets.router, prefix="/api", tags=["agentsets"])
    app.include_router(tools.router, prefix="/api", tags=["tools"])
    app.include_router(runs.router, prefix="/api", tags=["runs"])
    app.include_router(mcp.router, prefix="/api", tags=["mcp"])
    app.include_router(stream.router, tags=["stream"])

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    """Entrypoint for `flexi-api` console script."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "flexi_api.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=os.environ.get("FLEXI_API_RELOAD", "1") == "1",
    )


if __name__ == "__main__":
    run()
