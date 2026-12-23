"""Replay committed forecasts from the repository alone and compare them exactly.

For one delivery day, every deterministic model's committed forecast is made
again: features at the file's own ``issued_at_utc`` (so only what was public
then), a refit, the conformal calibration, and the same file builder. The hours
and the calibration block must then equal the committed file to the last digit.
Model outputs are stored with three decimals, so "exactly" means equal after
that rounding. ``claude_v1`` is never re-run: a call costs money, and its
answers are not deterministic.

Nothing under the repository is written except ``data/processed/``, which is
rebuilt from ``data/raw/``.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
import platform
import tempfile
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any

import pandas as pd

from spf.config import REPO_ROOT, settings
from spf.data import features, processed
from spf.models import registry
from spf.models.base import ModelInput, ZoneForecast
from spf.pipeline import calibration
from spf.pipeline.forecast import (
    FIRST_HISTORY_DAY,
    ForecastRun,
    forecast_document,
    read_forecast,
    run_model,
)

log = logging.getLogger(__name__)

NOT_REPLAYED = {"claude", "external"}  # paid and not deterministic; someone else's forecast
LIGHTGBM_THREADS = 4
QUANTILES = ("p10", "p50", "p90", "p10_raw", "p90_raw")


def forecast_days(root: Path = REPO_ROOT) -> list[date]:
    """Every delivery day with committed forecasts, oldest first."""
    folders = (root / settings()["paths"]["forecasts"]).glob("*")
    return sorted(date.fromisoformat(p.name) for p in folders if p.is_dir())


def compare(committed: dict[str, Any], replayed: dict[str, Any]) -> dict[str, Any]:
    """Whether two forecast files hold the same hours and calibration, and how far apart they are."""
    largest, values = 0.0, 0
    for zone, hours in committed["zones"].items():
        for ours, theirs in zip(replayed["zones"][zone], hours, strict=True):
            for name in QUANTILES:
                if theirs.get(name) is not None and ours.get(name) is not None:
                    largest = max(largest, abs(ours[name] - theirs[name]))
                    values += 1
    return {
        "identical": committed["zones"] == replayed["zones"]
        and committed.get("calibration") == replayed.get("calibration"),
        "max_abs_diff": largest,
        "values": values,
    }


def replay_day(
    day: date, prices: pd.DataFrame, weather: Any, table: pd.DataFrame, root: Path = REPO_ROOT
) -> dict[str, Any]:
    """Replay every deterministic ``ok`` forecast of one delivery day; ``table`` holds history rows."""
    folder = root / settings()["paths"]["forecasts"] / day.isoformat()
    hourly = pd.read_parquet(processed.processed_dir(root) / "prices_hourly.parquet")
    entries = {e.model_id: e for e in registry.load_registry()}
    documents = [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")]
    documents = [
        d
        for d in documents
        if d["status"] == "ok" and entries[d["model_id"]].config()["kind"] not in NOT_REPLAYED
    ]
    # Attempts in the order they ran; within one, the ensemble after its members.
    documents.sort(
        key=lambda d: (
            d["issued_at_utc"],
            entries[d["model_id"]].config()["kind"] == "ensemble",
            d["model_id"],
        )
    )
    out: dict[str, Any] = {"target_date": day.isoformat(), "models": {}}
    earlier: dict[str, dict[str, ZoneForecast] | None] = {}
    for issued, attempt in groupby(documents, key=lambda d: d["issued_at_utc"]):
        attempt = list(attempt)
        issue_time = datetime.fromisoformat(issued)
        rows = features.build_rows(day, issue_time, prices, weather)
        data = ModelInput(day, issue_time, rows, features.training_rows(table, issue_time))
        run = ForecastRun(day, issue_time, dry_run=True, out_root=root)
        results = dict(earlier)
        for document in attempt:
            model_id = document["model_id"]
            entry = entries[model_id]
            outcome = run_model(entry, data, results, root, dry_run=True)
            forecast, calibrated = outcome.forecast, None
            if outcome.status != "ok" or forecast is None:
                out["models"][model_id] = {
                    "identical": False,
                    "error": f"{outcome.status}: {outcome.error}",
                }
                continue
            if "conformal" in entry.config():
                calibrated = calibration.calibrate(
                    model_id, entry.config()["conformal"], forecast, day, issue_time, hourly, root
                )
                forecast = calibrated.forecast
            results[model_id] = forecast
            again = forecast_document(entry, run, "ok", forecast, {}, calibrated=calibrated)
            snapshot = pd.read_parquet(folder / document["inputs"]["input_snapshot"])
            out["models"][model_id] = {
                **compare(document, again),
                "issued_at_utc": issued,
                "max_input_diff": input_difference(snapshot, rows),
            }
        # A later attempt reads its ensemble members from the files, rounded, as live.
        for document in attempt:
            earlier[document["model_id"]] = read_forecast(folder / f"{document['model_id']}.json")
    return out


def input_difference(snapshot: pd.DataFrame, rows: pd.DataFrame) -> float:
    """The largest difference between the rebuilt features and the committed input snapshot.

    Infinite if a value is missing in only one of them. The label columns are
    left out: the truth was not known when the snapshot was written.
    """
    ignored = {"y", "y_available_at_utc", "issue_time_utc"}
    largest = 0.0
    for name in snapshot.columns.difference(list(ignored)):
        theirs, ours = snapshot[name], rows[name].reset_index(drop=True)
        if (theirs.isna() != ours.isna()).any():
            return float("inf")
        if pd.api.types.is_numeric_dtype(theirs):
            difference = (theirs.astype(float) - ours.astype(float)).abs().max()
            largest = max(largest, 0.0 if pd.isna(difference) else float(difference))
        elif (theirs.astype(str) != ours.astype(str)).any():
            return float("inf")
    return largest


# Worker processes load the inputs once and then replay one day per task.
_WORKER: dict[str, Any] = {}


def _init_worker(root: Path, table_path: Path) -> None:
    prices, weather = features.load_inputs(root)
    _WORKER.update(root=root, prices=prices, weather=weather, table=pd.read_parquet(table_path))


def _worker_day(day: date) -> dict[str, Any]:
    w = _WORKER
    return replay_day(day, w["prices"], w["weather"], w["table"], w["root"])


def replay(
    days: list[date], root: Path = REPO_ROOT, workers: int | None = None
) -> Iterator[dict[str, Any]]:
    """Replay ``days``, yielding each day's result as soon as it is done, in order.

    By default one worker per four cores: LightGBM uses four threads (its frozen
    config), and more threads than cores make it many times slower.
    """
    workers = workers or max(1, (os.cpu_count() or 4) // LIGHTGBM_THREADS)
    processed.rebuild_prices(root)
    processed.rebuild_weather(root)
    prices, weather = features.load_inputs(root)
    table = features.build_table(FIRST_HISTORY_DAY, max(days) - timedelta(days=1), prices, weather)
    with tempfile.TemporaryDirectory(prefix="spf-replay-") as tmp:
        table_path = Path(tmp) / "table.parquet"
        table.to_parquet(table_path, index=False)
        # spawn, never fork: see spf.pipeline.backtest
        with ProcessPoolExecutor(
            workers,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_init_worker,
            initargs=(root, table_path),
        ) as pool:
            for result in pool.map(_worker_day, days):
                log.info("replayed %s", result["target_date"])
                yield {**result, "machine": f"{platform.system()} {platform.machine()}"}
