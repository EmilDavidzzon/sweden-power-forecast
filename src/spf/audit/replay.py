"""Replay committed forecasts from the repository alone and compare them exactly.

For one delivery day, every deterministic model's committed forecast is made
again: features at the file's own ``issued_at_utc`` (so only what was public
then), a refit, the conformal calibration, and the same file builder. The hours
and the calibration block must then equal the committed file to the last digit.
Model outputs are stored with three decimals, so "exactly" means equal after
that rounding. ``claude_v1`` is never re-run: a call costs money, and its
answers are not deterministic.

The tree models depend on the processor. numpy rounds the wind feature
``wind3`` differently with and without AVX-512, which can flip a split and move
single hours by several EUR/MWh. The committed input snapshot shows which of the
two the live run had: only one gives exactly its ``wind3`` values. Each day is
replayed in a subprocess with that setting, and every forecast ends as

- ``exact``: the same numbers;
- ``not testable on this processor``: other numbers, but this machine cannot
  round as the live run did (not x86, or no AVX-512);
- ``mismatch``: other numbers with the live run's own setting.

Nothing under the repository is written except ``data/processed/``, which is
rebuilt from ``data/raw/``.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any

import pandas as pd

from spf import processor
from spf.audit.checks import issue_moment, late_prices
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
EXACT, NOT_TESTABLE, MISMATCH = "exact", "not testable on this processor", "mismatch"
AVX512_ON, AVX512_OFF, NOT_X86 = "AVX-512 on", "AVX-512 off", "not x86"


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


def available_settings() -> list[str]:
    """The processor settings this machine can replay with, its own first."""
    if not processor.is_x86():
        return [NOT_X86]
    return [AVX512_ON, AVX512_OFF] if processor.uses_avx512() else [AVX512_OFF]


def same_rounding(snapshot: pd.DataFrame) -> bool | None:
    """Whether this process gives exactly the live run's ``wind3``; None without weather."""
    if snapshot["wind"].isna().all():
        return None
    return bool((snapshot["wind"].clip(upper=features.WIND_CLIP_MS) ** 3).equals(snapshot["wind3"]))


def uses_wind_cube(model_id: str, entries: dict[str, registry.RegistryEntry]) -> bool:
    """Whether a model has ``wind3`` as an input, itself or through an ensemble member."""
    config = entries[model_id].config()
    members = config.get("members", [])
    return "wind3" in config.get("features", []) or any(uses_wind_cube(m, entries) for m in members)


def _folder(day: date, root: Path) -> Path:
    return root / settings()["paths"]["forecasts"] / day.isoformat()


def _documents(
    day: date, entries: dict[str, registry.RegistryEntry], root: Path
) -> list[dict[str, Any]]:
    """The day's ``ok`` forecast files of the models that can be replayed."""
    paths = sorted(_folder(day, root).glob("*.json"))
    documents = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    return [
        d
        for d in documents
        if d["status"] == "ok" and entries[d["model_id"]].config()["kind"] not in NOT_REPLAYED
    ]


def settings_for(day: date, available: list[str], root: Path = REPO_ROOT) -> list[str]:
    """The settings to replay ``day`` with: the live run's, or all if its inputs do not tell."""
    entries = {e.model_id: e for e in registry.load_registry()}
    answers = {
        same_rounding(pd.read_parquet(_folder(day, root) / d["inputs"]["input_snapshot"]))
        for d in _documents(day, entries, root)
        if "wind3" in entries[d["model_id"]].config().get("features", [])
    }
    if answers == {True}:
        return available[:1]
    if answers == {False}:
        return available[-1:]
    return available


