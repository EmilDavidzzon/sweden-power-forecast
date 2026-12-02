"""Point-in-time features: one row per (zone, target day, canonical hour).

Hard rule 2 lives here. Every input record carries ``available_at_utc``; the
builder only selects records available at the issue time, and then asserts
``available_at_utc <= issue_time_utc`` on every record it actually used, raising
``LeakageError`` otherwise. Live forecasts and the backtest use the same code.

The table holds everything the statistical models need:

- calendar flags for the target day T;
- own-zone prices: the same canonical hour on T-1, T-2, T-7 and all 24 hours of
  T-1, T-2, T-3, T-7 (for LEAR), daily statistics of T-1 and T-7, and the daily
  mean of every zone on T-1;
- weather for the target hour: population-weighted temperature and wind index
  of the zone, its clipped cube, solar radiation in SE3 and SE4 and neighbour
  wind (Hamburg, Esbjerg), plus the zone's daily means for T;
- the truth ``y`` (hourly price) when it is known, with its availability time.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, locations, zones
from spf.data import calendar
from spf.data.processed import (
    WEATHER_FORECAST_API,
    WEATHER_PREVIOUS_DAY2,
    WEATHER_SINGLE_RUN,
    processed_dir,
)

NOMINAL_ISSUE_TIME_UTC = time(8, 0)  # issue time of backtest and training rows (SPEC.md 12)
LAG_DAYS = (1, 2, 3, 7)
WIND_CLIP_MS = 25.0
HOURS = range(timeutil.CANONICAL_HOURS)
WEATHER_VARIABLES = ("temperature_2m", "wind_speed_100m", "shortwave_radiation")


class LeakageError(AssertionError):
    """An input was used that only became public after the issue time."""


def nominal_issue_time(target_day: date) -> datetime:
    """08:00 UTC on the day before delivery: the issue time used for history rows."""
    return datetime.combine(target_day - timedelta(days=1), NOMINAL_ISSUE_TIME_UTC, UTC)


def assert_available(available_at: Iterable, issue_time: datetime, what: str) -> None:
    """Raise ``LeakageError`` if any record became public after ``issue_time``."""
    times = pd.to_datetime(pd.Series(list(available_at), dtype="object"), utc=True)
    late = times > pd.Timestamp(issue_time)
    if late.any():
        raise LeakageError(
            f"{what}: {int(late.sum())} record(s) became public after the issue time "
            f"{issue_time:%Y-%m-%d %H:%M} UTC (latest {times[late].max():%Y-%m-%d %H:%M} UTC)"
        )


# --- Prices -----------------------------------------------------------------


def daily_prices(hourly: pd.DataFrame) -> pd.DataFrame:
    """One row per (zone, delivery day) with 24 canonical-hour prices.

    ``p0..p23`` are the lag values (the missing 02:00 of a 23-hour day is filled
    with the mean of 01:00 and 03:00). ``y0..y23`` are the truth for scoring and
    training, where that filled hour is NaN. Incomplete days are left out.
    """
    rows = []
    for (zone, day), group in hourly.groupby(["zone", "delivery_day"], sort=True):
        values = group.sort_values("hour_start_utc")["eur_mwh"].tolist()
        if len(values) != timeutil.hours_in_day(day):
            continue
        lag = timeutil.to_canonical(day, values)
        truth = list(lag)
        if len(values) == 23:
            truth[timeutil.DST_HOUR] = math.nan
        row = {"zone": zone, "delivery_day": day}
        row["available_at_utc"] = group["available_at_utc"].iloc[0]
        row |= {f"p{h}": lag[h] for h in HOURS} | {f"y{h}": truth[h] for h in HOURS}
        rows.append(row)
    return pd.DataFrame(rows).set_index(["zone", "delivery_day"]).sort_index()


# --- Weather ----------------------------------------------------------------


@dataclass(frozen=True)
class WeatherChoice:
    """The weather forecast used for one target day."""

    source: str
    run_init_utc: datetime | None
    rows: pd.DataFrame  # location_id, valid_time_utc, variables, available_at_utc


class WeatherIndex:
    """Weather rows grouped by the local target day of their valid time."""

    def __init__(self, weather: pd.DataFrame) -> None:
        if weather.empty:
            self._by_day: dict[date, pd.DataFrame] = {}
            return
        local_day = weather["valid_time_utc"].dt.tz_convert(timeutil.MARKET_TZ).dt.date
        self._by_day = {day: rows for day, rows in weather.groupby(local_day)}

    def choose(self, target_day: date, issue_time: datetime) -> WeatherChoice | None:
        """The newest complete forecast for the target day that was public at issue time.

        Order: newest ECMWF single run, then Previous Runs (_previous_day2), then
        the live Forecast API. ``None`` if nothing complete was available.
        """
        rows = self._by_day.get(target_day)
        if rows is None:
            return None
        rows = rows[rows["available_at_utc"] <= pd.Timestamp(issue_time)]
        needed = timeutil.hours_in_day(target_day) * len(locations())

        def complete(candidate: pd.DataFrame) -> bool:
            candidate = candidate.drop_duplicates(["location_id", "valid_time_utc"])
            return (
                len(candidate) == needed and candidate[list(WEATHER_VARIABLES)].notna().all().all()
            )

        singles = rows[rows["source"] == WEATHER_SINGLE_RUN]
        for run in sorted(singles["run_init_utc"].unique(), reverse=True):
            candidate = singles[singles["run_init_utc"] == run]
            if complete(candidate):
                return WeatherChoice(
                    WEATHER_SINGLE_RUN, pd.Timestamp(run).to_pydatetime(), candidate
                )
        previous = rows[rows["source"] == WEATHER_PREVIOUS_DAY2]
        previous = previous.drop_duplicates(["location_id", "valid_time_utc"], keep="last")
        if complete(previous):
            return WeatherChoice(WEATHER_PREVIOUS_DAY2, None, previous)
        latest = rows[rows["source"] == WEATHER_FORECAST_API]
        for fetched in sorted(latest["available_at_utc"].unique(), reverse=True):
            candidate = latest[latest["available_at_utc"] == fetched]
            if complete(candidate):
                return WeatherChoice(WEATHER_FORECAST_API, None, candidate)
        return None


def _weights(zone: str, role: str) -> dict[str, float]:
    """Site weights for a zone: population for load sites, equal weights otherwise."""
    sites = [loc for loc in locations() if loc.area == zone and role in loc.roles]
    if role == "load":
        total = sum(loc.population or 0 for loc in sites)
        return {loc.id: (loc.population or 0) / total for loc in sites}
    return {loc.id: 1 / len(sites) for loc in sites}


def weather_features(rows: pd.DataFrame) -> pd.DataFrame:
    """Hourly weather features (index: hour start in UTC), one column per zone feature."""
    wide = rows.pivot_table(
        index="valid_time_utc", columns="location_id", values=list(WEATHER_VARIABLES)
    )
    out = pd.DataFrame(index=wide.index)

    def weighted(variable: str, weights: dict[str, float]) -> pd.Series:
        return sum(wide[variable][site] * weight for site, weight in weights.items())

    for zone in zones():
        out[f"temp_{zone}"] = weighted("temperature_2m", _weights(zone, "load"))
        out[f"wind_{zone}"] = weighted("wind_speed_100m", _weights(zone, "wind"))
        out[f"wind3_{zone}"] = out[f"wind_{zone}"].clip(upper=WIND_CLIP_MS) ** 3
    for zone in ("SE3", "SE4"):  # SE3 has no solar sites: use its load sites
        sites = _weights(zone, "solar") or _weights(zone, "load")
        out[f"solar_{zone}"] = weighted("shortwave_radiation", sites)
    out["wind_hamburg"] = wide["wind_speed_100m"]["hamburg"]
    out["wind_esbjerg"] = wide["wind_speed_100m"]["esbjerg"]
    return out


# --- Feature rows -----------------------------------------------------------


def _calendar(day: date) -> dict[str, float]:
    doy = day.timetuple().tm_yday
    return {
        "weekday": day.weekday(),
        "month": day.month,
        "doy_sin": math.sin(2 * math.pi * doy / 365.25),
        "doy_cos": math.cos(2 * math.pi * doy / 365.25),
        "is_holiday": float(calendar.is_holiday(day)),
        "is_bridge_day": float(calendar.is_bridge_day(day)),
        "is_day_before_holiday": float(calendar.is_day_before_holiday(day)),
    }


def _price_day(
    prices: pd.DataFrame, zone: str, day: date, issue_time: datetime
) -> pd.Series | None:
    """A zone-day of canonical prices if it exists and was public at issue time."""
    try:
        row = prices.loc[(zone, day)]
    except KeyError:
        return None
    if row["available_at_utc"] > pd.Timestamp(issue_time):
        return None
    return row


def _truth_day(prices: pd.DataFrame, zone: str, day: date) -> pd.Series | None:
    """The target day's prices: a label, never a feature (filtered in ``training_rows``)."""
    try:
        return prices.loc[(zone, day)]
    except KeyError:
        return None


