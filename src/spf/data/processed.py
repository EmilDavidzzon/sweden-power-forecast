"""Rebuild the processed tables in ``data/processed/`` from the raw responses.

``data/processed/`` is not committed: it is always derived from ``data/raw/``.

- ``prices_periods.parquet``: one row per auction period (15 or 60 minutes)
  of every valid elprisetjustnu.se zone-day: the only source of truth and of
  model inputs. ENTSO-E's day-ahead prices are not on its list of data open
  for re-use, so they serve only as a cross-check and are never committed.
- ``prices_hourly.parquet``: the hourly target (mean of the periods in each
  local delivery hour) with ``available_at_utc``.
- ``price_checks.csv``: every zone-day per source, its issues, whether it was
  used and the largest difference between the two sources.
- ``weather.parquet``: one row per (source, run, location, valid hour) with
  ``available_at_utc``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, locations, settings
from spf.data.store import load_raw
from spf.data.validate import PriceLike, check_day, cross_check
from spf.sources import elpris, entsoe, openmeteo

PRICE_SOURCES = (elpris.SOURCE, entsoe.SOURCE)
TRUTH_SOURCE = elpris.SOURCE  # ENTSO-E: cross-check only (DATA_SOURCES.md)
PARSERS = {elpris.SOURCE: elpris.parse_periods, entsoe.SOURCE: entsoe.parse_day_ahead}

WEATHER_SINGLE_RUN = "single_run"
WEATHER_PREVIOUS_DAY2 = "previous_runs_day2"
WEATHER_FORECAST_API = "forecast_api"


@dataclass(frozen=True)
class PriceTables:
    periods: pd.DataFrame
    hourly: pd.DataFrame
    checks: pd.DataFrame


def processed_dir(root: Path = REPO_ROOT) -> Path:
    return root / settings()["paths"]["processed"]


def _raw_files(root: Path, source: str) -> list[Path]:
    return sorted((root / settings()["paths"]["raw"] / source).rglob("*.json.gz"))


# --- Prices -----------------------------------------------------------------


def _zone_from_path(path: Path) -> str:
    """Raw price files are named ``<date or month>_<zone>.json.gz``."""
    return path.name.removesuffix(".json.gz").rsplit("_", 1)[1]


def _load_price_periods(
    root: Path,
) -> tuple[dict[tuple[str, str, date], dict[datetime, PriceLike]], dict[tuple, list[str]]]:
    """All raw price periods grouped by (source, zone, local delivery day)."""
    grouped: dict[tuple[str, str, date], dict[datetime, PriceLike]] = defaultdict(dict)
    conflicts: dict[tuple, list[str]] = defaultdict(list)
    for source in PRICE_SOURCES:
        for path in _raw_files(root, source):
            zone = _zone_from_path(path)
            for period in PARSERS[source](load_raw(path).body):
                key = (source, zone, timeutil.local_date(period.start_utc))
                existing = grouped[key].get(period.start_utc)
                if existing is not None and existing.eur_mwh != period.eur_mwh:
                    conflicts[key].append(f"conflicting values at {period.start_utc:%H:%M} UTC")
                grouped[key][period.start_utc] = period
    return grouped, conflicts


HOURLY_COLUMNS = [
    "zone",
    "delivery_day",
    "hour_start_utc",
    "hour_local",
    "canonical_hour",
    "eur_mwh",
    "n_periods",
    "source",
    "available_at_utc",
]
PERIOD_COLUMNS = ["zone", "delivery_day", "start_utc", "end_utc", "eur_mwh", "source"]


def _hourly(periods: pd.DataFrame) -> pd.DataFrame:
    """Average the periods of each local delivery hour; attach labels and availability."""
    if periods.empty:  # no valid elprisetjustnu.se day at all
        return pd.DataFrame(columns=HOURLY_COLUMNS)
    frame = periods.assign(hour_start_utc=periods["start_utc"].dt.floor("h"))
    hourly = frame.groupby(
        ["zone", "delivery_day", "hour_start_utc", "source"], as_index=False, sort=True
    ).agg(eur_mwh=("eur_mwh", "mean"), n_periods=("eur_mwh", "size"))
    labels = {
        pd.Timestamp(hour.start_utc): hour
        for day in hourly["delivery_day"].unique()
        for hour in timeutil.delivery_hours(day)
    }
    hourly["hour_local"] = [labels[t].hour_local for t in hourly["hour_start_utc"]]
    hourly["canonical_hour"] = [labels[t].canonical_hour for t in hourly["hour_start_utc"]]
    available = {
        day: timeutil.results_available_utc(day) for day in hourly["delivery_day"].unique()
    }
    hourly["available_at_utc"] = pd.to_datetime(hourly["delivery_day"].map(available), utc=True)
    return hourly[HOURLY_COLUMNS]


def rebuild_prices(root: Path = REPO_ROOT) -> PriceTables:
    """Validate every zone-day, pick a source, and write the price tables."""
    grouped, conflicts = _load_price_periods(root)
    period_rows: list[dict] = []
    check_rows: list[dict] = []
    for zone, day in sorted({(zone, day) for _, zone, day in grouped}):
        candidates = {
            source: sorted(grouped[(source, zone, day)].values(), key=lambda p: p.start_utc)
            for source in PRICE_SOURCES
            if (source, zone, day) in grouped
        }
        checks = {
            source: check_day(periods, day, zone, source) for source, periods in candidates.items()
        }
        ok = {
            source
            for source, check in checks.items()
            if check.ok and not conflicts.get((source, zone, day))
        }
        chosen = TRUTH_SOURCE if TRUTH_SOURCE in ok else None
        difference = None
        if len(candidates) == 2:
            difference = cross_check(candidates[elpris.SOURCE], candidates[entsoe.SOURCE])
        for source, check in checks.items():
            issues = list(check.issues) + conflicts.get((source, zone, day), [])
            check_rows.append(
                {
                    "zone": zone,
                    "delivery_day": day,
                    "source": source,
                    "n_periods": len(candidates[source]),
                    "ok": source in ok,
                    "used": source == chosen,
                    "cross_check_max_abs_diff": difference,
                    "issues": "; ".join(issues),
                }
            )
        for period in candidates.get(chosen, []) if chosen else []:
            period_rows.append(
                {
                    "zone": zone,
                    "delivery_day": day,
                    "start_utc": period.start_utc,
                    "end_utc": period.end_utc,
                    "eur_mwh": period.eur_mwh,
                    "source": chosen,
                }
            )

    periods = pd.DataFrame(period_rows, columns=PERIOD_COLUMNS)
    tables = PriceTables(periods, _hourly(periods), pd.DataFrame(check_rows))
    out = processed_dir(root)
    out.mkdir(parents=True, exist_ok=True)
    tables.periods.to_parquet(out / "prices_periods.parquet", index=False)
    tables.hourly.to_parquet(out / "prices_hourly.parquet", index=False)
    tables.checks.to_csv(out / "price_checks.csv", index=False)
    return tables


# --- Weather ----------------------------------------------------------------


def _query(url: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def _location_ids(query: dict[str, str]) -> list[str]:
    """Map the coordinates a request used back to location ids."""
    by_coords = {f"{loc.lat:.2f},{loc.lon:.2f}": loc.id for loc in locations()}
    pairs = zip(query["latitude"].split(","), query["longitude"].split(","), strict=True)
    ids = []
    for lat, lon in pairs:
        coords = f"{float(lat):.2f},{float(lon):.2f}"
        ids.append(by_coords.get(coords, coords))
    return ids


def rebuild_weather(root: Path = REPO_ROOT) -> pd.DataFrame:
    """All stored weather forecasts with their source, run and availability time."""
    frames = []
    for path in _raw_files(root, openmeteo.SOURCE_SINGLE_RUNS):
        raw = load_raw(path)
        query = _query(raw.url)
        frame = openmeteo.parse_hourly(raw.body, _location_ids(query))
        run_init = datetime.strptime(query["run"], "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
        frame["source"] = WEATHER_SINGLE_RUN
        frame["run_init_utc"] = pd.Timestamp(run_init)
        frame["available_at_utc"] = pd.Timestamp(run_init + openmeteo.RUN_AVAILABLE_AFTER)
        frames.append(frame)
    for path in _raw_files(root, openmeteo.SOURCE_PREVIOUS_RUNS):
        raw = load_raw(path)
        suffix = openmeteo.PREVIOUS_DAY2_SUFFIX
        frame = openmeteo.parse_hourly(raw.body, _location_ids(_query(raw.url)), suffix=suffix)
        frame["source"] = WEATHER_PREVIOUS_DAY2
        frame["run_init_utc"] = pd.NaT
        lead = openmeteo.PREVIOUS_DAY2_AVAILABLE_BEFORE_VALID
        frame["available_at_utc"] = frame["valid_time_utc"] - lead
        frames.append(frame)
    for path in _raw_files(root, openmeteo.SOURCE_FORECAST_API):
        raw = load_raw(path)
        frame = openmeteo.parse_hourly(raw.body, _location_ids(_query(raw.url)))
        frame["source"] = WEATHER_FORECAST_API
        frame["run_init_utc"] = pd.NaT
        frame["available_at_utc"] = pd.Timestamp(raw.fetched_at_utc)
        frames.append(frame)

    if not frames:
        return pd.DataFrame()
    weather = pd.concat(frames, ignore_index=True)
    weather["run_init_utc"] = pd.to_datetime(weather["run_init_utc"], utc=True)
    weather["location_id"] = weather["location_id"].astype("category")
    weather["source"] = weather["source"].astype("category")
    out = processed_dir(root)
    out.mkdir(parents=True, exist_ok=True)
    weather.to_parquet(out / "weather.parquet", index=False)
    return weather
