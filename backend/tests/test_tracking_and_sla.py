"""Tracking codes, concurrency and SLA calculation tests."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Request, TrackingCounter, Ward
from app.services import sla, tracking


def test_tracking_code_format_and_checksum() -> None:
    """Codes follow W{ward}-{BS year}-{6 digits}-{2-char checksum}."""
    code = tracking.format_tracking_code(5, 2083, 123)
    assert code.startswith("W5-2083-000123-")
    assert tracking.TRACKING_RE.match(code)
    assert tracking.is_valid_tracking_format(code)
    parsed = tracking.parse_tracking_code(code)
    assert parsed is not None
    assert parsed["ward_number"] == 5 and parsed["bs_year"] == 2083 and parsed["sequence"] == 123
    # Changing any digit must break the checksum.
    tampered = code[:-2] + ("AA" if not code.endswith("AA") else "BB")
    assert not tracking.is_valid_tracking_format(tampered)
    assert tracking.parse_tracking_code(tampered) is None
    assert not tracking.is_valid_tracking_format("W1-2083-1-X")
    assert not tracking.is_valid_tracking_format("garbage")


def test_tracking_generation_is_unique_under_concurrency(seeded: dict) -> None:
    """Concurrent code generation for the same ward and year never collides."""
    ward_id = seeded["ward_ids"][0]
    with SessionLocal() as db:
        ward = db.get(Ward, ward_id)
        year = 2083

        def make(_: int) -> str:
            with SessionLocal() as thread_db:
                thread_ward = thread_db.get(Ward, ward.id)
                code = tracking.generate_tracking_code(thread_db, thread_ward, bs_year=year)
                thread_db.commit()
                return code

        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(make, range(40)))
    assert len(set(codes)) == 40
    sequences = sorted(int(c.split("-")[2]) for c in codes)
    assert sequences == list(range(1, 41))
    with SessionLocal() as db:
        counter = db.execute(select(TrackingCounter).where(TrackingCounter.ward_id == ward_id, TrackingCounter.bs_year == year)).scalar_one()
        assert counter.last_value == 40


def test_sla_skips_saturdays_and_holidays() -> None:
    """Three working days from Wednesday, with Friday a holiday, lands on Monday."""
    start = datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)  # Wednesday
    due = sla.compute_due_date(start, 3, holidays={date(2026, 12, 18)})
    # Thu 17 (1), Fri 18 holiday, Sat 19 skipped, Sun 20 (2), Mon 21 (3)
    assert due.date() == date(2026, 12, 21)
    assert due.hour == 11 and due.minute == 15  # 17:00 Nepal time
    due_without_holiday = sla.compute_due_date(start, 3, holidays=set())
    assert due_without_holiday.date() == date(2026, 12, 20)


def test_sla_one_day_starting_friday() -> None:
    """Starting on Friday skips Saturday and lands on Sunday."""
    start = date(2026, 12, 18)  # Friday
    due = sla.compute_due_date(start, 1, holidays=set())
    assert due.date() == date(2026, 12, 20)


def test_municipality_holidays_loaded(seeded: dict) -> None:
    """Seeded holidays are returned as AD dates."""
    with SessionLocal() as db:
        holidays = sla.municipality_holidays(db, seeded["municipality_id"])
    assert len(holidays) >= 5
    assert date(2026, 4, 14) in holidays  # 2083-01-01


def test_overdue_flags() -> None:
    """Overdue and remaining-time helpers use the request due date."""
    req = Request(
        id=1, municipality_id=1, tracking_code="W1-2083-000001-AA", citizen_id=1, service_id=1, service_version=1,
        ward_id=1, status="UNDER_REVIEW", form_data={}, due_date=datetime(2026, 12, 18, 11, 15, tzinfo=timezone.utc),
    )
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    assert sla.is_overdue(req, now) is True
    assert sla.remaining_seconds(req, now) == -2700
    req.status = "COMPLETED"
    assert sla.is_overdue(req, now) is False
    req2 = Request(
        id=2, municipality_id=1, tracking_code="W1-2083-000002-AA", citizen_id=1, service_id=1, service_version=1,
        ward_id=1, status="SUBMITTED", form_data={}, due_date=datetime(2026, 12, 18, 18, 0, tzinfo=timezone.utc),
    )
    assert sla.is_due_today(req2, now) is True
    assert sla.is_overdue(req2, now) is False
