import logging
import os
import re
import time
import traceback
from uuid import uuid4
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import appointments, auth, patients, treatments
from app.api.v1 import ai_workflows, agent_swarm, claims_clearinghouse, ecah_engine, ecah, fleet_sync, license_reviews, telephony_mesh, agents, clinical, enterprise, audit_logs
from app.core.config import demo_mode_enabled, get_app_environment
from app.core.database import engine
from app.core.startup import initialize_database_for_startup
from app.models import models
from app.api.v1 import workforce as workforce_api
from app.workforce.database import initialize_workforce_schema
from app.workforce.worker import WorkforceWorker, workforce_worker_enabled

logger = logging.getLogger(__name__)
APPLICATION_STARTED_AT = time.monotonic()
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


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
    if enable_workforce_worker:
        await workforce_worker.start()
    try:
        yield
    finally:
        if enable_workforce_worker:
            await workforce_worker.stop()

app = FastAPI(
    title="GFI Dental OS API",
    version="1.0.0",
    description="Clinic-scoped dental practice operations and AI workflows.",
    lifespan=lifespan,
)

configured_origins = os.environ.get("CORS_ALLOWED_ORIGINS", "")
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in configured_origins.split(",")
    if origin.strip()
]
if os.environ.get("APP_ENV", "development").lower() not in {"production", "prod"}:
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


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = _request_id(request)
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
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