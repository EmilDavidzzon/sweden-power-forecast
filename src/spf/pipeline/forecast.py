"""The morning forecast job (SPEC.md Section 7.1): ``spf forecast``.

1. Work out D (today in Stockholm), T = D + 1, gate closure and the issue time.
2. Stop if every model already has a forecast file for T.
3. Fetch what is missing: prices up to D, the ECMWF 00 UTC run of D (or, as a
   last resort, the live Forecast API).
4. Rebuild the processed tables and build point-in-time features.
5. Run every model that has no file for T yet, each in isolation (hard rule 10).
6. Write the forecast files, the input snapshot and the ledger rows.

Late forecasts (after gate closure) are still written, flagged ``on_time:
false``. Committing and pushing is the workflow's job, not this module's.
With ``dry_run`` all outputs go to a temporary directory.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from spf import ledger, timeutil
from spf.config import REPO_ROOT, locations, settings, zones
from spf.data import features, processed
from spf.data.store import raw_path, save_raw
from spf.models import ensemble, registry
from spf.models.base import MissingInput, Model, ModelInput, ModelSkipped, ZoneForecast
from spf.models.claude import ClaudeForecaster
from spf.pipeline.backfill import days_between
from spf.sources import elpris, entsoe, external, openmeteo
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

FIRST_HISTORY_DAY = date(2024, 3, 15)  # first target day with point-in-time weather
PRICE_DAYS_NEEDED = 14  # T-14 .. T-1 (Claude's prompt is the longest look-back)


@dataclass
class ForecastRun:
    """What one forecast run did, for the run log and the commit message."""

    target_day: date
    issue_time: datetime
    on_time: bool
    dry_run: bool
    out_root: Path
    statuses: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def n_ok(self) -> int:
        return sum(status == "ok" for status in self.statuses.values())


def provenance() -> dict[str, str | None]:
    """The code commit and Actions run that produced a file."""
    commit = os.environ.get("GITHUB_SHA")
    if commit is None:
        try:
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
                cwd=REPO_ROOT,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            commit = None
    run_url = None
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )
    return {"code_commit": commit, "github_run_url": run_url}


# --- Ingest -----------------------------------------------------------------


def _have_prices(root: Path, day: date, zone: str) -> bool:
    candidates = [
        raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root),
        raw_path(entsoe.SOURCE, f"{day:%Y}/{day.isoformat()}_{zone}", root),
        raw_path(entsoe.SOURCE, f"{day:%Y}/{day:%Y-%m}_{zone}", root),
    ]
    return any(path.exists() for path in candidates)


def ingest(client: HttpGetter, root: Path, target_day: date) -> list[str]:
    """Fetch the prices and the weather run the forecast needs, if not stored yet."""
    notes = []
    last_price_day = target_day - timedelta(days=1)
    token = entsoe.token_from_env()
    if token is None:
        notes.append("ENTSOE_API_TOKEN not set: ENTSO-E fallback off")
    for day in days_between(last_price_day - timedelta(days=PRICE_DAYS_NEEDED - 1), last_price_day):
        for zone in zones():
            if _have_prices(root, day, zone):
                continue
            raw = elpris.fetch_day(client, day, zone)
            path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
            if raw is None and token:
                eic = settings()["zones"][zone]["eic"]
                start = timeutil.local_midnight_utc(day)
                try:
                    raw = entsoe.fetch_day_ahead(
                        client, token, eic, start, start + timedelta(days=1)
                    )
                except entsoe.EntsoeError as exc:
                    notes.append(f"ENTSO-E {day} {zone}: {exc}")
                path = raw_path(entsoe.SOURCE, f"{day:%Y}/{day.isoformat()}_{zone}", root)
            if raw is None:
                notes.append(f"prices missing: {day} {zone}")
                continue
            save_raw(path, raw)

    run = datetime.combine(last_price_day, datetime.min.time(), UTC)
    run_path = raw_path(openmeteo.SOURCE_SINGLE_RUNS, openmeteo.single_run_key(run), root)
    if not run_path.exists():
        raw = openmeteo.fetch_single_run(client, run, locations())
        if raw is not None:
            save_raw(run_path, raw)
        else:
            notes.append(
                f"ECMWF run {run:%Y-%m-%d %H}Z not available; trying the live Forecast API"
            )
            latest = openmeteo.fetch_latest(client, locations())
            if latest is not None:
                key = f"{latest.fetched_at_utc:%Y}/{latest.fetched_at_utc:%Y-%m-%dT%H%M%S}Z"
                save_raw(raw_path(openmeteo.SOURCE_FORECAST_API, key, root), latest)
    return notes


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
) -> dict[str, Any]:
    """A forecast file in the format of SPEC.md 10.1 (local hours, EUR/MWh)."""
    hours = timeutil.delivery_hours(run.target_day)
    zones_out: dict[str, list[dict[str, Any]]] = {}
    for zone, zone_forecast in (forecast or {}).items():
        quantiles = {
            name: timeutil.from_canonical(run.target_day, list(values)) if values else None
            for name, values in (
                ("p10", zone_forecast.p10),
                ("p50", zone_forecast.p50),
                ("p90", zone_forecast.p90),
            )
        }
        zones_out[zone] = [
            {
                "hour_start_utc": f"{hour.start_utc:%Y-%m-%dT%H:%M:%SZ}",
                "hour_local": hour.hour_local,
                "p10": round(quantiles["p10"][i], 3) if quantiles["p10"] else None,
                "p50": round(quantiles["p50"][i], 3),
                "p90": round(quantiles["p90"][i], 3) if quantiles["p90"] else None,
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
        "config_sha256": entry.config_sha256,
        "inputs": inputs,
        "unit": "EUR/MWh",
        "zones": zones_out,
        "notes": notes,
    }
    if error is not None:
        document["error"] = error
    return document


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


def _entries_to_run(
    target_day: date, dry_run: bool, only: set[str] | None
) -> list[registry.RegistryEntry]:
    entries = []
    for entry in registry.load_registry():
        if only is not None and entry.model_id not in only:
            continue
        if entry.is_live(target_day) or (dry_run and entry.status == "active"):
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
    issue_time = now
    if dry_run and now >= timeutil.gate_closure_utc(target):
        issue_time = features.nominal_issue_time(target)  # simulate a past morning
    run = ForecastRun(
        target_day=target,
        issue_time=issue_time,
        on_time=timeutil.is_on_time(issue_time, target),
        dry_run=dry_run,
        out_root=out_root or root,
    )
    forecast_dir = run.out_root / settings()["paths"]["forecasts"] / target.isoformat()
    entries = [
        e
        for e in _entries_to_run(target, dry_run, only)
        if not (forecast_dir / f"{e.model_id}.json").exists()
    ]
    if not entries:
        run.notes.append("every model already has a forecast file")
        return run
    if not run.on_time:
        run.notes.append("late: issued after gate closure, will not be scored officially")
        log.warning(
            "forecast for %s is late (gate closure %s)", target, timeutil.gate_closure_utc(target)
        )

    run.notes += ingest(client, root, target)
    if any(e.config()["kind"] == "external" for e in entries):
        run.notes += snapshot_external(client, root, target)
    processed.rebuild_prices(root)
    processed.rebuild_weather(root)
    prices, weather = features.load_inputs(root)
    target_rows = features.build_rows(target, issue_time, prices, weather)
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

    results: dict[str, dict[str, ZoneForecast] | None] = {}
    for entry in entries:
        outcome = run_model(entry, data, results, root, run.dry_run)
        status, forecast, notes = outcome.status, outcome.forecast, None
        if isinstance(outcome.model, ClaudeForecaster) and outcome.model.call_log:
            _write_claude_log(run, outcome.model.call_log)
            if status == "ok":
                notes = outcome.model.call_log["rationale"]
        results[entry.model_id] = forecast
        run.statuses[entry.model_id] = status
        path = forecast_dir / f"{entry.model_id}.json"
        _write_json(
            path, forecast_document(entry, run, status, forecast, inputs, outcome.error, notes)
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
        "statuses": run.statuses,
        "notes": run.notes,
        **provenance(),
    }
    with (directory / f"{datetime.now(UTC):%Y-%m}.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
