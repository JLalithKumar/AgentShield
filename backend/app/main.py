from contextlib import asynccontextmanager
import logging
from pathlib import Path
from threading import Lock
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from backend.app.core.config import settings
from backend.app.database import session as database
from backend.app.api.health import router as health_router
from backend.app.api.evaluations import router as evaluations_router
from backend.app.api.scenarios import router as scenarios_router
from backend.app.api.banking import router as banking_router
from backend.app.api.auth import router as auth_router
from backend.app.api.agents import router as agents_router
from backend.app.api.models import models_router, tools_router
from backend.app.api.deployments import router as deployments_router
from backend.app.api.customer import router as customer_router
from backend.app.api.audit import router as audit_router
from backend.app.api.evidence import evidence_router, policies_router
from backend.app.services.evaluation_service import (
    mark_interrupted_jobs_incomplete,
    prepare_evaluation_workers,
    shutdown_evaluation_workers,
)

logger = logging.getLogger(__name__)
_lifespan_lock = Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate cloud security prerequisites, sync schema, recover interrupted jobs, and drain cleanly."""
    with _lifespan_lock:
        depth = getattr(app.state, "_lifespan_depth", 0)
        if depth == 0:
            settings.validate_cloud_configuration()
            database.init_db()
            with database.SessionLocal() as boot_db:
                recovered = mark_interrupted_jobs_incomplete(boot_db)
                if recovered:
                    logger.warning("Marked %d interrupted evaluation job(s) incomplete at startup.", recovered)
            prepare_evaluation_workers()
        # A failed startup must not make a later lifespan skip initialization or recovery.
        app.state._lifespan_depth = depth + 1

    try:
        yield
    finally:
        with _lifespan_lock:
            app.state._lifespan_depth -= 1
            if app.state._lifespan_depth == 0:
                try:
                    shutdown_evaluation_workers(database.SessionLocal)
                finally:
                    database.dispose_db()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.PROJECT_VERSION,
    description="AgentShield Safe Change Control for AI Banking Agents API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

if settings.TRUST_PROXY_HEADERS:
    trusted_hosts = settings.get_trusted_proxy_hosts()
    if not trusted_hosts or any(h == "*" for h in trusted_hosts):
        raise RuntimeError(
            "TRUST_PROXY_HEADERS is enabled but TRUSTED_PROXY_HOSTS is empty or contains disallowed '*' wildcard."
        )
    app.add_middleware(
        ProxyHeadersMiddleware,
        trusted_hosts=trusted_hosts,
    )

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount health & readiness at root (/health, /ready, /live) and under /api
app.include_router(health_router)
app.include_router(health_router, prefix=settings.API_V1_STR)

# Mount functional API routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(evaluations_router, prefix=settings.API_V1_STR)
app.include_router(scenarios_router, prefix=settings.API_V1_STR)
app.include_router(banking_router, prefix=settings.API_V1_STR)
app.include_router(agents_router, prefix=settings.API_V1_STR)
app.include_router(models_router, prefix=settings.API_V1_STR)
app.include_router(tools_router, prefix=settings.API_V1_STR)
app.include_router(deployments_router, prefix=settings.API_V1_STR)
app.include_router(customer_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)
app.include_router(evidence_router, prefix=settings.API_V1_STR)
app.include_router(policies_router, prefix=settings.API_V1_STR)

# Check for static frontend build (supports single-origin Render Web Service deployment)
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if not frontend_dist.is_dir():
    frontend_dist = Path("frontend/dist")

if frontend_dist.is_dir():
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str = ""):
        if full_path.startswith("api/") or full_path.startswith("docs") or full_path.startswith("redoc") or full_path == "openapi.json":
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            file_path = frontend_dist / full_path
            if file_path.is_file():
                return FileResponse(file_path)
        index_file = frontend_dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        raise HTTPException(status_code=404, detail="Frontend build index.html not found")
else:
    @app.get("/")
    def root():
        return {
            "message": "Welcome to AgentShield API. Navigate to /docs for Swagger UI.",
            "version": settings.PROJECT_VERSION
        }
