"""Weather forecasts from Open-Meteo (no key; data under CC BY 4.0).

Checked live on 2026-12-02:

- ``models=ecmwf_ifs`` is ECMWF IFS HRES at 9 km. The Single Runs API serves
  every run (00, 06, 12, 18 UTC) from the 2024-03-14 00 UTC run onwards; a run
  that is not available returns ``{"error": true, "reason": ...}``.
- The Previous Runs API (``<variable>_previous_dayN`` = the value forecast N x 24 h
  before the valid time) has ``ecmwf_ifs`` data only from about October 2025.
- Responses for several locations are a JSON list in request order.
- Times are requested in UTC (``timezone=GMT``) and wind in m/s.
- The first hour of a run is null for accumulated variables (radiation,
  precipitation); target-day hours are 22-46 h into the run, so this never
  affects features.
- Free tier: 10,000 calls/day and 5,000/hour; each location counts as one call
  (more for over 10 variables or over two weeks of data).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

import httpx
import pandas as pd

from spf.config import Location, settings
from spf.data.store import RawResponse
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

MODEL = "ecmwf_ifs"
VARIABLES = (
    "temperature_2m",
    "wind_speed_100m",
    "wind_speed_10m",
    "shortwave_radiation",
    "cloud_cover",
    "precipitation",
)
EXPECTED_UNITS = {
    "temperature_2m": "°C",
    "wind_speed_100m": "m/s",
    "wind_speed_10m": "m/s",
    "shortwave_radiation": "W/m²",
    "cloud_cover": "%",
    "precipitation": "mm",
}
SINGLE_RUNS_URL = "https://single-runs-api.open-meteo.com/v1/forecast"
PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

FIRST_SINGLE_RUN = datetime(2024, 3, 14, tzinfo=UTC)
RUN_AVAILABLE_AFTER = timedelta(hours=6)  # conservative availability of a run
PREVIOUS_DAY2_SUFFIX = "_previous_day2"
FIRST_PREVIOUS_RUNS_DAY = date(2025, 10, 15)  # first day seen with ecmwf_ifs data (live check)
# A _previous_day2 value is forecast 48 h before its valid time. Allow 3 h for
# rounding to the run that produced it and 6 h for that run to be published.
PREVIOUS_DAY2_AVAILABLE_BEFORE_VALID = timedelta(hours=48 - 3 - 6)

SOURCE_SINGLE_RUNS = "openmeteo_single_runs"
SOURCE_PREVIOUS_RUNS = "openmeteo_previous_runs"
SOURCE_FORECAST_API = "openmeteo_forecast_api"


def _location_params(locations: Sequence[Location]) -> dict[str, str]:
    return {
        "latitude": ",".join(f"{loc.lat:.2f}" for loc in locations),
        "longitude": ",".join(f"{loc.lon:.2f}" for loc in locations),
        "models": MODEL,
        "timezone": "GMT",
        "wind_speed_unit": "ms",
    }


class RateLimited(Exception):
    """Open-Meteo answered HTTP 429: stop and resume later instead of retrying."""


def _fetch(client: HttpGetter, source: str, url: str, params: dict[str, str]) -> RawResponse | None:
    response: httpx.Response = client.get(url, params=params)
    if response.status_code == 429:
        raise RateLimited(f"{source}: HTTP 429 (free-tier limit reached)")
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.status_code != 200 or not body or (isinstance(body, dict) and body.get("error")):
        reason = body.get("reason") if isinstance(body, dict) else response.text[:200]
        log.warning("%s unavailable (HTTP %s): %s", source, response.status_code, reason)
        return None
    return RawResponse(source, str(response.url), datetime.now(UTC), response.status_code, body)


def fetch_single_run(
    client: HttpGetter,
    run_init_utc: datetime,
    locations: Sequence[Location],
    forecast_days: int = 3,
) -> RawResponse | None:
    """One archived model run for all locations; ``None`` if the run is not available."""
    params = _location_params(locations) | {
        "hourly": ",".join(VARIABLES),
        "run": f"{run_init_utc.astimezone(UTC):%Y-%m-%dT%H:%M}",
        "forecast_days": str(forecast_days),
    }
    return _fetch(client, SOURCE_SINGLE_RUNS, SINGLE_RUNS_URL, params)


def fetch_previous_runs(
    client: HttpGetter, start: date, end: date, locations: Sequence[Location]
) -> RawResponse | None:
    """Values forecast 48 h before their valid time, for every hour from ``start`` to ``end``."""
    params = _location_params(locations) | {
        "hourly": ",".join(v + PREVIOUS_DAY2_SUFFIX for v in VARIABLES),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    return _fetch(client, SOURCE_PREVIOUS_RUNS, PREVIOUS_RUNS_URL, params)


def fetch_latest(
    client: HttpGetter, locations: Sequence[Location], forecast_days: int = 3
) -> RawResponse | None:
    """The live Forecast API (latest run); a fallback for live forecasts only."""
    params = _location_params(locations) | {
        "hourly": ",".join(VARIABLES),
        "forecast_days": str(forecast_days),
    }
    return _fetch(client, SOURCE_FORECAST_API, FORECAST_URL, params)


def never_fetched_runs() -> list[datetime]:
    """Runs that must stay missing (``weather_runs_never_fetched`` in settings.yaml)."""
    days = settings()["weather_runs_never_fetched"]
    return [datetime.combine(day, time(0), UTC) for day in days]


def single_run_key(run_init_utc: datetime) -> str:
    """Storage key under ``data/raw/openmeteo_single_runs/``."""
    run = run_init_utc.astimezone(UTC)
    return f"{run:%Y}/{run:%Y-%m-%dT%H}Z"


def parse_hourly(body: object, location_ids: Sequence[str], suffix: str = "") -> pd.DataFrame:
    """One row per (location, valid hour) with one float column per variable.

    ``suffix`` is ``"_previous_day2"`` for Previous Runs responses; the returned
    columns never carry it. Missing values (JSON null) become NaN.
    """
    items = body if isinstance(body, list) else [body]
    if len(items) != len(location_ids):
        raise ValueError(f"expected {len(location_ids)} locations, got {len(items)}")
    frames = []
    for location_id, item in zip(location_ids, items, strict=True):
        if item.get("utc_offset_seconds") != 0:
            raise ValueError("expected UTC timestamps (timezone=GMT)")
        units = item["hourly_units"]
        hourly = item["hourly"]
        frame = pd.DataFrame({"valid_time_utc": pd.to_datetime(hourly["time"]).tz_localize("UTC")})
        frame.insert(0, "location_id", location_id)
        for variable in VARIABLES:
            key = variable + suffix
            if units.get(key) != EXPECTED_UNITS[variable]:
                raise ValueError(
                    f"{key}: unit {units.get(key)!r}, expected {EXPECTED_UNITS[variable]!r}"
                )
            frame[variable] = pd.Series(hourly[key], dtype="float64")
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)