def replay_day(
    day: date, prices: pd.DataFrame, weather: Any, table: pd.DataFrame, root: Path = REPO_ROOT
) -> dict[str, Any]:
    """Replay every deterministic ``ok`` forecast of one delivery day; ``table`` holds history rows."""
    folder = _folder(day, root)
    hourly = pd.read_parquet(processed.processed_dir(root) / "prices_hourly.parquet")
    entries = {e.model_id: e for e in registry.load_registry()}
    documents = _documents(day, entries, root)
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
        issue_time = max(map(issue_moment, attempt))
        late = late_prices(root, day, issue_time)
        known, truth, history = prices.drop(index=late, errors="ignore"), hourly, table
        if late:  # the live run had none of these prices, for its features or anything else
            history = features.build_table(
                FIRST_HISTORY_DAY, day - timedelta(days=1), known, weather
            )
            zone_days = pd.MultiIndex.from_frame(
                hourly[["zone"]].assign(day=pd.to_datetime(hourly["delivery_day"]).dt.date)
            )
            truth = hourly[~zone_days.isin(late)]
        rows = features.build_rows(day, issue_time, known, weather)
        data = ModelInput(day, issue_time, rows, features.training_rows(history, issue_time))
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
                    model_id, entry.config()["conformal"], forecast, day, issue_time, truth, root
                )
                forecast = calibrated.forecast
            results[model_id] = forecast
            again = forecast_document(entry, run, "ok", forecast, {}, calibrated=calibrated)
            snapshot = pd.read_parquet(folder / document["inputs"]["input_snapshot"])
            out["models"][model_id] = {
                **compare(document, again),
                "issued_at_utc": issued,
                "max_input_diff": input_difference(snapshot, rows),
                "same_rounding": same_rounding(snapshot)
                if uses_wind_cube(model_id, entries)
                else True,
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
        elif (theirs.astype(str) != ours.astype(str))[theirs.notna()].any():
            return float("inf")
    return largest


def outcome(result: dict[str, Any], available: list[str]) -> str:
    """Judge one replayed forecast (see the module docstring)."""
    if result["identical"]:
        return EXACT
    if "error" in result:
        return MISMATCH
    if available == [NOT_X86]:
        return NOT_TESTABLE
    if not result["same_rounding"] and AVX512_ON not in available:
        return NOT_TESTABLE
    return MISMATCH


@contextmanager
def _environment(setting: str) -> Iterator[None]:
    """Processes started inside this block import numpy with ``setting``."""
    before = {name: os.environ.get(name) for name in processor.WITHOUT_AVX512}
    if setting == AVX512_OFF:
        os.environ.update(processor.WITHOUT_AVX512)
    try:
        yield
    finally:
        for name, value in before.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


# Each worker process builds the training table itself, with its own rounding.
_WORKER: dict[str, Any] = {}


def _init_worker(root: Path, last_day: date) -> None:
    prices, weather = features.load_inputs(root)
    table = features.build_table(FIRST_HISTORY_DAY, last_day, prices, weather)
    _WORKER.update(root=root, prices=prices, weather=weather, table=table)


def _worker_day(day: date) -> dict[str, Any]:
    w = _WORKER
    return replay_day(day, w["prices"], w["weather"], w["table"], w["root"])


def replay(
    days: list[date], root: Path = REPO_ROOT, workers: int | None = None
) -> list[dict[str, Any]]:
    """Replay ``days``, each with the live run's processor setting, and judge every forecast.

    By default one worker per four cores: LightGBM uses four threads (its frozen
    config), and more threads than cores make it many times slower.
    """
    workers = workers or max(1, (os.cpu_count() or 4) // LIGHTGBM_THREADS)
    processed.rebuild_prices(root)
    processed.rebuild_weather(root)
    available = available_settings()
    wanted = {day: settings_for(day, available, root) for day in days}
    results = {day: {"target_date": day.isoformat(), "models": {}} for day in days}
    for setting in available:
        chosen = [day for day in days if setting in wanted[day]]
        if not chosen:
            continue
        # spawn, never fork: numpy reads the setting when a new process imports it
        with (
            _environment(setting),
            ProcessPoolExecutor(
                min(workers, len(chosen)),
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_init_worker,
                initargs=(root, max(days) - timedelta(days=1)),
            ) as pool,
        ):
            for day, result in zip(chosen, pool.map(_worker_day, chosen), strict=True):
                log.info("replayed %s with %s", day, setting)
                models = results[day]["models"]
                for model_id, again in result["models"].items():
                    if not models.get(model_id, {}).get("identical"):  # an exact try stands
                        judged = outcome(again, available)
                        models[model_id] = {**again, "setting": setting, "outcome": judged}
    return list(results.values())
