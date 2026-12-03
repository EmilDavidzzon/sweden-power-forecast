"""Walk-forward backtest (SPEC.md Section 12): a pre-launch sanity check, not a result.

For every target day T in the period the backtest replays the live recipe:
features from ``features.build_rows`` at the simulated issue time, 08:00 UTC
on the day before T, with the point-in-time assertions on; training rows from
``features.training_rows`` at that time; and every model through
``forecast.run_model``, rebuilt from its registry entry and refit daily, as
live. ``claude_v1`` is never backtested (hard rule 7) and the external feed
has no history.

The shift test repeats a short stretch with every weather input, training
rows included, taken from the newest forecast that was public one day before
the issue time (lead time about 24 hours longer). Accuracy should drop a
little; a large drop would mean the backtest leans on weather timing that live
runs might not get.

Days are independent, so ``workers > 1`` spreads them over processes; the
results are identical. Outputs live only in ``backtest/`` (hard rule 6), and
``spf.eval.backtest_report`` scores them.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, settings
from spf.data import features, processed
from spf.models import registry
from spf.models.base import ModelInput, ZoneForecast
from spf.models.lear import Lear, WindowFit
from spf.pipeline.forecast import FIRST_HISTORY_DAY, provenance, run_model

log = logging.getLogger(__name__)

START = date(2025, 7, 1)  # SPEC.md Section 12
SHIFT_DAYS = 91  # the shift test replays the last 13 weeks of the period
NOT_BACKTESTED = {"claude": "hard rule 7: Claude is live only", "external": "no history to replay"}
MAIN, SHIFT = "backtest", "shift_test"
FORECASTS_FILE = "forecasts.parquet"
LEAR_FILE = "lear_windows.parquet"
STATUS_FILE = "status.csv"
RUNS_FILE = "runs.json"


def backtest_dir(root: Path = REPO_ROOT) -> Path:
    return root / settings()["paths"]["backtest"]


def backtest_entries() -> list[registry.RegistryEntry]:
    """Active models that can be replayed, the ensemble after its members."""
    entries = [
        e
        for e in registry.load_registry()
        if e.status == "active" and e.config()["kind"] not in NOT_BACKTESTED
    ]
    return sorted(entries, key=lambda e: e.config()["kind"] == "ensemble")


@dataclass
class DayResult:
    """Everything the models produced for one target day."""

    target_day: date
    issue_time: datetime
    weather_source: str
    statuses: dict[str, str]
    errors: dict[str, str]
    forecasts: dict[str, dict[str, ZoneForecast]]  # models with status ok
    lear_windows: dict[str, list[WindowFit]] = field(default_factory=dict)  # per zone


def forecast_day(
    target: date,
    issue_time: datetime,
    entries: list[registry.RegistryEntry],
    prices: pd.DataFrame,
    weather: features.WeatherIndex,
    table: pd.DataFrame,
    root: Path = REPO_ROOT,
    weather_lag_days: int = 0,
) -> DayResult:
    """Run every model for one target day exactly as the morning job would."""
    target_rows = features.build_rows(target, issue_time, prices, weather, weather_lag_days)
    data = ModelInput(target, issue_time, target_rows, features.training_rows(table, issue_time))
    results: dict[str, dict[str, ZoneForecast] | None] = {}
    day = DayResult(target, issue_time, str(target_rows["weather_source"].iloc[0]), {}, {}, {})
    for entry in entries:
        outcome = run_model(entry, data, results, root)
        results[entry.model_id] = outcome.forecast
        day.statuses[entry.model_id] = outcome.status
        if outcome.forecast is not None:
            day.forecasts[entry.model_id] = outcome.forecast
        if outcome.error is not None:
            day.errors[entry.model_id] = outcome.error
        if isinstance(outcome.model, Lear) and outcome.status == "ok":
            day.lear_windows = outcome.model.last_fits
    return day


@dataclass
class BacktestRun:
    label: str  # MAIN or SHIFT
    start: date
    end: date
    weather_lag_days: int
    workers: int
    seconds: float
    days: list[DayResult]


# Worker processes load the inputs once and then forecast one day per task.
_WORKER: dict[str, Any] = {}


def _init_worker(root: Path, table_path: Path, weather_lag_days: int) -> None:
    prices, weather = features.load_inputs(root)
    _WORKER.update(
        root=root,
        prices=prices,
        weather=weather,
        table=pd.read_parquet(table_path),
        lag=weather_lag_days,
        entries=backtest_entries(),
    )


def _worker_day(target: date) -> DayResult:
    w = _WORKER
    return forecast_day(
        target,
        features.nominal_issue_time(target),
        w["entries"],
        w["prices"],
        w["weather"],
        w["table"],
        w["root"],
        w["lag"],
    )


def run(
    start: date,
    end: date,
    root: Path = REPO_ROOT,
    workers: int = 1,
    weather_lag_days: int = 0,
    history_start: date = FIRST_HISTORY_DAY,
) -> BacktestRun:
    """Forecast every target day from ``start`` to ``end`` (daily refit)."""
    started = time.perf_counter()
    prices, weather = features.load_inputs(root)
    table = features.build_table(
        history_start, end, prices, weather, weather_lag_days=weather_lag_days
    )
    targets = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    days = []
    if workers == 1:
        entries = backtest_entries()
        for target in targets:
            issue = features.nominal_issue_time(target)
            days.append(
                forecast_day(target, issue, entries, prices, weather, table, root, weather_lag_days)
            )
            log.info("backtest %s: %s", target, days[-1].statuses)
    else:
        with tempfile.TemporaryDirectory(prefix="spf-backtest-") as tmp:
            table_path = Path(tmp) / "table.parquet"
            table.to_parquet(table_path, index=False)
            initargs = (root, table_path, weather_lag_days)
            # spawn, never fork: a fork taken after LightGBM's OpenMP threads have
            # started can deadlock (Linux forks by default; macOS spawns)
            spawn = multiprocessing.get_context("spawn")
            with ProcessPoolExecutor(
                workers, mp_context=spawn, initializer=_init_worker, initargs=initargs
            ) as pool:
                for day in pool.map(_worker_day, targets):
                    days.append(day)
                    log.info("backtest %s: %s", day.target_day, day.statuses)
    label = SHIFT if weather_lag_days else MAIN
    return BacktestRun(
        label, start, end, weather_lag_days, workers, time.perf_counter() - started, days
    )


# --- Tables -------------------------------------------------------------------


def _local(day: date, values: tuple[float, ...] | Any | None) -> list[float | None]:
    if values is None:
        return [None] * timeutil.hours_in_day(day)
    return timeutil.from_canonical(day, list(values))


def forecast_rows(run: BacktestRun) -> pd.DataFrame:
    """One row per (model, zone, local hour), in local hours like the forecast files."""
    rows = []
    for day in run.days:
        hours = timeutil.delivery_hours(day.target_day)
        for model_id, forecast in day.forecasts.items():
            for zone, zone_forecast in forecast.items():
                local = {
                    name: _local(day.target_day, getattr(zone_forecast, name))
                    for name in ("p10", "p50", "p90")
                }
                for i, hour in enumerate(hours):
                    rows.append(
                        {
                            "run": run.label,
                            "model_id": model_id,
                            "zone": zone,
                            "target_day": day.target_day,
                            "hour": i,
                            "hour_start_utc": pd.Timestamp(hour.start_utc),
                            "issue_time_utc": pd.Timestamp(day.issue_time),
                            "weather_source": day.weather_source,
                            **{name: local[name][i] for name in local},
                        }
                    )
    return pd.DataFrame(rows)


def lear_window_rows(run: BacktestRun) -> pd.DataFrame:
    """Each LEAR calibration window's own forecast, with how many inputs the lasso kept."""
    rows = []
    for day in run.days:
        hours = timeutil.delivery_hours(day.target_day)
        for zone, fits in day.lear_windows.items():
            for fit in fits:
                p50 = _local(day.target_day, fit.p50)
                for i, hour in enumerate(hours):
                    rows.append(
                        {
                            "zone": zone,
                            "target_day": day.target_day,
                            "window_days": fit.window_days,
                            "training_days": fit.training_days,
                            "selected_inputs": float(fit.selected_inputs.mean()),
                            "hour": i,
                            "hour_start_utc": pd.Timestamp(hour.start_utc),
                            "p50": p50[i],
                        }
                    )
    return pd.DataFrame(rows)


