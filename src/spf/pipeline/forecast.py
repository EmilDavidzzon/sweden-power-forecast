"""The morning forecast job (SPEC.md Section 7.1): ``spf forecast``.

1. Work out D (today in Stockholm), T = D + 1, gate closure and the issue time.
2. Stop if it is too early to forecast T (live runs only, see below), or if
   every model already has a forecast file for T.
3. Fetch what is missing: prices up to D from elprisetjustnu.se and the ECMWF
   00 UTC run of D (on the last attempt also the fallbacks, see below).
4. Rebuild the processed tables and build point-in-time features.
5. Run every model that has no file for T yet, each in isolation (hard rule 10),
   and calibrate the intervals of models with a ``conformal`` config
   (``spf.pipeline.calibration``).
6. Write the forecast files, the input snapshot and the ledger rows.

Too early: GitHub can start a scheduled run many hours late, after midnight in
Stockholm, when T is already the next day. A live run for T issues nothing
before ``schedule.earliest_issue_utc`` on D (settings.yaml): it logs "too early"
and writes nothing at all.

Weather: models that use weather wait for D's 00 UTC run. If it is not there,
they are deferred until the last attempt, the only one that may fall back to
older weather (Previous Runs) or the live Forecast API. Every forecast file
records the source and run in its input snapshot and, in ``weather_fallback``,
whether the model used anything but D's 00 UTC run (never true for the naive
models, which use no weather). With no weather at all they are
``missing_source``: no model forecasts silently without an input it uses.

First write wins: a model that has a file for T is never run again for T, so
no later run can replace a forecast. A model that is not ``ok`` (failed,
missing input, skipped) gets its file only on the last attempt, from
``schedule.final_attempt_from_utc`` on D (settings.yaml); an earlier attempt
logs it in the run log and leaves it for the next attempt to retry. Retrying
cannot pick a better forecast, because an ``ok`` forecast is never rerun.

Late forecasts (after gate closure) are still written, flagged ``on_time:
false``. Committing and pushing is the workflow's job, not this module's.
With ``dry_run`` all outputs go to a temporary directory.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from spf import ledger, processor, timeutil
from spf.config import REPO_ROOT, locations, settings, zones
from spf.data import features, processed
from spf.data.store import RawResponse, raw_path, save_raw
from spf.models import ensemble, registry
from spf.models.base import MissingInput, Model, ModelInput, ModelSkipped, ZoneForecast
from spf.models.claude import ClaudeForecaster
from spf.pipeline import calibration
from spf.pipeline.backfill import days_between
from spf.pipeline.calibration import Calibrated
from spf.sources import elpris, external, openmeteo
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

FIRST_HISTORY_DAY = date(2024, 3, 15)  # first target day with point-in-time weather
PRICE_DAYS_NEEDED = 14  # T-14 .. T-1 (Claude's prompt is the longest look-back)
WEATHER_FREE_KINDS = {"naive_d7", "naive_similar_day", "external"}


@dataclass
class ForecastRun:
    """What one forecast run did, for the run log and the commit message."""

    target_day: date
    issue_time: datetime
    dry_run: bool
    out_root: Path
    final_attempt: bool = True
    too_early: bool = False  # before the earliest issue time: nothing was run or written
    statuses: dict[str, str] = field(default_factory=dict)
    deferred: list[str] = field(default_factory=list)  # not ok, left for a later attempt
    notes: list[str] = field(default_factory=list)

    @property
    def on_time(self) -> bool:
        return timeutil.is_on_time(self.issue_time, self.target_day)

    @property
    def n_ok(self) -> int:
        return sum(status == "ok" for status in self.statuses.values())


def provenance() -> dict[str, str | None]:
    """The code commit and Actions run (and attempt) that produced a file.

    The commit is the one checked out (the workflows check out the tip of
    ``main``, which can be newer than the commit that triggered the run).
    """
    try:
        commit: str | None = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=REPO_ROOT,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = os.environ.get("GITHUB_SHA")
    run_url = None
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )
        if os.environ.get("GITHUB_RUN_ATTEMPT"):  # the score job checks this attempt's job times
            run_url += f"/attempts/{os.environ['GITHUB_RUN_ATTEMPT']}"
    return {"code_commit": commit, "github_run_url": run_url}


def trigger() -> dict[str, str | None]:
    """What started this run, from the GitHub Actions environment (all None locally).

    ``source`` and ``slot`` come from the workflow: ``cf-cron`` and the
    scheduled time for the Cloudflare Worker's dispatches (ops/dispatch-worker/),
    or the cron line for GitHub's own schedule. Validity never depends on
    them: an official forecast is the first on-time one per model and day.
    """

    def env(name: str) -> str | None:
        return os.environ.get(name) or None

    return {
        "event": env("GITHUB_EVENT_NAME"),
        "actor": env("GITHUB_ACTOR"),
        "source": env("SPF_TRIGGER_SOURCE"),
        "slot": env("SPF_TRIGGER_SLOT"),
    }


def _schedule_time(target_day: date, name: str) -> datetime:
    """A UTC clock time from settings.yaml's ``schedule``, on D = T - 1."""
    clock = time.fromisoformat(settings()["schedule"][name])
    return datetime.combine(target_day - timedelta(days=1), clock, UTC)


def earliest_issue_utc(target_day: date) -> datetime:
    """Before this time on D = T - 1, a live run issues no forecast for T."""
    return _schedule_time(target_day, "earliest_issue_utc")


def final_attempt_utc(target_day: date) -> datetime:
    """From this time on D = T - 1, a run is the last attempt before gate closure."""
    return _schedule_time(target_day, "final_attempt_from_utc")


def weather_run_utc(target_day: date) -> datetime:
    """The ECMWF run that forecasts for T use: 00 UTC on D = T - 1."""
    return datetime.combine(target_day - timedelta(days=1), time(0), UTC)


def uses_weather(entry: registry.RegistryEntry) -> bool:
    """Whether a model needs the weather forecast, itself or through its members."""
    return entry.config()["kind"] not in WEATHER_FREE_KINDS


# --- Ingest -----------------------------------------------------------------


def ingest_prices(client: HttpGetter, root: Path, target_day: date) -> list[str]:
    """Fetch the prices the forecast needs, if not stored yet; returns notes.

    Prices come only from elprisetjustnu.se: ENTSO-E's are not open for re-use,
    so they are never a model input (DATA_SOURCES.md).
    """
    notes = []
    last_price_day = target_day - timedelta(days=1)
    for day in days_between(last_price_day - timedelta(days=PRICE_DAYS_NEEDED - 1), last_price_day):
        for zone in zones():
            path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
            if path.exists():
                continue
            raw = elpris.fetch_day(client, day, zone)
            if raw is None:
                notes.append(f"prices missing: {day} {zone}")
                continue
            save_raw(path, raw)
    return notes


def _or_none(fetch: Callable[..., RawResponse | None], *args: Any) -> RawResponse | None:
    """A weather response; None if the source fails (it never stops the job, hard rule 10)."""
    try:
        return fetch(*args)
    except (httpx.HTTPError, openmeteo.RateLimited) as exc:
        log.warning("%s failed: %s", fetch.__name__, type(exc).__name__)
        return None


def ingest_weather_run(client: HttpGetter, root: Path, target_day: date) -> bool:
    """Fetch the 00 UTC run of D, if not stored yet; returns whether it is stored now."""
    run = weather_run_utc(target_day)
    path = raw_path(openmeteo.SOURCE_SINGLE_RUNS, openmeteo.single_run_key(run), root)
    if path.exists():
        return True
    if run in openmeteo.never_fetched_runs():  # only a dry run of a past day can ask for one
        return False
    raw = _or_none(openmeteo.fetch_single_run, client, run, locations())
    if raw is None:
        return False
    save_raw(path, raw)
    return True


