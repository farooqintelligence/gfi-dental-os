"""Canonical FastAPI application for GFI Dental OS."""
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
import logging
import os
import re
import threading
import time
import traceback
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import (
    agent_swarm,
    agents,
    ai_workflows,
    appointments,
    audit_logs,
    auth,
    claims_clearinghouse,
    clinical,
    ecah,
    ecah_engine,
    enterprise,
    fleet_sync,
    license_reviews,
    model_gateway,
    connectors,
    patients,
    telephony_mesh,
    treatments,
    workforce as workforce_api,
)
from app.core.config import demo_mode_enabled, get_app_environment
from app.core.database import engine
from app.core.startup import initialize_database_for_startup, verify_postgres_runtime_role
from app.models import models as _models  # noqa: F401
from app.models import model_gateway as _model_gateway  # noqa: F401
from app.workforce.database import initialize_workforce_schema
from app.workforce.worker import WorkforceWorker, workforce_worker_enabled

logger = logging.getLogger(__name__)
APPLICATION_STARTED_AT = time.monotonic()
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
APP_ENVIRONMENT = get_app_environment()


class _SlidingWindowRateLimiter:
    """In-memory per-process sliding-window limiter (use Redis in multi-replica prod)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, bucket: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            queue = self._hits[bucket]
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if len(queue) >= limit:
                retry_after = max(1, int(window_seconds - (now - queue[0])) + 1)
                return False, retry_after
            queue.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = _SlidingWindowRateLimiter()
RATE_LIMIT_RULES: list[tuple[str, int, float]] = [
    ("/api/v1/auth/login", 20, 60.0),
    ("/api/v1/auth/register", 10, 60.0),
    ("/api/v1/auth/refresh", 30, 60.0),
    ("/api/v1/telephony/inbound-call-handler", 60, 60.0),
]


def _rate_limiting_enabled() -> bool:
    raw = os.environ.get("RATE_LIMIT_ENABLED", "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return get_app_environment() != "test"


def _request_id(request: Request) -> str:
    candidate = request.headers.get("X-Request-ID", "")
    if REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return str(uuid4())


def _safe_exception_frames(exc: Exception) -> str:
    frames = traceback.extract_tb(exc.__traceback__)[-6:]
    if not frames:
        return "unavailable"
    return " > ".join(f"{frame.name}:{frame.lineno}" for frame in frames)


initialize_database_for_startup()
initialize_workforce_schema()

workforce_worker = WorkforceWorker()
enable_workforce_worker = workforce_worker_enabled()


@asynccontextmanager
async def lifespan(application: FastAPI):
    verify_postgres_runtime_role()
    if enable_workforce_worker:
        await workforce_worker.start()
    try:
        yield
    finally:
        if enable_workforce_worker:
            await workforce_worker.stop()


_docs_enabled = APP_ENVIRONMENT != "production"
app = FastAPI(
    title="GFI Dental OS API",
    version="1.0.0",
    description="Clinic-scoped dental practice operations and AI workflows.",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
    lifespan=lifespan,
)

configured_origins = os.environ.get("CORS_ALLOWED_ORIGINS", "")
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in configured_origins.split(",")
    if origin.strip() and origin.strip() != "*"
]
if APP_ENVIRONMENT not in {"staging", "production"}:
    ALLOWED_ORIGINS.extend([
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ])
ALLOWED_ORIGINS = list(dict.fromkeys(ALLOWED_ORIGINS))

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-Request-ID",
        "X-Telephony-Webhook-Secret",
    ],
)

app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(patients.router, prefix="/api/v1", tags=["Patients"])
app.include_router(appointments.router, prefix="/api/v1", tags=["Appointments"])
app.include_router(treatments.router, prefix="/api/v1/treatments", tags=["Treatment Plans"])
app.include_router(ai_workflows.router, prefix="/api/v1")
app.include_router(ecah_engine.router)
app.include_router(claims_clearinghouse.router)
app.include_router(license_reviews.router)
app.include_router(fleet_sync.router)
app.include_router(agent_swarm.router)
app.include_router(telephony_mesh.router)
app.include_router(agents.router, prefix="/api/v1")
app.include_router(clinical.router, prefix="/api/v1")
app.include_router(enterprise.router)
app.include_router(ecah.router)
app.include_router(workforce_api.router)
app.include_router(audit_logs.router)
app.include_router(model_gateway.router)
app.include_router(connectors.router)
from app.api.v1 import governance
app.include_router(governance.router)


@app.middleware("http")
async def security_and_observability_middleware(request: Request, call_next):
    request_id = _request_id(request)
    request.state.request_id = request_id
    started = time.monotonic()

    if _rate_limiting_enabled():
        client_ip = request.client.host if request.client else "unknown"
        for prefix, limit, window in RATE_LIMIT_RULES:
            if request.url.path == prefix:
                allowed, retry_after = rate_limiter.allow(
                    f"{prefix}:{client_ip}",
                    limit,
                    window,
                )
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": {
                                "code": "RATE_LIMITED",
                                "message": "Too many requests; please retry shortly.",
                                "request_id": request_id,
                            }
                        },
                        headers={
                            "Retry-After": str(retry_after),
                            "X-Request-ID": request_id,
                        },
                    )
                break

    response = await call_next(request)
    elapsed_ms = round((time.monotonic() - started) * 1000, 2)

    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if APP_ENVIRONMENT in {"staging", "production"}:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=63072000; includeSubDomains",
        )

    # Structured PHI-safe request log (never records query strings, bodies, or auth headers).
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": elapsed_ms,
            },
            separators=(",", ":"),
        )
    )
    return response


@app.get("/", tags=["Health"])
def read_root():
    return {"status": "ok", "service": "GFI Dental OS API"}


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok", "service": "GFI Dental OS API"}


@app.get("/api/health", tags=["Health"])
def api_health():
    return {
        "status": "ok",
        "service": "GFI Dental OS API",
        "uptime_seconds": round(time.monotonic() - APPLICATION_STARTED_AT, 2),
        "environment": get_app_environment(),
        "demo_mode": demo_mode_enabled(),
    }


@app.get("/ready", tags=["Health"])
def readiness(request: Request):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ready", "database": "reachable"}
    except Exception as exc:
        request_id = getattr(request.state, "request_id", "unavailable")
        logger.error(
            "Database readiness check failed request_id=%s exception_type=%s frames=%s",
            request_id,
            type(exc).__name__,
            _safe_exception_frames(exc),
        )
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unreachable",
                "request_id": request_id,
            },
        )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unavailable")
    logger.error(
        "Unhandled application exception request_id=%s method=%s exception_type=%s frames=%s",
        request_id,
        request.method,
        type(exc).__name__,
        _safe_exception_frames(exc),
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "Internal server error",
                "request_id": request_id,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    fields = [
        {
            "location": list(error.get("loc", ())),
            "message": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "fields": fields,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )
