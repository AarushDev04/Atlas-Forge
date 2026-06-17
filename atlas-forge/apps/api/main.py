"""Atlas Forge FastAPI application entry point.

Endpoints:
  POST /api/v1/query          — main query endpoint (runs LangGraph agent)
  POST /api/v1/ingest         — trigger ingestion pipeline
  GET  /api/v1/ingest/status  — ingestion pipeline status
  POST /api/v1/feedback       — submit human feedback
  POST /api/v1/eval/run       — trigger Ragas evaluation run
  GET  /api/v1/eval/results   — poll evaluation results
  GET  /api/v1/settings       — read system configuration (non-secret)
  GET  /api/v1/health         — health check (public)
  GET  /metrics               — Prometheus metrics

Security:
  All /api/v1/* routes (except /health) require the X-API-Key header to
  match the API_SECRET_KEY environment variable when API_AUTH_ENABLED=true.

Rate limiting (per IP, via SlowAPI):
  POST /query      → 20/minute
  POST /ingest     → 5/hour
  POST /eval/run   → 3/hour
  POST /feedback   → 120/minute
  Default          → 200/minute
"""

from __future__ import annotations

import os
import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware

from apps.api.rate_limiter import limiter
from apps.api.routers import query, ingest, eval_router, feedback, settings as settings_router
from cache.service import init_cache_service
from observability.metrics import start_metrics_server

log = structlog.get_logger(__name__)

# ── Environment config ─────────────────────────────────────────────────────────

_API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "")
_AUTH_ENABLED: bool = os.getenv("API_AUTH_ENABLED", "true").lower() == "true"

# Paths exempt from API-key authentication
_AUTH_EXEMPT: frozenset[str] = frozenset({
    "/api/v1/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/metrics",
})

# ── Lifespan ───────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("atlas_forge.starting", auth_enabled=_AUTH_ENABLED)
    start_metrics_server()
    try:
        await init_cache_service()
        log.info("atlas_forge.cache_ready")
    except Exception as exc:
        log.warning("atlas_forge.cache_unavailable", error=str(exc))
    yield
    log.info("atlas_forge.shutdown")


# ── Application ────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Atlas Forge API",
    description="Agentic Hybrid RAG Research OS",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── Auth middleware ────────────────────────────────────────────────────────────

class APIKeyMiddleware(BaseHTTPMiddleware):
    """Validates X-API-Key header against API_SECRET_KEY env var.

    Bypassed when:
      - API_AUTH_ENABLED=false   (dev mode)
      - API_SECRET_KEY is unset  (fail-open with a loud warning on startup)
      - Path is in _AUTH_EXEMPT
    """

    async def dispatch(self, request: Request, call_next):
        if not _AUTH_ENABLED:
            return await call_next(request)

        if request.url.path in _AUTH_EXEMPT:
            return await call_next(request)

        if not _API_SECRET_KEY:
            # Key not configured — fail-open but log a loud warning every request
            log.warning(
                "auth.no_secret_key_configured",
                path=request.url.path,
                note="Set API_SECRET_KEY in environment to enforce authentication.",
            )
            return await call_next(request)

        client_key = request.headers.get("X-API-Key", "")
        if not client_key or client_key != _API_SECRET_KEY:
            log.warning(
                "auth.rejected",
                path=request.url.path,
                client_ip=request.client.host if request.client else "unknown",
            )
            return JSONResponse(
                status_code=401,
                content={
                    "detail": (
                        "Unauthorized. Supply a valid X-API-Key header. "
                        "Contact your administrator for credentials."
                    )
                },
            )

        return await call_next(request)


# ── Rate limiter ───────────────────────────────────────────────────────────────

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

# ── CORS ───────────────────────────────────────────────────────────────────────

_raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:3000",
)
_allow_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Auth middleware is added AFTER CORS so preflight OPTIONS requests are
#    handled by CORS before auth runs (avoid failing preflight checks).
app.add_middleware(APIKeyMiddleware)

# ── Routers ────────────────────────────────────────────────────────────────────

app.include_router(query.router,           prefix="/api/v1", tags=["Query"])
app.include_router(ingest.router,          prefix="/api/v1", tags=["Ingestion"])
app.include_router(eval_router.router,     prefix="/api/v1", tags=["Evaluation"])
app.include_router(feedback.router,        prefix="/api/v1", tags=["Feedback"])
app.include_router(settings_router.router, prefix="/api/v1", tags=["Settings"])


# ── Public health check (exempt from auth) ─────────────────────────────────────

@app.get("/api/v1/health", tags=["Health"])
async def health():
    return {
        "status": "healthy",
        "version": "0.1.0",
        "auth_enabled": _AUTH_ENABLED,
    }