def ingest_fallback_weather(client: HttpGetter, root: Path, target_day: date) -> datetime | None:
    """Store the fallback weather for T: Previous Runs values and the live Forecast API.

    Both are stored; the feature builder picks between them. Returns when the
    Forecast API was fetched: its values only count as public from then on, so
    a forecast must be issued no earlier than that to use them.
    """
    day = target_day - timedelta(days=1)  # D and T in UTC cover the local delivery day
    path = raw_path(openmeteo.SOURCE_PREVIOUS_RUNS, f"{day:%Y}/{day}_{target_day}", root)
    if not path.exists():
        previous = _or_none(openmeteo.fetch_previous_runs, client, day, target_day, locations())
        if previous is not None:
            save_raw(path, previous)
    latest = _or_none(openmeteo.fetch_latest, client, locations())
    if latest is None:
        return None
    key = f"{latest.fetched_at_utc:%Y}/{latest.fetched_at_utc:%Y-%m-%dT%H%M%S}Z"
    save_raw(raw_path(openmeteo.SOURCE_FORECAST_API, key, root), latest)
    return latest.fetched_at_utc


def snapshot_external(client: HttpGetter, root: Path, target_day: date) -> list[str]:
    """Store this morning's snapshot of the external feed (one request per zone)."""
    notes = []
    for zone in zones():
        path = raw_path(external.SOURCE, external.raw_key(target_day, zone), root)
        if path.exists():
            continue
        raw = external.fetch_snapshot(client, zone)
        if raw is None:
            notes.append(f"external snapshot missing: {zone}")
            continue
        save_raw(path, raw)
    return notes


# --- Forecast files ---------------------------------------------------------


def forecast_document(
    entry: registry.RegistryEntry,
    run: ForecastRun,
    status: str,
    forecast: dict[str, ZoneForecast] | None,
    inputs: dict[str, Any],
    error: str | None = None,
    notes: str | None = None,
    calibrated: Calibrated | None = None,
) -> dict[str, Any]:
    """A forecast file in the format of SPEC.md 10.1 (local hours, EUR/MWh).

    For a calibrated model, ``forecast`` is the calibrated forecast and each
    hour also keeps the model's raw interval (``p10_raw``, ``p90_raw``).
    """
    hours = timeutil.delivery_hours(run.target_day)

    def local(values: tuple[float, ...] | None) -> list[float] | None:
        return timeutil.from_canonical(run.target_day, list(values)) if values else None

    zones_out: dict[str, list[dict[str, Any]]] = {}
    for zone, zone_forecast in (forecast or {}).items():
        quantiles = {
            "p10": local(zone_forecast.p10),
            "p50": local(zone_forecast.p50),
            "p90": local(zone_forecast.p90),
        }
        if calibrated is not None and calibrated.raw[zone].p10 is not None:
            quantiles["p10_raw"] = local(calibrated.raw[zone].p10)
            quantiles["p90_raw"] = local(calibrated.raw[zone].p90)
        zones_out[zone] = [
            {
                "hour_start_utc": f"{hour.start_utc:%Y-%m-%dT%H:%M:%SZ}",
                "hour_local": hour.hour_local,
                **{
                    name: round(values[i], 3) if values else None
                    for name, values in quantiles.items()
                },
            }
            for i, hour in enumerate(hours)
        ]
    document = {
        "schema_version": 1,
        "model_id": entry.model_id,
        "target_date": run.target_day.isoformat(),
        "issued_at_utc": f"{run.issue_time:%Y-%m-%dT%H:%M:%SZ}",
        "gate_closure_utc": f"{timeutil.gate_closure_utc(run.target_day):%Y-%m-%dT%H:%M:%SZ}",
        "on_time": run.on_time,
        "status": status,
        **provenance(),
        "trigger": trigger(),
        "processor": processor.describe(),
        "config_sha256": entry.config_sha256,
        "inputs": inputs,
        "unit": "EUR/MWh",
        "zones": zones_out,
        "notes": notes,
    }
    if calibrated is not None:
        document["calibration"] = calibrated.record()
    if error is not None:
        document["error"] = error
    return document


