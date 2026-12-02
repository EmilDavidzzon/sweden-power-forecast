"""Checks on one zone's prices for one delivery day, before they are stored or scored."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from spf import timeutil
from spf.config import settings

CROSS_CHECK_TOLERANCE = 0.01  # EUR/MWh; both sources publish two decimals


class PriceLike(Protocol):
    start_utc: datetime
    end_utc: datetime
    eur_mwh: float


@dataclass(frozen=True)
class DayCheck:
    """The result of checking one zone-day from one source."""

    zone: str
    day: date
    source: str
    issues: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.issues


def check_day(periods: list[PriceLike], day: date, zone: str, source: str) -> DayCheck:
    """Check period count, coverage, contiguity, duplicates, finiteness and range.

    Values outside the sanity range are reported, never clipped.
    """
    issues: list[str] = []
    expected = timeutil.periods_in_day(day)
    if len(periods) != expected:
        issues.append(f"{len(periods)} periods, expected {expected}")
    if periods:
        start = timeutil.local_midnight_utc(day)
        end = timeutil.local_midnight_utc(day + timedelta(days=1))
        if periods[0].start_utc != start or periods[-1].end_utc != end:
            issues.append("does not cover the delivery day")
        step = timedelta(minutes=15 if timeutil.has_quarter_hours(day) else 60)
        if any(p.end_utc - p.start_utc != step for p in periods):
            issues.append(f"period length is not {step}")
        for previous, current in itertools.pairwise(periods):
            if current.start_utc == previous.start_utc:
                issues.append(f"duplicate period at {current.start_utc:%H:%M} UTC")
            elif current.start_utc != previous.end_utc:
                issues.append(f"gap or overlap at {current.start_utc:%H:%M} UTC")
    low, high = settings()["sanity_range_eur_mwh"]
    for p in periods:
        if not math.isfinite(p.eur_mwh):
            issues.append(f"non-finite price at {p.start_utc:%H:%M} UTC")
        elif not low <= p.eur_mwh <= high:
            issues.append(f"price {p.eur_mwh} outside [{low}, {high}] at {p.start_utc:%H:%M} UTC")
    return DayCheck(zone, day, source, tuple(issues))


def cross_check(primary: list[PriceLike], secondary: list[PriceLike]) -> float | None:
    """Largest absolute difference between two sources over shared periods.

    ``None`` if the two sources do not cover the same periods.
    """
    a = {p.start_utc: p.eur_mwh for p in primary}
    b = {p.start_utc: p.eur_mwh for p in secondary}
    if a.keys() != b.keys():
        return None
    return max((abs(a[k] - b[k]) for k in a), default=0.0)
