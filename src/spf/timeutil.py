"""Market time rules: delivery days, gate closure, DST days and canonical hours.

Delivery days are local dates in Europe/Stockholm; stored timestamps are UTC.
UTC offsets are never hard-coded: every conversion goes through ``zoneinfo``.

Notation (SPEC.md Section 3): a forecast is issued on local day D for
delivery day T = D + 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("Europe/Stockholm")
GATE_CLOSURE_LOCAL = time(12, 0)
# Day-ahead results are normally public around 12:45-13:00 local time on the day
# before delivery. Point-in-time logic assumes 14:00: later is safer.
RESULTS_AVAILABLE_LOCAL = time(14, 0)
QUARTER_HOUR_START = date(2025, 10, 1)  # first delivery day with 15-minute prices
CANONICAL_HOURS = 24
DST_HOUR = 2  # the local hour that is missing (spring) or repeated (autumn)


@dataclass(frozen=True)
class DeliveryHour:
    """One local delivery hour of a delivery day."""

    start_utc: datetime
    hour_local: str  # "HH:MM"; "02:00" appears twice on a 25-hour day
    canonical_hour: int  # 0..23


def _require_aware(moment: datetime) -> None:
    if moment.tzinfo is None:
        raise ValueError(f"naive datetime not allowed: {moment!r}")


def local_midnight_utc(day: date) -> datetime:
    """Start of a local day (00:00 Europe/Stockholm) as a UTC datetime."""
    return datetime.combine(day, time(0), tzinfo=MARKET_TZ).astimezone(UTC)


def local_date(moment: datetime) -> date:
    """The Europe/Stockholm calendar date of an aware datetime."""
    _require_aware(moment)
    return moment.astimezone(MARKET_TZ).date()


def delivery_hours(day: date) -> list[DeliveryHour]:
    """All local delivery hours of a day: 23, 24 or 25 of them."""
    start = local_midnight_utc(day)
    end = local_midnight_utc(day + timedelta(days=1))
    hours = []
    moment = start
    while moment < end:
        local_hour = moment.astimezone(MARKET_TZ).hour
        hours.append(DeliveryHour(moment, f"{local_hour:02d}:00", local_hour))
        moment += timedelta(hours=1)
    return hours


def hours_in_day(day: date) -> int:
    """Number of local hours in a delivery day (23, 24 or 25)."""
    return len(delivery_hours(day))


def has_quarter_hours(day: date) -> bool:
    """True if the day-ahead auction for this delivery day used 15-minute periods."""
    return day >= QUARTER_HOUR_START


def periods_in_day(day: date) -> int:
    """Number of price periods the auction publishes for a delivery day."""
    return hours_in_day(day) * (4 if has_quarter_hours(day) else 1)


def gate_closure_utc(delivery_day: date) -> datetime:
    """Gate closure for a delivery day: 12:00 Europe/Stockholm on the day before."""
    local = datetime.combine(delivery_day - timedelta(days=1), GATE_CLOSURE_LOCAL, MARKET_TZ)
    return local.astimezone(UTC)


def results_available_utc(delivery_day: date) -> datetime:
    """When a delivery day's auction prices count as public (``available_at_utc``)."""
    local = datetime.combine(delivery_day - timedelta(days=1), RESULTS_AVAILABLE_LOCAL, MARKET_TZ)
    return local.astimezone(UTC)


def target_day(issue_time: datetime) -> date:
    """Delivery day T = D + 1 for a forecast issued at ``issue_time`` (on local day D)."""
    return local_date(issue_time) + timedelta(days=1)


def is_on_time(issued_at: datetime, delivery_day: date) -> bool:
    """True if a forecast was issued strictly before the delivery day's gate closure."""
    _require_aware(issued_at)
    return issued_at < gate_closure_utc(delivery_day)


def to_canonical(day: date, hourly: list[float]) -> list[float]:
    """Map a day's local-hour values onto 24 canonical hours.

    On a 25-hour day the two 02:00 values are averaged. On a 23-hour day the
    missing 02:00 is filled with the mean of 01:00 and 03:00; that filled value
    is for building lags only and must never be scored as truth.
    """
    n = hours_in_day(day)
    if len(hourly) != n:
        raise ValueError(f"{day} has {n} hours, got {len(hourly)} values")
    if n == 24:
        return list(hourly)
    if n == 25:
        repeated = (hourly[DST_HOUR] + hourly[DST_HOUR + 1]) / 2
        return [*hourly[:DST_HOUR], repeated, *hourly[DST_HOUR + 2 :]]
    filled = (hourly[DST_HOUR - 1] + hourly[DST_HOUR]) / 2
    return [*hourly[:DST_HOUR], filled, *hourly[DST_HOUR:]]


def from_canonical(day: date, canonical: list[float]) -> list[float]:
    """Map 24 canonical-hour values back onto a day's local hours.

    On a 23-hour day canonical hour 2 is dropped; on a 25-hour day it is used
    for both 02:00 hours.
    """
    if len(canonical) != CANONICAL_HOURS:
        raise ValueError(f"expected {CANONICAL_HOURS} canonical values, got {len(canonical)}")
    return [canonical[hour.canonical_hour] for hour in delivery_hours(day)]
