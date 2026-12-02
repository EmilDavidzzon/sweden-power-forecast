"""Swedish calendar flags (SPEC.md Section 5.4).

Public holidays come from the ``holidays`` package (Sweden, without Sundays).
Midsummer Eve and Christmas Eve are not official public holidays, but most
workplaces close, so they are treated as holiday-like. New Year's Eve is not
(SPEC.md names only these two eves).
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import cache

import holidays

MIDSUMMER_DAY = "Midsommardagen"


@cache
def _holiday_like(year: int) -> frozenset[date]:
    public = holidays.Sweden(years=year)
    days = set(public)
    days |= {day - timedelta(days=1) for day, name in public.items() if name == MIDSUMMER_DAY}
    days.add(date(year, 12, 24))  # Christmas Eve
    return frozenset(days)


def is_holiday(day: date) -> bool:
    """Public holiday, Midsummer Eve or Christmas Eve."""
    return day in _holiday_like(day.year)


def _is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def is_bridge_day(day: date) -> bool:
    """A working weekday squeezed between a holiday and a weekend ("klämdag")."""
    if _is_weekend(day) or is_holiday(day):
        return False
    before, after = day - timedelta(days=1), day + timedelta(days=1)
    return (is_holiday(before) and _is_weekend(after)) or (
        _is_weekend(before) and is_holiday(after)
    )


def is_day_before_holiday(day: date) -> bool:
    """The day after this one is holiday-like."""
    return is_holiday(day + timedelta(days=1))
