import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from fnmatch import fnmatchcase

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import inspect, text

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import configure_logging, org_id_var, request_id_var, user_id_var
from app.core.metrics import metrics_payload, record_request
from app.providers.base import ProviderError
from app.services.errors import AppError
from app.services.seed_service import seed_demo_user

logger = logging.getLogger("autojob.api")
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging("DEBUG" if settings.debug else "INFO")
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    seed_demo_user()
    logger.info("api.startup", extra={"event": "startup", "path": settings.environment})
    yield
    logger.info("api.shutdown", extra={"event": "shutdown"})


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Content-Disposition", "Retry-After"],
    max_age=600,
)
app.add_middleware(GZipMiddleware, minimum_size=1200)

OPS_PATHS = {"/health", "/ready", "/metrics"}


@app.middleware("http")
async def host_guard(request: Request, call_next):
    if request.url.path in OPS_PATHS:
        return await call_next(request)
    allowed = settings.allowed_hosts
    if allowed and allowed != ["*"]:
        hostname = request.headers.get("host", "").split(":")[0].strip().lower()
        if not hostname or not any(fnmatchcase(hostname, pattern.lower()) for pattern in allowed):
            return JSONResponse(status_code=400, content={"detail": "Invalid host header."})
    return await call_next(request)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if REQUEST_ID_PATTERN.match(incoming) else uuid.uuid4().hex
    token = request_id_var.set(request_id)
    user_id_var.set("-")
    org_id_var.set("-")
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration = time.perf_counter() - started
        path = _route_path(request)
        record_request(request.method, path, 500, duration)
        logger.exception(
            "http.request.failed",
            extra={"method": request.method, "path": request.url.path, "status": 500, "duration_ms": int(duration * 1000)},
        )
        raise
    duration = time.perf_counter() - started
    path = _route_path(request)
    record_request(request.method, path, response.status_code, duration)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Resource-Policy"] = "same-site"
    if settings.secure_cookie:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    logger.info(
        "http.request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": int(duration * 1000),
        },
    )
    request_id_var.reset(token)
    return response


def _route_path(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(ProviderError)
async def provider_error_handler(_request: Request, exc: ProviderError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    first = errors[0] if errors else {}
    location = ".".join(str(part) for part in first.get("loc", ()) if part not in {"body", "query", "path"})
    message = first.get("msg", "Invalid request.")
    detail = f"{location}: {message}" if location else message
    return JSONResponse(status_code=422, content={"detail": detail, "errors": errors})


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled.exception", extra={"event": "unhandled_exception"}, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "An unexpected error occurred. The request was logged."})


@app.get("/")
def root() -> dict:
    return {
        "name": settings.app_name,
        "version": "2.0.0",
        "environment": settings.environment,
        "docs": "/docs" if settings.docs_enabled else None,
    }


@app.get("/health")
def health() -> JSONResponse:
    database = "ok"
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        database = "unavailable"
    status = "ok" if database == "ok" else "degraded"
    return JSONResponse(
        status_code=200 if database == "ok" else 503,
        content={"status": status, "database": database, "version": "2.0.0"},
    )


@app.get("/ready")
def ready() -> JSONResponse:
    checks = {"database": False, "schema": False, "storage": False}
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            checks["schema"] = inspect(db.connection()).has_table("users")
        checks["database"] = True
    except Exception:
        checks["database"] = False
    checks["storage"] = settings.storage_path.is_dir()
    ok = all(checks.values())
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ready" if ok else "not_ready", "checks": checks})


@app.get("/metrics")
def metrics() -> Response:
    if not settings.metrics_enabled:
        return Response(status_code=404)
    payload, content_type = metrics_payload()
    return Response(content=payload, headers={"Content-Type": content_type})


app.include_router(api_router, prefix="/api/v1")
