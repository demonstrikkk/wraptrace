"""HTTP surface for WarpTrace.

Routes are thin adapters over application services. Run execution is selected
through the orchestrator registry; no route imports a concrete graph.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.manager import RunConflict, RunManager, RunNotFound
from app.api.routes import catalog, chat_stream, memory, patches, runs
from app.api.routes import settings as settings_routes
from app.config.providers import ConfigError, resolve_modes
from app.config.settings import PROJECT_ROOT, Settings, get_settings
from app.models.errors import MemoryEntryNotFound, MemoryWriteRejected, PolicyViolation
from app.orchestration import OrchestrationError, OrchestratorRegistry
from app.services import CatalogService, ProfileService, RunService, ServiceConflict

CONSOLE = Path(__file__).with_name("console.html")
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    orchestrators = OrchestratorRegistry()
    manager = RunManager(resolved_settings, orchestrators)
    run_service = RunService(resolved_settings, manager)
    catalog_service = CatalogService(resolved_settings, manager, orchestrators)
    profile_service = ProfileService(resolved_settings, manager)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        run_service.close()
        store = getattr(app.state, "memory_store", None)
        if store is not None:
            store.close()

    app = FastAPI(
        title="WarpTrace",
        version="0.2.0",
        description="Evidence-weighted GPU/training incident investigation",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.orchestrators = orchestrators
    app.state.manager = manager
    app.state.run_service = run_service
    app.state.catalog_service = catalog_service
    app.state.profile_service = profile_service

    if resolved_settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    @app.exception_handler(RunNotFound)
    async def run_not_found(_: Request, exc: RunNotFound) -> JSONResponse:
        detail = exc.args[0] if exc.args else "run not found"
        return JSONResponse(status_code=404, content={"detail": str(detail)})

    @app.exception_handler(RunConflict)
    async def run_conflict(_: Request, exc: RunConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ServiceConflict)
    async def service_conflict(_: Request, exc: ServiceConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ConfigError)
    async def config_error(_: Request, exc: ConfigError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(OrchestrationError)
    async def orchestration_error(_: Request, exc: OrchestrationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(PolicyViolation)
    async def policy_error(_: Request, exc: PolicyViolation) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(MemoryWriteRejected)
    async def memory_rejected(_: Request, exc: MemoryWriteRejected) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc), "reason": exc.reason})

    @app.exception_handler(MemoryEntryNotFound)
    async def memory_not_found(_: Request, exc: MemoryEntryNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.get("/console", response_class=HTMLResponse)
    def legacy_console() -> HTMLResponse:
        if not CONSOLE.is_file():
            return HTMLResponse("console.html is missing", status_code=500)
        return HTMLResponse(CONSOLE.read_text(encoding="utf-8"))

    @app.get("/", response_class=HTMLResponse)
    def console() -> HTMLResponse:
        if FRONTEND_INDEX.is_file():
            return HTMLResponse(FRONTEND_INDEX.read_text(encoding="utf-8"))
        if not CONSOLE.is_file():
            return HTMLResponse("console.html is missing", status_code=500)
        return HTMLResponse(CONSOLE.read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health() -> Any:
        try:
            modes = resolve_modes(resolved_settings)
        except ConfigError as exc:
            return JSONResponse(status_code=503, content={"ok": False, "detail": str(exc)})

        return {
            "ok": True,
            "version": app.version,
            "modes": modes.as_dict(),
            "repository_root": str(resolved_settings.repository_root),
            "fixture_root": str(resolved_settings.fixture_root),
            "approval_required": resolved_settings.approval_required,
            "orchestrators": orchestrators.describe(),
            "features": {
                "tools": True,
                "incidents": True,
                "history": True,
                "patches": True,
                "verifications": True,
                "evidence": True,
                "profiling": True,
                "profile_comparison": True,
                "per_run_tools_mode": True,
                "orchestrator_selection": True,
                "archived_event_stream": True,
                "chat_streaming": True,
                "chat_progress_bridge": True,
            },
        }

    app.include_router(runs.router)
    app.include_router(chat_stream.router)
    app.include_router(patches.router)
    app.include_router(catalog.router)
    app.include_router(memory.router)
    app.include_router(settings_routes.router)

    frontend_assets = FRONTEND_DIST / "assets"
    if frontend_assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(frontend_assets)), name="frontend-assets")

    for spa_route in (
        "/chat",
        "/chat/{subpath:path}",
        "/overview",
        "/investigations",
        "/investigations/{subpath:path}",
        "/history",
        "/memory",
        "/patches",
        "/patches/{subpath:path}",
        "/verification",
        "/verification/{subpath:path}",
        "/tools",
    ):
        app.add_api_route(spa_route, console, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)

    return app


app = create_app()


__all__ = ["app", "create_app"]