def read_forecast(path: Path) -> dict[str, ZoneForecast] | None:
    """A written forecast file back as canonical-hour forecasts; None unless ``ok``."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if document["status"] != "ok":
        return None
    day = date.fromisoformat(document["target_date"])

    def canonical(hours: list[dict[str, Any]], name: str) -> tuple[float, ...]:
        return tuple(timeutil.to_canonical(day, [hour[name] for hour in hours]))

    return {
        zone: ZoneForecast(
            p50=canonical(hours, "p50"),
            p10=canonical(hours, "p10") if hours[0]["p10"] is not None else None,
            p90=canonical(hours, "p90") if hours[0]["p90"] is not None else None,
        )
        for zone, hours in document["zones"].items()
    }


def _write_json(path: Path, document: dict[str, Any]) -> None:
    if path.exists():
        raise FileExistsError(f"forecast files are immutable: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# --- Run --------------------------------------------------------------------


@dataclass(frozen=True)
class ModelOutcome:
    """One model's result for one target day."""

    status: str  # ok, missing_source, failed, skipped_no_key, skipped_budget
    forecast: dict[str, ZoneForecast] | None
    error: str | None = None
    model: Model | None = None  # the fitted model, for its logs and diagnostics


def run_model(
    entry: registry.RegistryEntry,
    data: ModelInput,
    earlier: dict[str, dict[str, ZoneForecast] | None],
    root: Path = REPO_ROOT,
    dry_run: bool = False,
) -> ModelOutcome:
    """Build, refit and run one model in isolation (hard rule 10).

    The live job and the backtest both call this. ``earlier`` holds the
    forecasts of models already run for the same day (the ensemble's members).
    """
    model = None
    try:
        if entry.config()["kind"] == "ensemble":
            return ModelOutcome("ok", ensemble.combine(earlier, entry.config()["members"]))
        model = registry.build_model(entry, data_root=root, dry_run=dry_run)
        return ModelOutcome("ok", model.predict(data), model=model)
    except MissingInput as exc:
        return ModelOutcome("missing_source", None, str(exc), model)
    except ModelSkipped as exc:
        return ModelOutcome(exc.status, None, str(exc), model)
    except Exception as exc:  # failure isolation: one model never stops the others
        log.exception("%s failed", entry.model_id)
        return ModelOutcome("failed", None, f"{type(exc).__name__}: {exc}", model)


def weather_problem(target_rows: pd.DataFrame, run: ForecastRun) -> str | None:
    """Why models that use weather may not run now; None if they may.

    They wait for D's 00 UTC run until the last attempt, which may use any
    weather that was public at issue time, but never none.
    """
    if uses_planned_weather(target_rows, run.target_day):
        return None
    planned = f"ECMWF run {weather_run_utc(run.target_day):%Y-%m-%d %H}Z not available"
    if not run.final_attempt:
        return f"{planned}; waiting for it until the last attempt"
    if target_rows["weather_source"].iloc[0] == "missing":
        return f"{planned}, and no fallback weather either"
    return None


def uses_planned_weather(target_rows: pd.DataFrame, target_day: date) -> bool:
    """Whether the features' weather is the planned one: the 00 UTC run of D."""
    run_init = target_rows["weather_run_init_utc"].iloc[0]
    return pd.notna(run_init) and run_init == pd.Timestamp(weather_run_utc(target_day))


