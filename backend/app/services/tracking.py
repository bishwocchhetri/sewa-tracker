"""Tracking code generation and validation.

Format: ``W{ward}-{BS year}-{6-digit sequence}-{2-char checksum}``.
The checksum is an HMAC over the code prefix, so a casual guess of another
request's code fails before any database lookup.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import conflict
from app.models import TrackingCounter, Ward
from app.utils.bs_date import today_bs

CHECKSUM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TRACKING_RE = re.compile(r"^W(\d{1,3})-(\d{4})-(\d{6})-([A-Z0-9]{2})$")


def compute_checksum(prefix: str) -> str:
    """Return the two-character checksum for a tracking code prefix."""
    digest = hmac.new(settings.tracking_secret.encode("utf-8"), prefix.encode("utf-8"), hashlib.sha256).digest()
    first = digest[0] >> 3
    second = digest[1] >> 3
    return CHECKSUM_ALPHABET[first] + CHECKSUM_ALPHABET[second]


def format_tracking_code(ward_number: int, bs_year: int, sequence: int) -> str:
    """Build a tracking code from its parts."""
    if not 1 <= sequence <= 999999:
        raise conflict("Daily tracking sequence is exhausted for this ward.", "TRACKING_SEQUENCE_EXHAUSTED")
    prefix = f"W{int(ward_number)}-{int(bs_year)}-{int(sequence):06d}"
    return f"{prefix}-{compute_checksum(prefix)}"


def is_valid_tracking_format(code: str) -> bool:
    """Check the shape and checksum of a tracking code without a DB lookup."""
    if not isinstance(code, str):
        return False
    match = TRACKING_RE.match(code.strip().upper())
    if not match:
        return False
    prefix = f"W{int(match.group(1))}-{match.group(2)}-{match.group(3)}"
    return hmac.compare_digest(compute_checksum(prefix), match.group(4))


def _next_sequence(db: Session, ward_id: int, bs_year: int) -> int:
    """Atomically increment and return the per-ward, per-BS-year counter."""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
    stmt = (
        insert_fn(TrackingCounter)
        .values(ward_id=ward_id, bs_year=bs_year, last_value=1)
        .on_conflict_do_update(
            index_elements=[TrackingCounter.ward_id, TrackingCounter.bs_year],
            set_={"last_value": TrackingCounter.last_value + 1},
        )
        .returning(TrackingCounter.last_value)
    )
    value = db.execute(stmt).scalar_one()
    return int(value)


def generate_tracking_code(db: Session, ward: Ward, bs_year: int | None = None, on_date: date | None = None) -> str:
    """Generate a unique tracking code for a ward. Call inside the request transaction."""
    year = bs_year if bs_year is not None else today_bs(on_date)[0]
    sequence = _next_sequence(db, ward.id, year)
    return format_tracking_code(ward.ward_number, year, sequence)


def parse_tracking_code(code: str) -> dict[str, object] | None:
    """Return parsed parts when the code is valid, else None."""
    if not is_valid_tracking_format(code):
        return None
    match = TRACKING_RE.match(code.strip().upper())
    assert match is not None
    return {
        "ward_number": int(match.group(1)),
        "bs_year": int(match.group(2)),
        "sequence": int(match.group(3)),
        "checksum": match.group(4),
        "normalized": code.strip().upper(),
    }


def lookup_request_by_tracking(db: Session, code: str):  # type: ignore[no-untyped-def]
    """Find a request by tracking code after checksum verification."""
    from app.models import Request

    parsed = parse_tracking_code(code)
    if parsed is None:
        return None
    return db.execute(select(Request).where(Request.tracking_code == parsed["normalized"])).scalar_one_or_none()
