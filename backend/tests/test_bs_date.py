"""BS date conversion, fiscal year and Nepali-digit tests."""
from datetime import date

import pytest

from app.utils.bs_date import (
    ad_to_bs,
    bs_to_ad,
    bs_to_ad_from_str,
    days_in_bs_month,
    fiscal_year_bounds_ad,
    fiscal_year_for_date,
    fiscal_year_label,
    from_nepali_digits,
    parse_bs,
    to_bs_str,
    to_nepali_digits,
)


@pytest.mark.parametrize(
    ("bs", "ad"),
    [
        ((2070, 1, 1), date(2013, 4, 14)),
        ((2075, 1, 1), date(2018, 4, 14)),
        ((2082, 1, 1), date(2025, 4, 14)),
        ((2083, 1, 1), date(2026, 4, 14)),
        ((2083, 9, 3), date(2026, 12, 18)),
        ((2095, 12, 30), date(2039, 4, 14)),
    ],
)
def test_known_bs_ad_pairs(bs: tuple[int, int, int], ad: date) -> None:
    """Known date pairs convert in both directions."""
    assert bs_to_ad(*bs) == ad
    assert ad_to_bs(ad) == bs
    assert to_bs_str(ad) == f"{bs[0]:04d}-{bs[1]:02d}-{bs[2]:02d}"


def test_round_trip_every_month_boundary() -> None:
    """The first and last day of every month from BS 2070 to 2095 round-trip."""
    for year in range(2070, 2096):
        for month in range(1, 13):
            days = days_in_bs_month(year, month)
            for day in (1, days):
                ad = bs_to_ad(year, month, day)
                assert ad_to_bs(ad) == (year, month, day)


def test_invalid_bs_dates_raise() -> None:
    """Invalid months and days are rejected."""
    with pytest.raises(ValueError):
        bs_to_ad(2083, 13, 1)
    with pytest.raises(ValueError):
        bs_to_ad(2083, 1, 32)
    with pytest.raises(ValueError):
        bs_to_ad(1974, 1, 1)
    with pytest.raises(ValueError):
        bs_to_ad_from_str("not-a-date")


def test_parse_bs_accepts_nepali_digits() -> None:
    """BS dates can be parsed from Devanagari digits and slashes."""
    assert parse_bs("२०८३/०९/०३") == (2083, 9, 3)
    assert bs_to_ad_from_str("२०८३-०९-०३") == date(2026, 12, 18)


def test_nepali_digits_round_trip() -> None:
    """ASCII and Devanagari digits convert both ways."""
    assert to_nepali_digits("2083-09-03") == "२०८३-०९-०३"
    assert from_nepali_digits("२०८३-०९-०३") == "2083-09-03"
    assert to_bs_str(date(2026, 12, 18), nepali_digits=True) == "२०८३-०९-०३"


def test_fiscal_year_is_shrawan_to_ashad() -> None:
    """Fiscal year changes at Shrawan 1 and ends at Ashad end."""
    assert fiscal_year_for_date(date(2026, 7, 16)) == 2082
    assert fiscal_year_for_date(date(2026, 7, 17)) == 2083
    assert fiscal_year_for_date(date(2027, 7, 16)) == 2083
    assert fiscal_year_bounds_ad(2083) == (date(2026, 7, 17), date(2027, 7, 16))
    assert fiscal_year_label(2083) == "2083/084"
