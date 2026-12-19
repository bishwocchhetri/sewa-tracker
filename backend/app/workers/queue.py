"""Task dispatch: ARQ when Redis is available, inline fallback otherwise."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_TASKS: dict[str, Any] = {}


def _task_registry() -> dict[str, Any]:
    if not _TASKS:
        from app.workers import tasks

        _TASKS.update(
            {
                "send_notification_email_task": tasks.send_notification_email_inline,
                "scan_document_task": tasks.scan_document_inline,
                "sla_reminders_task": tasks.run_sla_reminders,
            }
        )
    return _TASKS


async def _enqueue_arq(name: str, kwargs: dict[str, Any]) -> bool:
    from arq import create_pool

    from app.workers.tasks import redis_settings

    pool = await create_pool(redis_settings())
    try:
        await pool.enqueue_job(name, **kwargs)
        return True
    finally:
        await pool.aclose()


def dispatch_task(name: str, **kwargs: Any) -> str:
    """Queue a background job, or run it inline when Redis is unavailable.

    Returns ``"queued"`` or ``"inline"``.
    """
    if settings.redis_url and not settings.is_test:
        try:
            asyncio.run(_enqueue_arq(name, kwargs))
            return "queued"
        except Exception as exc:
            logger.warning("task_queue_unavailable", extra={"extra_data": {"task": name, "error": str(exc)}})
    task = _task_registry()[name]
    try:
        task(**kwargs)
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("inline_task_failed", extra={"extra_data": {"task": name, "error": str(exc)}})
    return "inline"