def build_rows(
    target_day: date,
    issue_time: datetime,
    prices: pd.DataFrame,
    weather: WeatherIndex,
    weather_lag_days: int = 0,
) -> pd.DataFrame:
    """Feature rows for the four zones x 24 canonical hours of one target day.

    ``weather_lag_days`` is for the backtest's shift test only: the weather is
    the newest forecast that was public that many days before the issue time.
    """
    if timeutil.local_date(issue_time) >= target_day:
        raise ValueError(f"issue time {issue_time} is not before target day {target_day}")
    used_available_at = []

    lags: dict[tuple[str, int], pd.Series | None] = {}
    for zone in zones():
        for k in LAG_DAYS:
            row = _price_day(prices, zone, target_day - timedelta(days=k), issue_time)
            lags[(zone, k)] = row
            if row is not None:
                used_available_at.append(row["available_at_utc"])

    choice = weather.choose(target_day, issue_time - timedelta(days=weather_lag_days))
    if choice is not None:
        assert_available(choice.rows["available_at_utc"], issue_time, f"weather for {target_day}")
        hourly_weather = weather_features(choice.rows)
        hours = [pd.Timestamp(h.start_utc) for h in timeutil.delivery_hours(target_day)]
        canonical_weather = {
            column: timeutil.to_canonical(target_day, hourly_weather.loc[hours, column].tolist())
            for column in hourly_weather.columns
        }
    else:
        canonical_weather = {}
    assert_available(used_available_at, issue_time, f"prices for {target_day}")

    def lag_values(zone: str, k: int) -> list[float]:
        row = lags[(zone, k)]
        return [row[f"p{h}"] for h in HOURS] if row is not None else [np.nan] * 24

    def no_weather() -> list[float]:
        return [np.nan] * timeutil.CANONICAL_HOURS

    common: dict[str, object] = {
        "target_day": target_day,
        "issue_time_utc": pd.Timestamp(issue_time),
        "weather_source": choice.source if choice else "missing",
        "weather_run_init_utc": pd.Timestamp(choice.run_init_utc)
        if choice and choice.run_init_utc
        else pd.NaT,
        **_calendar(target_day),
        **{f"mean_d1_{zone}": float(np.mean(lag_values(zone, 1))) for zone in zones()},
    }
    shared = {
        name: canonical_weather.get(name, no_weather())
        for name in ("solar_SE3", "solar_SE4", "wind_hamburg", "wind_esbjerg")
    }

    rows = []
    for zone in zones():
        lag_by_day = {k: lag_values(zone, k) for k in LAG_DAYS}
        lag_columns = {f"p{k}_h{i}": lag_by_day[k][i] for k in LAG_DAYS for i in HOURS}
        daily_stats = {}
        for k in (1, 7):
            values = lag_by_day[k]
            daily_stats |= {
                f"d{k}_mean": float(np.mean(values)),
                f"d{k}_min": float(np.min(values)),
                f"d{k}_max": float(np.max(values)),
                f"d{k}_std": float(np.std(values)),
            }
        own = {
            name: canonical_weather.get(f"{name}_{zone}", no_weather())
            for name in ("temp", "wind", "wind3")
        }
        truth = _truth_day(prices, zone, target_day)
        for h in HOURS:
            row = {"zone": zone, "canonical_hour": h, **common, **lag_columns, **daily_stats}
            row |= {f"price_d{k}": lag_by_day[k][h] for k in (1, 2, 7)}
            row |= {name: values[h] for name, values in own.items()}
            row |= {name: values[h] for name, values in shared.items()}
            row["temp_daily_mean"] = float(np.mean(own["temp"]))
            row["wind_daily_mean"] = float(np.mean(own["wind"]))
            row["y"] = truth[f"y{h}"] if truth is not None else np.nan
            row["y_available_at_utc"] = truth["available_at_utc"] if truth is not None else pd.NaT
            rows.append(row)
    return pd.DataFrame(rows)