def _entries_to_run(
    target_day: date, dry_run: bool, only: set[str] | None
) -> list[registry.RegistryEntry]:
    entries = []
    for entry in registry.load_registry():
        if only is not None and entry.model_id not in only:
            continue
        # a dry run may run a model before its launch, but never one that has ended
        before_launch = dry_run and entry.status == "active" and not entry.has_ended(target_day)
        if entry.is_live(target_day) or before_launch:
            entries.append(entry)
    order = {"claude": 1, "ensemble": 2}
    return sorted(entries, key=lambda e: order.get(e.config()["kind"], 0))


def run_forecast(
    client: HttpGetter,
    now: datetime,
    target_day: date | None = None,
    dry_run: bool = False,
    only: set[str] | None = None,
    root: Path = REPO_ROOT,
    out_root: Path | None = None,
    history_start: date = FIRST_HISTORY_DAY,
) -> ForecastRun:
    """Run the morning job; see the module docstring."""
    target = target_day or timeutil.target_day(now)
    simulated = dry_run and now >= timeutil.gate_closure_utc(target)  # a past morning
    run = ForecastRun(
        target_day=target,
        issue_time=features.nominal_issue_time(target) if simulated else now,
        dry_run=dry_run,
        out_root=out_root or root,
        final_attempt=now >= final_attempt_utc(target),
    )
    if not dry_run and now < earliest_issue_utc(target):
        run.too_early = True
        run.notes.append(
            f"too early: forecasts for {target} are issued from "
            f"{earliest_issue_utc(target):%Y-%m-%d %H:%M} UTC"
        )
        return run
    forecast_dir = run.out_root / settings()["paths"]["forecasts"] / target.isoformat()
    written = {path.stem for path in forecast_dir.glob("*.json")}
    entries = [e for e in _entries_to_run(target, dry_run, only) if e.model_id not in written]
    if not entries:
        run.notes.append("every model already has a forecast file")
        return run
    run.notes += ingest_prices(client, root, target)
    if not ingest_weather_run(client, root, target):
        run.notes.append(f"ECMWF run {weather_run_utc(target):%Y-%m-%d %H}Z not available")
        if run.final_attempt:
            fetched_at = ingest_fallback_weather(client, root, target)
            if fetched_at is not None and not simulated:
                run.issue_time = max(run.issue_time, fetched_at)
    issue_time = run.issue_time
    if not run.on_time:
        run.notes.append("late: issued after gate closure, will not be scored officially")
        log.warning(
            "forecast for %s is late (gate closure %s)", target, timeutil.gate_closure_utc(target)
        )
    if any(e.config()["kind"] == "external" for e in entries):
        run.notes += snapshot_external(client, root, target)
    price_tables = processed.rebuild_prices(root)
    processed.rebuild_weather(root)
    prices, weather = features.load_inputs(root)
    target_rows = features.build_rows(target, issue_time, prices, weather)
    problem = weather_problem(target_rows, run)
    if problem and not run.final_attempt:
        for entry in filter(uses_weather, entries):
            _defer(run, entry.model_id, "missing_source", problem)
        entries = [entry for entry in entries if not uses_weather(entry)]
        if not entries:
            _append_run_log(run)
            return run
    if run.final_attempt and not uses_planned_weather(target_rows, target):
        run.notes.append(f"weather fallback: {target_rows['weather_source'].iloc[0]}")
    table = features.build_table(history_start, target - timedelta(days=1), prices, weather)
    data = ModelInput(target, issue_time, target_rows, features.training_rows(table, issue_time))

    snapshot = forecast_dir / "inputs.parquet"
    if snapshot.exists():
        snapshot = forecast_dir / f"inputs_{issue_time:%H%M%S}.parquet"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    target_rows.to_parquet(snapshot, index=False)
    inputs = {
        "prices_through": (target - timedelta(days=1)).isoformat(),
        "weather_source": str(target_rows["weather_source"].iloc[0]),
        "weather_run_init_utc": (
            f"{target_rows['weather_run_init_utc'].iloc[0]:%Y-%m-%dT%H:%MZ}"
            if target_rows["weather_run_init_utc"].notna().iloc[0]
            else None
        ),
        "input_snapshot": snapshot.name,
        "input_snapshot_sha256": ledger.file_sha256(snapshot),
    }

    fallback = not uses_planned_weather(target_rows, target)

    # forecasts an earlier attempt wrote for T (the ensemble's members, if any)
    results = {model_id: read_forecast(forecast_dir / f"{model_id}.json") for model_id in written}
    for entry in entries:
        if problem and uses_weather(entry):
            outcome = ModelOutcome("missing_source", None, problem)
        else:
            outcome = run_model(entry, data, results, root, run.dry_run)
        status, forecast, error, notes = outcome.status, outcome.forecast, outcome.error, None
        calibrated = None
        if status == "ok" and "conformal" in entry.config():
            try:
                calibrated = calibration.calibrate(
                    entry.model_id,
                    entry.config()["conformal"],
                    forecast,
                    target,
                    issue_time,
                    price_tables.hourly,
                    root,
                )
                forecast = calibrated.forecast
            except Exception as exc:  # the recipe includes calibration: no calibration, no forecast
                log.exception("%s: calibration failed", entry.model_id)
                status, forecast, error = (
                    "failed",
                    None,
                    f"calibration: {type(exc).__name__}: {exc}",
                )
        if isinstance(outcome.model, ClaudeForecaster) and outcome.model.call_log:
            _write_claude_log(run, outcome.model.call_log)
            if status == "ok":
                notes = outcome.model.call_log["rationale"]
        results[entry.model_id] = forecast
        run.statuses[entry.model_id] = status
        if status != "ok" and not run.final_attempt:
            _defer(run, entry.model_id, status, error)
            continue
        path = forecast_dir / f"{entry.model_id}.json"
        # true: this model used other weather than the planned 00 UTC run of D
        model_inputs = inputs | {"weather_fallback": fallback and uses_weather(entry)}
        _write_json(
            path,
            forecast_document(entry, run, status, forecast, model_inputs, error, notes, calibrated),
        )
        ledger.append(
            run.out_root / settings()["paths"]["ledger"],
            run.out_root,
            path,
            target.isoformat(),
            entry.model_id,
            f"{issue_time:%Y-%m-%dT%H:%M:%SZ}",
            run.on_time,
        )
        log.info("%s: %s", entry.model_id, status)
    _append_run_log(run)
    return run


