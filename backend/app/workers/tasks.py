"""Background jobs: emails, virus scans, SLA reminders and digests.

Production runs these with ARQ against Redis. In development and tests,
``dispatch_task`` falls back to running the job inline.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Request, RequestDocument
from app.services import notifications, storage
from app.services.audit import audit
from app.services.notifications import dispatch_email_for_notification

logger = logging.getLogger(__name__)


async def send_notification_email_task(ctx: dict[str, Any] | None, notification_id: int) -> None:
    """ARQ task: email a stored notification."""
    dispatch_email_for_notification(notification_id)


def send_notification_email_inline(notification_id: int) -> None:
    """Synchronous variant used by the inline fallback."""
    dispatch_email_for_notification(notification_id)


async def scan_document_task(ctx: dict[str, Any] | None, document_id: int) -> str:
    """ARQ task: scan an uploaded document and delete it when infected."""
    return scan_document_inline(document_id)


def scan_document_inline(document_id: int) -> str:
    """Synchronous virus scan used by the inline fallback and tests."""
    with SessionLocal() as db:
        doc = db.get(RequestDocument, document_id)
        if doc is None:
            return "missing"
        req = db.get(Request, doc.request_id)
        try:
            data = storage.storage.read(doc.storage_key)
        except Exception:
            doc.scan_status = "error"
            db.commit()
            return "error"
        result = storage.scan_bytes(data)
        doc.scan_status = result
        if result == "infected":
            storage.storage.delete(doc.storage_key)
            if req is not None:
                notifications.create_notification(
                    db,
                    user_id=req.citizen_id,
                    request_id=req.id,
                    message_en=f"An uploaded file for request {req.tracking_code} failed the virus scan and was deleted. Please upload a clean file.",
                    message_ne=f"अनुरोध {req.tracking_code} मा अपलोड गरिएको एउटा फाइल भाइरस जाँचमा असफल भयो र हटाइयो। कृपया सफा फाइल अपलोड गर्नुहोस्।",
                )
                audit(db, "document.infected_deleted", "request_document", doc.id, municipality_id=req.municipality_id, details={"request_id": req.id, "result": result})
        db.commit()
        return result


async def sla_reminders_task(ctx: dict[str, Any] | None = None) -> int:
    """ARQ task: create SLA reminders, correction reminders and overdue digests."""
    with SessionLocal() as db:
        created = notifications.sla_reminders(db)
        created += notifications.needs_correction_reminders(db)
        created += notifications.overdue_digest(db)
        ids = [n.id for n in created]
        db.commit()
    for notification_id in ids:
        send_notification_email_inline(notification_id)
    return len(ids)


def run_sla_reminders() -> int:
    """Synchronous wrapper around the reminder job."""
    with SessionLocal() as db:
        created = notifications.sla_reminders(db)
        created += notifications.needs_correction_reminders(db)
        created += notifications.overdue_digest(db)
        ids = [n.id for n in created]
        db.commit()
    for notification_id in ids:
        send_notification_email_inline(notification_id)
    return len(ids)


async def daily_backup_marker_task(ctx: dict[str, Any] | None = None) -> str:
    """ARQ task placeholder for schedulers that expect a nightly job.

    Real backups are performed by ``scripts/backup.sh`` from cron/systemd in
    production so that pg_dump and encryption keys stay outside the app image.
    """
    logger.info("daily_backup_reminder", extra={"extra_data": {"at": datetime.now(timezone.utc).isoformat()}})
    return "ok"


def redis_settings() -> RedisSettings:
    """Build ARQ Redis settings from ``REDIS_URL``."""
    return RedisSettings.from_dsn(settings.redis_url or "redis://localhost:6379/0")


class WorkerSettings:
    """ARQ worker entry point: ``arq app.workers.tasks.WorkerSettings``."""

    functions = [send_notification_email_task, scan_document_task, sla_reminders_task, daily_backup_marker_task]
    cron_jobs = [
        cron(sla_reminders_task, hour=None, minute={0, 30}, run_at_startup=False),
        cron(daily_backup_marker_task, hour={20}, minute={0}, run_at_startup=False),
    ]
    redis_settings = redis_settings()
    max_jobs = 20
    job_timeout = 120
    keep_result = 3600
