"""Bikram Sambat (BS) <-> Gregorian (AD) date conversion for Nepal.

Lookup data covers BS 1975-2100 (the requirements need at least 2070-2095).
BS 1975-01-01 corresponds to AD 1918-04-13. The functions here are pure and
deterministic, so they can be used by tracking codes, SLA dates, certificates,
holiday handling and fiscal-year filters without a database.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.utils.bs_data import BS_MONTH_DAYS

NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))


def nepal_day_range(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Convert inclusive Nepal calendar dates to a half-open UTC datetime range.

    Timestamps are stored in UTC, so filtering by a user's Nepal date must shift
    the boundaries by UTC+05:45 instead of comparing UTC dates directly.
    """
    start = datetime.combine(date_from, time.min, tzinfo=NEPAL_TZ).astimezone(timezone.utc) if date_from else None
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=NEPAL_TZ).astimezone(timezone.utc) if date_to else None
    return start, end

BS_EPOCH_YEAR = 1975
BS_EPOCH_AD = date(1918, 4, 13)
BS_MIN_YEAR = min(BS_MONTH_DAYS)
BS_MAX_YEAR = max(BS_MONTH_DAYS)

BS_MONTHS_EN = (
    "", "Baishakh", "Jestha", "Asar", "Shrawan", "Bhadra", "Asoj",
    "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra",
)
BS_MONTHS_NE = (
    "", "वैशाख", "जेठ", "असार", "श्रावण", "भदौ", "असोज",
    "कार्तिक", "मंसिर", "पुष", "माघ", "फागुन", "चैत",
)
BS_WEEKDAYS_NE = ("सोमबार", "मंगलबार", "बुधबार", "बिहिबार", "शुक्रबार", "शनिबार", "आइतबार")
NEPALI_DIGITS = "०१२३४५६७८९"
BS_START_YEAR = 2070
BS_END_YEAR = 2095


def _cumulative_days(year: int) -> int:
    """Days from BS epoch to the start of ``year``."""
    total = 0
    for y in range(BS_EPOCH_YEAR, year):
        total += sum(BS_MONTH_DAYS[y])
    return total


def days_in_bs_month(year: int, month: int) -> int:
    """Return the number of days in a BS month."""
    if year not in BS_MONTH_DAYS:
        raise ValueError(f"BS year {year} is outside the supported range {BS_MIN_YEAR}-{BS_MAX_YEAR}")
    if not 1 <= month <= 12:
        raise ValueError("BS month must be between 1 and 12")
    return BS_MONTH_DAYS[year][month - 1]


def bs_to_ad(year: int, month: int, day: int) -> date:
    """Convert a BS date to an AD ``date``. Raises ValueError if invalid."""
    if year not in BS_MONTH_DAYS:
        raise ValueError(f"BS year {year} is outside the supported range {BS_MIN_YEAR}-{BS_MAX_YEAR}")
    if not 1 <= month <= 12:
        raise ValueError("BS month must be between 1 and 12")
    if not 1 <= day <= days_in_bs_month(year, month):
        raise ValueError(f"Invalid BS day {day} for {year}-{month:02d}")
    offset = _cumulative_days(year) + sum(BS_MONTH_DAYS[year][: month - 1]) + day - 1
    return BS_EPOCH_AD + timedelta(days=offset)


def ad_to_bs(value: date | datetime) -> tuple[int, int, int]:
    """Convert an AD date or datetime to a ``(year, month, day)`` BS tuple."""
    ad_date = value.date() if isinstance(value, datetime) else value
    total = (ad_date - BS_EPOCH_AD).days
    if total < 0:
        raise ValueError("Date is before the supported BS range")
    year = BS_EPOCH_YEAR
    while year <= BS_MAX_YEAR:
        year_days = sum(BS_MONTH_DAYS[year])
        if total < year_days:
            break
        total -= year_days
        year += 1
    if year > BS_MAX_YEAR:
        raise ValueError("Date is after the supported BS range")
    month = 1
    while month <= 12:
        month_days = BS_MONTH_DAYS[year][month - 1]
        if total < month_days:
            break
        total -= month_days
        month += 1
    return year, month, total + 1


