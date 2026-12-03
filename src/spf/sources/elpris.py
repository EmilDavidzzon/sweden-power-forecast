"""Day-ahead prices from elprisetjustnu.se: the primary price source (no key).

Checked live on 2026-12-02:

- One JSON list per delivery day and zone with ``SEK_per_kWh``, ``EUR_per_kWh``,
  ``EXR`` (SEK per EUR) and ``time_start``/``time_end`` (ISO 8601, local offset).
- 15-minute periods from 2025-10-01 and hourly periods before; DST days have
  92 or 100 periods. History starts on 2021-11-01 for all four zones.
- A day that is not published yet returns HTTP 404.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from spf.data.store import RawResponse
from spf.sources.http import HttpGetter

SOURCE = "elprisetjustnu"
URL = "https://www.elprisetjustnu.se/api/v1/prices/{day:%Y}/{day:%m-%d}_{zone}.json"
FIRST_DAY = date(2021, 11, 1)


@dataclass(frozen=True)
class PricePeriod:
    """One auction period (15 or 60 minutes) for one zone."""

    start_utc: datetime
    end_utc: datetime
    eur_mwh: float
    sek_kwh: float
    eur_sek: float  # exchange rate the source used, SEK per EUR


def url_for(day: date, zone: str) -> str:
    """API URL for one delivery day and zone."""
    return URL.format(day=day, zone=zone)


def raw_key(day: date, zone: str) -> str:
    """Storage key under ``data/raw/elprisetjustnu/``."""
    return f"{day:%Y}/{day.isoformat()}_{zone}"


def fetch_day(client: HttpGetter, day: date, zone: str) -> RawResponse | None:
    """Fetch one day's prices; ``None`` if the source does not have them (yet)."""
    url = url_for(day, zone)
    response = client.get(url)
    if response.status_code != 200:
        return None
    return RawResponse(SOURCE, url, datetime.now(UTC), response.status_code, response.json())


def parse_periods(body: list[dict[str, Any]]) -> list[PricePeriod]:
    """Turn the API's JSON list into price periods with UTC timestamps.

    Each period ends where the next one starts; only the last period's
    ``time_end`` is read. The source's ``time_end`` is wrong for the last
    period before the clocks go back on 2024-10-27 and 2025-10-26 (it says
    03:00+01:00 instead of 02:00+01:00, checked on 2026-12-03), while every
    ``time_start`` is right. Gaps and duplicate starts still show up in
    ``validate.check_day`` as periods of the wrong length.

    ``EUR_per_kWh`` is published with five decimals, i.e. 0.01 EUR/MWh.
    """
    starts = [datetime.fromisoformat(item["time_start"]).astimezone(UTC) for item in body]
    ends = starts[1:] + [
        datetime.fromisoformat(item["time_end"]).astimezone(UTC) for item in body[-1:]
    ]
    return [
        PricePeriod(
            start_utc=start,
            end_utc=end,
            eur_mwh=round(float(item["EUR_per_kWh"]) * 1000, 3),
            sek_kwh=float(item["SEK_per_kWh"]),
            eur_sek=float(item["EXR"]),
        )
        for item, start, end in zip(body, starts, ends, strict=True)
    ]