def build_table(
    start: date,
    end: date,
    prices: pd.DataFrame,
    weather: WeatherIndex,
    issue_time_for: Callable[[date], datetime] = nominal_issue_time,
    weather_lag_days: int = 0,
) -> pd.DataFrame:
    """Feature rows for every target day from ``start`` to ``end`` (history rows)."""
    frames = []
    for ordinal in range(start.toordinal(), end.toordinal() + 1):
        day = date.fromordinal(ordinal)
        frames.append(build_rows(day, issue_time_for(day), prices, weather, weather_lag_days))
    return pd.concat(frames, ignore_index=True)


def load_inputs(root: Path = REPO_ROOT) -> tuple[pd.DataFrame, WeatherIndex]:
    """Daily canonical prices and the weather index, from ``data/processed/``."""
    out = processed_dir(root)
    hourly = pd.read_parquet(out / "prices_hourly.parquet")
    hourly["delivery_day"] = pd.to_datetime(hourly["delivery_day"]).dt.date
    weather = pd.read_parquet(out / "weather.parquet")
    return daily_prices(hourly), WeatherIndex(weather)


def training_rows(table: pd.DataFrame, issue_time: datetime) -> pd.DataFrame:
    """History rows whose truth was public at ``issue_time`` (and whose features were too)."""
    known = table[table["y_available_at_utc"] <= pd.Timestamp(issue_time)]
    known = known[known["y"].notna()]
    assert_available(known["issue_time_utc"], issue_time, "training features")
    assert_available(known["y_available_at_utc"], issue_time, "training targets")
    return known