def to_bs_str(value: date | datetime | None, nepali_digits: bool = False, short: bool = False) -> str:
    """Format an AD date as a BS string (``2083-09-03`` or ``2083/09/03``)."""
    if value is None:
        return ""
    y, m, d = ad_to_bs(value)
    sep = "/" if short else "-"
    text = f"{y:04d}{sep}{m:02d}{sep}{d:02d}"
    return to_nepali_digits(text) if nepali_digits else text


def to_bs_long(value: date | datetime | None, nepali: bool = False) -> str:
    """Format an AD date as a readable BS date, e.g. ``२०८३ पुष ३, २०८३``."""
    if value is None:
        return ""
    y, m, d = ad_to_bs(value)
    if nepali:
        return f"{to_nepali_digits(str(y))} {BS_MONTHS_NE[m]} {to_nepali_digits(str(d))} गते"
    return f"{d} {BS_MONTHS_EN[m]} {y} BS"


def to_nepali_digits(text: str) -> str:
    """Replace ASCII digits with Devanagari digits."""
    return "".join(NEPALI_DIGITS[int(c)] if "0" <= c <= "9" else c for c in str(text))


def from_nepali_digits(text: str) -> str:
    """Replace Devanagari digits with ASCII digits."""
    for index, digit in enumerate(NEPALI_DIGITS):
        text = text.replace(digit, str(index))
    return text


def parse_bs(value: str) -> tuple[int, int, int]:
    """Parse ``YYYY-MM-DD`` (ASCII or Devanagari digits) and validate it."""
    text = from_nepali_digits(str(value).strip()).replace("/", "-")
    parts = text.split("-")
    if len(parts) != 3:
        raise ValueError("BS date must be in YYYY-MM-DD format")
    try:
        year, month, day = (int(p) for p in parts)
    except ValueError as exc:
        raise ValueError("BS date must contain numbers") from exc
    bs_to_ad(year, month, day)
    return year, month, day


def bs_to_ad_from_str(value: str) -> date:
    """Parse a BS date string and return the AD date."""
    year, month, day = parse_bs(value)
    return bs_to_ad(year, month, day)


def today_bs(value: date | datetime | None = None) -> tuple[int, int, int]:
    """Return today's BS date (or the BS date of ``value``)."""
    return ad_to_bs(value or date.today())


def bs_year_start_ad(year: int) -> date:
    """Return the AD date of Baishakh 1 for a BS year."""
    return bs_to_ad(year, 1, 1)


def fiscal_year_for_bs(year: int, month: int) -> int:
    """Return the starting BS year of the fiscal year (Shrawan-Ashad)."""
    return year if month >= 4 else year - 1


def fiscal_year_for_date(value: date | datetime) -> int:
    """Return the BS fiscal-year start year for an AD date."""
    y, m, _ = ad_to_bs(value)
    return fiscal_year_for_bs(y, m)


def fiscal_year_label(start_year: int) -> str:
    """Return a fiscal year label such as ``2083/084``."""
    return f"{start_year}/{str(start_year + 1)[-3:]}"


def fiscal_year_bounds_ad(start_year: int) -> tuple[date, date]:
    """Return inclusive AD start and end dates for a BS fiscal year."""
    start = bs_to_ad(start_year, 4, 1)
    end = bs_to_ad(start_year + 1, 4, 1) - timedelta(days=1)
    return start, end


def bs_date_range_to_ad(start_bs: str | None, end_bs: str | None) -> tuple[date | None, date | None]:
    """Convert optional BS start/end date strings to AD dates."""
    start = bs_to_ad_from_str(start_bs) if start_bs else None
    end = bs_to_ad_from_str(end_bs) if end_bs else None
    return start, end


def is_saturday(value: date) -> bool:
    """Return True if the AD date is a Saturday (Nepal weekly holiday)."""
    return value.weekday() == 5