def status_rows(run: BacktestRun) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "run": run.label,
                "target_day": day.target_day,
                "weather_source": day.weather_source,
                "model_id": model_id,
                "status": status,
                "error": day.errors.get(model_id),
            }
            for day in run.days
            for model_id, status in day.statuses.items()
        ]
    )


def with_truth(rows: pd.DataFrame, hourly: pd.DataFrame) -> pd.DataFrame:
    """Add the hourly truth ``y`` and its availability time (NaN where unknown)."""
    truth = hourly[["zone", "hour_start_utc", "eur_mwh", "available_at_utc"]].rename(
        columns={"eur_mwh": "y", "available_at_utc": "y_available_at_utc"}
    )
    return rows.merge(truth, on=["zone", "hour_start_utc"], how="left")


def load_hourly(root: Path = REPO_ROOT) -> pd.DataFrame:
    """The processed hourly prices: the same truth the live scoring uses."""
    hourly = pd.read_parquet(processed.processed_dir(root) / "prices_hourly.parquet")
    hourly["delivery_day"] = pd.to_datetime(hourly["delivery_day"]).dt.date
    return hourly


def write(runs: list[BacktestRun], root: Path = REPO_ROOT) -> dict[str, Path]:
    """Store forecasts, LEAR windows and statuses of the runs under ``backtest/``."""
    hourly = load_hourly(root)
    folder = backtest_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {
        "forecasts": folder / FORECASTS_FILE,
        "lear_windows": folder / LEAR_FILE,
        "status": folder / STATUS_FILE,
    }
    with_truth(pd.concat([forecast_rows(r) for r in runs], ignore_index=True), hourly).to_parquet(
        paths["forecasts"], index=False
    )
    frames = [lear_window_rows(r) for r in runs if r.label == MAIN]
    lear = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if lear.empty:
        paths.pop("lear_windows").unlink(missing_ok=True)
    else:
        with_truth(lear, hourly).to_parquet(paths["lear_windows"], index=False)
    pd.concat([status_rows(r) for r in runs], ignore_index=True).to_csv(
        paths["status"], index=False
    )
    paths["runs"] = folder / RUNS_FILE
    commit = provenance()["code_commit"]
    meta = [
        {
            "label": r.label,
            "start": r.start.isoformat(),
            "end": r.end.isoformat(),
            "days": len(r.days),
            "weather_lag_days": r.weather_lag_days,
            "workers": r.workers,
            "seconds": round(r.seconds, 1),
            "code_commit": commit,
        }
        for r in runs
    ]
    paths["runs"].write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return paths
