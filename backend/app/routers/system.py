"""System routes: liveness, readiness and protected Prometheus metrics."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.core.cache import _redis
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.metrics import render_prometheus
from app.core.security import utcnow

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict[str, object]:
    """Liveness probe: the process is up."""
    return {"status": "ok", "service": "sewa-tracker", "time": utcnow().isoformat()}


@router.get("/ready")
def ready() -> JSONResponse:
    """Readiness probe: database and Redis connectivity."""
    db_ok = False
    redis_state = "not_configured"
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False
    if settings.redis_url:
        try:
            client = _redis()
            if client is not None and client.ping():
                redis_state = "ok"
            else:
                redis_state = "unavailable"
        except Exception:
            redis_state = "unavailable"
    ok = db_ok and redis_state in ("ok", "not_configured")
    body = {"status": "ready" if ok else "not_ready", "database": "ok" if db_ok else "unavailable", "redis": redis_state}
    return JSONResponse(content=body, status_code=200 if ok else 503)


@router.get("/metrics")
def metrics(x_metrics_token: Annotated[str | None, Header()] = None) -> PlainTextResponse:
    """Prometheus metrics, protected by METRICS_TOKEN."""
    if not x_metrics_token or x_metrics_token != settings.metrics_token:
        raise AppError(403, "Metrics token is missing or invalid.", "FORBIDDEN")
    return PlainTextResponse(render_prometheus(), media_type="text/plain; version=0.0.4; charset=utf-8")
