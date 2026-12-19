"""SLA due-date calculation that skips Saturdays and municipality holidays."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import as_utc
from app.models import Holiday, Request

ACTIVE_SLA_STATUSES = frozenset({"SUBMITTED", "UNDER_REVIEW", "NEEDS_CORRECTION", "PENDING_APPROVAL", "APPROVED"})
TERMINAL_STATUSES = frozenset({"COMPLETED", "REJECTED", "CANCELLED"})


def compute_due_date(start: datetime | date, sla_days: int, holidays: set[date] | None = None) -> datetime:
    """Compute a due datetime by adding ``sla_days`` working days.

    Saturdays and dates in ``holidays`` are skipped. The due time is 17:00
    Nepal time (UTC+05:45) expressed as a UTC-aware datetime. Days are counted
    from the day after the start date.
    """
    holiday_set = holidays or set()
    start_date = start.date() if isinstance(start, datetime) else start
    current = start_date
    remaining = max(1, int(sla_days))
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() == 5 or current in holiday_set:
            continue
        remaining -= 1
    # 17:00 Nepal time = 11:15 UTC.
    due_utc = datetime.combine(current, time(11, 15), tzinfo=timezone.utc)
    return due_utc


def municipality_holidays(db: Session, municipality_id: int) -> set[date]:
    """Load all holiday AD dates for a municipality."""
    rows = db.execute(select(Holiday.date_ad).where(Holiday.municipality_id == municipality_id)).scalars().all()
    result: set[date] = set()
    for value in rows:
        try:
            result.add(date.fromisoformat(value))
        except (TypeError, ValueError):
            continue
    return result


def is_overdue(request: Request, now: datetime | None = None) -> bool:
    """Return True when an active request is past its due date."""
    if request.status not in ACTIVE_SLA_STATUSES or request.due_date is None:
        return False
    moment = now or datetime.now(timezone.utc)
    due = as_utc(request.due_date)
    return due is not None and due < moment


def is_due_today(request: Request, now: datetime | None = None) -> bool:
    """Return True when an active request is due today and not yet overdue."""
    if request.status not in ACTIVE_SLA_STATUSES or request.due_date is None:
        return False
    moment = now or datetime.now(timezone.utc)
    due = as_utc(request.due_date)
    if due is None:
        return False
    return due.date() == moment.date() and due >= moment


def remaining_seconds(request: Request, now: datetime | None = None) -> int | None:
    """Return seconds until the due date (negative when overdue)."""
    if request.due_date is None:
        return None
    moment = now or datetime.now(timezone.utc)
    due = as_utc(request.due_date)
    if due is None:
        return None
    return int((due - moment).total_seconds())
