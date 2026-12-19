"""FastAPI application entry point for Sewa Tracker."""
from __future__ import annotations

import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import (
    client_ip_var,
    configure_logging,
    log_event,
    request_id_var,
    user_agent_var,
)
from app.core.metrics import inc_in_progress, observe_request
from app.routers import admin, auth, public, requests, staff, super_admin, system
from app.routers.system import health as health_handler
from app.routers.system import metrics as metrics_handler
from app.routers.system import ready as ready_handler

settings.validate_production()
configure_logging(settings.log_level)
logger = logging.getLogger("sewa.http")

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{8,64}$")
FRONTEND_DIR = settings.frontend_dir.resolve()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Log application start-up and shut-down."""
    logger.info("app_started", extra={"extra_data": {"env": settings.app_env, "version": "1.0.0"}})
    yield
    logger.info("app_stopped")


app = FastAPI(
    title="Sewa Tracker API",
    description="Local Government Service Tracker for Nepal — multi-municipality, bilingual, workflow-driven.",
    version="1.0.0",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/api/v1/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID", "X-Metrics-Token"],
    expose_headers=["X-Request-ID", "Retry-After", "Idempotent-Replayed"],
    max_age=600,
)


def _security_headers(path: str) -> dict[str, str]:
    """Return security headers; Swagger/ReDoc get a dev-only relaxed CSP."""
    if path.startswith(("/docs", "/redoc")):
        csp = (
            "default-src 'self' https://cdn.jsdelivr.net; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
            "font-src 'self' https://cdn.jsdelivr.net; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        )
    else:
        csp = (
            # style-src allows inline styles so the admin certificate template preview (sandboxed,
            # script-free iframe) can render author styles; scripts stay restricted to 'self'.
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
            "connect-src 'self'; frame-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
    headers = {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "geolocation=(), camera=(), microphone=(), payment=(), usb=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Request-ID": request_id_var.get(),
    }
    if settings.is_production:
        headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    return headers


@app.middleware("http")
async def request_context_middleware(request: Request, call_next: Any) -> Any:
    """Attach request IDs, enforce body limits, add security headers, log and meter."""
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
    request_id_var.set(request_id)
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "-")
    client_ip_var.set(ip)
    user_agent_var.set(request.headers.get("user-agent", "-")[:255])
    start = time.perf_counter()
    inc_in_progress(1)
    status_code = 500
    try:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit():
            limit = settings.max_upload_bytes + 1024 * 1024 if request.url.path.endswith("/documents") or request.url.path.endswith(("/logo", "/signature")) else 1024 * 1024
            if int(content_length) > limit:
                response = JSONResponse({"detail": "Request body is too large.", "code": "PAYLOAD_TOO_LARGE"}, status_code=413)
                for key, value in _security_headers(request.url.path).items():
                    response.headers[key] = value
                status_code = 413
                return response
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_exception", extra={"extra_data": {"path": request.url.path, "method": request.method}})
            response = JSONResponse({"detail": "Internal server error.", "code": "INTERNAL_ERROR"}, status_code=500)
        status_code = response.status_code
        for key, value in _security_headers(request.url.path).items():
            if key not in response.headers:
                response.headers[key] = value
        return response
    finally:
        inc_in_progress(-1)
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        path_label = getattr(route, "path", "unmatched") if route is not None else "unmatched"
        observe_request(request.method, str(path_label), status_code, duration)
        log_event(
            logger, logging.INFO, "http_request",
            method=request.method, path=request.url.path, status=status_code,
            duration_ms=round(duration * 1000, 2), request_id=request_id, ip=ip,
        )


# ------------------------------------------------------------------ exception handlers
@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    """Render AppError as the standard {"detail", "code"} payload."""
    return JSONResponse(content=exc.payload(), status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Render Pydantic errors in the standard error format."""
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", []) if part not in ("body", "query", "path")]
        key = ".".join(loc) or "request"
        errors[key] = str(err.get("msg", "Invalid value."))
    return JSONResponse(
        content={"detail": "Validation failed.", "code": "VALIDATION_ERROR", "errors": errors},
        status_code=422,
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Render framework HTTP errors in the standard error format."""
    code_map = {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE", 429: "RATE_LIMITED"}
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse(
        content={"detail": detail, "code": code_map.get(exc.status_code, "HTTP_ERROR")},
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Hide internal error details from clients and log the exception."""
    logger.exception("unhandled_exception", extra={"extra_data": {"error": str(exc)}})
    return JSONResponse(content={"detail": "Internal server error.", "code": "INTERNAL_ERROR"}, status_code=500)


# ------------------------------------------------------------------ API routes
API_PREFIX = "/api/v1"
app.include_router(system.router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(public.router, prefix=API_PREFIX)
app.include_router(requests.router, prefix=API_PREFIX)
app.include_router(requests.notifications_router, prefix=API_PREFIX)
app.include_router(requests.payments_router, prefix=API_PREFIX)
app.include_router(staff.router, prefix=API_PREFIX)
app.include_router(admin.router, prefix=API_PREFIX)
app.include_router(super_admin.router, prefix=API_PREFIX)

# Top-level aliases for load balancers and monitoring.
app.add_api_route("/health", health_handler, methods=["GET"], include_in_schema=False)
app.add_api_route("/ready", ready_handler, methods=["GET"], include_in_schema=False)
app.add_api_route("/metrics", metrics_handler, methods=["GET"], include_in_schema=False)


# ------------------------------------------------------------------ frontend (PWA) hosting
def _mount_if_exists(route: str, directory: Path) -> None:
    if directory.is_dir():
        app.mount(route, StaticFiles(directory=str(directory)), name=route.strip("/").replace("/", "-"))


_mount_if_exists("/assets", FRONTEND_DIR / "assets")
_mount_if_exists("/css", FRONTEND_DIR / "css")
_mount_if_exists("/js", FRONTEND_DIR / "js")
_mount_if_exists("/i18n", FRONTEND_DIR / "i18n")


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    """Serve the service worker from the root scope."""
    return FileResponse(FRONTEND_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/manifest.json", include_in_schema=False)
def manifest() -> FileResponse:
    """Serve the PWA manifest."""
    return FileResponse(FRONTEND_DIR / "manifest.json", media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """Serve the SVG favicon for browsers that still request /favicon.ico."""
    return FileResponse(FRONTEND_DIR / "assets" / "icons" / "favicon.svg", media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/offline.html", include_in_schema=False)
def offline_page() -> FileResponse:
    """Serve the offline fallback page."""
    return FileResponse(FRONTEND_DIR / "offline.html", media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str) -> FileResponse:
    """Serve static files and SPA routes; unknown API paths return JSON 404."""
    if full_path.startswith("api/") or full_path in ("api",):
        raise AppError(404, "Not found.", "NOT_FOUND")
    if full_path:
        candidate = (FRONTEND_DIR / full_path).resolve()
        if FRONTEND_DIR in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
    index = FRONTEND_DIR / "index.html"
    if not index.is_file():
        raise AppError(404, "Frontend is not built.", "FRONTEND_MISSING")
    return FileResponse(index, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})