def _defer(run: ForecastRun, model_id: str, status: str, error: str | None) -> None:
    """Leave a model that is not ok to a later attempt: logged, no file written."""
    run.statuses[model_id] = status
    run.deferred.append(model_id)
    run.notes.append(
        f"{model_id}: {status}, not written; a later attempt retries it"
        + (f" ({error})" if error else "")
    )
    log.warning("%s: %s, left for a later attempt", model_id, status)


def _write_claude_log(run: ForecastRun, call_log: dict[str, Any]) -> None:
    directory = run.out_root / settings()["paths"]["logs"] / "claude"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{run.target_day.isoformat()}.json"
    if path.exists():
        path = directory / f"{run.target_day.isoformat()}_{run.issue_time:%H%M%S}.json"
    path.write_text(json.dumps(call_log, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _append_run_log(run: ForecastRun) -> None:
    directory = run.out_root / settings()["paths"]["logs"] / "runs"
    directory.mkdir(parents=True, exist_ok=True)
    line = {
        "job": "forecast",
        "run_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "target_date": run.target_day.isoformat(),
        "issued_at_utc": f"{run.issue_time:%Y-%m-%dT%H:%M:%SZ}",
        "on_time": run.on_time,
        "dry_run": run.dry_run,
        "final_attempt": run.final_attempt,
        "statuses": run.statuses,
        "deferred": run.deferred,
        "notes": run.notes,
        **provenance(),
        "trigger": trigger(),
    }
    with (directory / f"{datetime.now(UTC):%Y-%m}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
