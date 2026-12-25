"""The afternoon scoring job (SPEC.md Section 7.2): ``spf score``.

For every delivery day of the last week that has forecasts but no score yet:
fetch the truth (elprisetjustnu.se; ENTSO-E only as a cross-check),
validate it, score every forecast file and write ``scores/daily/{T}.json``.
Then rebuild ``scores/summary.json`` (since launch, last 30 days, per month, the
phase of the experiment and, from day 90, tests) and, when a month has ended and
its days are settled, its report. A run that changes nothing writes nothing.
Only on-time forecasts of models effective for that day count. A forecast made
before its model ended is scored even if the end was entered in the registry
first (``last_delivery_day``): the record decides, not a later edit.

On time is checked twice: the forecast file's issue time (the runner's clock)
and GitHub's own record. The job that wrote the forecast must have completed
before gate closure by the Actions API's ``completed_at``
(``spf.sources.github_actions``), a server timestamp later than the push. If
GitHub cannot be asked, the day waits for the next score run.
"""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data import processed
from spf.data.store import raw_path, save_raw
from spf.data.validate import CROSS_CHECK_TOLERANCE
from spf.eval import dm_test, hypotheses, metrics, phase, reports
from spf.models import registry
from spf.pipeline.backfill import days_between
from spf.pipeline.forecast import provenance
from spf.sources import elpris, entsoe, github_actions
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

LOOKBACK_DAYS = 7
DM_REFERENCES = ("naive_sd", "gbm_v1")


@dataclass
class ScoreRun:
    out_root: Path
    scored: list[date] = field(default_factory=list)
    waiting: list[date] = field(default_factory=list)  # truth not (yet) available
    notes: list[str] = field(default_factory=list)


def _dirs(out_root: Path) -> tuple[Path, Path]:
    paths = settings()["paths"]
    return out_root / paths["forecasts"], out_root / paths["scores"]


def fetch_truth(client: HttpGetter, root: Path, day: date) -> list[str]:
    """Store elprisetjustnu.se prices for ``day`` and, with a token, ENTSO-E's for the cross-check.

    ENTSO-E files land in ``data/raw/entsoe/``, which git ignores: they are not
    open for re-use, so they only live on the machine that runs the check.
    """
    notes = []
    token = entsoe.token_from_env()
    for zone in zones():
        path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
        if not path.exists():
            raw = elpris.fetch_day(client, day, zone)
            if raw is not None:
                save_raw(path, raw)
        if token is None:
            continue
        daily = raw_path(entsoe.SOURCE, f"{day:%Y}/{day.isoformat()}_{zone}", root)
        monthly = raw_path(entsoe.SOURCE, f"{day:%Y}/{day:%Y-%m}_{zone}", root)
        if daily.exists() or monthly.exists():
            continue
        start = timeutil.local_midnight_utc(day)
        eic = settings()["zones"][zone]["eic"]
        try:
            raw = entsoe.fetch_day_ahead(client, token, eic, start, start + timedelta(days=1))
        except entsoe.EntsoeError as exc:
            notes.append(f"ENTSO-E {day} {zone}: {exc}")
            continue
        if raw is not None:
            save_raw(daily, raw)
    return notes


def _truth(tables: processed.PriceTables, day: date) -> dict[str, dict[str, Any]] | None:
    """Validated hourly truth per zone, or None if any zone is not available yet."""
    out = {}
    for zone in zones():
        checks = tables.checks[
            (tables.checks["zone"] == zone) & (tables.checks["delivery_day"] == day)
        ]
        used = checks[checks["used"]]
        if used.empty:
            return None
        hourly = tables.hourly[
            (tables.hourly["zone"] == zone) & (tables.hourly["delivery_day"] == day)
        ]
        difference = used["cross_check_max_abs_diff"].iloc[0]
        difference = None if pd.isna(difference) else float(difference)
        out[zone] = {
            "source": str(used["source"].iloc[0]),
            "cross_check_max_abs_diff": difference,
            "cross_check_flag": difference is not None and difference > CROSS_CHECK_TOLERANCE,
            "hours": [
                {
                    "hour_start_utc": f"{row.hour_start_utc:%Y-%m-%dT%H:%M:%SZ}",
                    "hour_local": row.hour_local,
                    "eur_mwh": round(float(row.eur_mwh), 4),
                }
                for row in hourly.sort_values("hour_start_utc").itertuples()
            ],
        }
    return out


def score_forecast(
    document: dict[str, Any],
    truth: dict[str, dict[str, Any]],
    previous: dict[str, dict[str, Any]] | None,
    effective: bool,
    job_completed_at: datetime | None = None,
    require_job_time: bool = True,
) -> dict[str, Any]:
    """Score one forecast file against the truth.

    Official only if ``ok``, on time by its issue time and by GitHub's record
    (its forecast job completed before gate closure), and effective. Dry runs
    pass ``require_job_time=False``: local runs have no Actions run.
    """
    status, on_time = document["status"], document["on_time"]
    gate_closure = timeutil.gate_closure_utc(date.fromisoformat(document["target_date"]))
    reason = None
    if status != "ok":
        reason = f"status {status}"
    elif not on_time:
        reason = "late (issued after gate closure)"
    elif job_completed_at is None and require_job_time:
        reason = "no GitHub Actions run to confirm the time"
    elif job_completed_at is not None and job_completed_at >= gate_closure:
        reason = (
            f"late by GitHub's record (forecast job completed "
            f"{job_completed_at:%Y-%m-%dT%H:%M:%SZ}, after gate closure)"
        )
    elif not effective:
        reason = "model not effective for this day"
    zones_out = {}
    for zone, hours in document["zones"].items():
        actual = {h["hour_start_utc"]: h["eur_mwh"] for h in truth[zone]["hours"]}
        if [h["hour_start_utc"] for h in hours] != list(actual):
            raise ValueError(f"{document['model_id']} {zone}: hours do not match the truth")
        has_interval = hours[0]["p10"] is not None
        previous_truth = [h["eur_mwh"] for h in previous[zone]["hours"]] if previous else None
        zones_out[zone] = metrics.score_day(
            truth=list(actual.values()),
            p50=[h["p50"] for h in hours],
            p10=[h["p10"] for h in hours] if has_interval else None,
            p90=[h["p90"] for h in hours] if has_interval else None,
            previous_truth=previous_truth,
        )
    return {
        "status": status,
        "on_time": on_time,
        "job_completed_at_utc": (
            None if job_completed_at is None else f"{job_completed_at:%Y-%m-%dT%H:%M:%SZ}"
        ),
        "scored": reason is None,
        "reason": reason,
        "zones": zones_out,
    }


def job_times(
    documents: list[dict[str, Any]], runner: github_actions.Runner
) -> dict[str, datetime]:
    """GitHub's completion time of the forecast job behind each on-time ``ok`` forecast.

    Raises if GitHub cannot be asked or a job has not completed; the day then waits.
    """
    by_run: dict[str, datetime] = {}
    times = {}
    for document in documents:
        url = document["github_run_url"]
        if document["status"] != "ok" or not document["on_time"] or url is None:
            continue
        if url not in by_run:
            completed = github_actions.forecast_job_completed_at(url, runner)
            if completed is None:
                raise ValueError(f"the forecast job of {url} has not completed")
            by_run[url] = completed
        times[document["model_id"]] = by_run[url]
    return times


def _forecast_days(forecasts_dir: Path, scores_dir: Path, first: date, last: date) -> list[date]:
    days = []
    for folder in sorted(forecasts_dir.glob("*")):
        try:
            day = date.fromisoformat(folder.name)
        except ValueError:
            continue
        if first <= day <= last and not (scores_dir / "daily" / f"{day}.json").exists():
            days.append(day)
    return days


def run_score(
    client: HttpGetter,
    now: datetime,
    target_day: date | None = None,
    dry_run: bool = False,
    root: Path = REPO_ROOT,
    out_root: Path | None = None,
    gh: github_actions.Runner = github_actions.gh,
) -> ScoreRun:
    """Score every delivery day of the last week that has forecasts but no score.

    ``gh`` runs the GitHub command line tool (a fake in tests).
    """
    run = ScoreRun(out_root=out_root or root)
    forecasts_dir, scores_dir = _dirs(run.out_root)
    today = timeutil.local_date(now)
    if target_day is not None:
        days = _forecast_days(forecasts_dir, scores_dir, target_day, target_day)
    else:
        days = _forecast_days(
            forecasts_dir,
            scores_dir,
            today - timedelta(days=LOOKBACK_DAYS),
            today + timedelta(days=1),
        )
    if days:
        for day in days:
            run.notes += fetch_truth(client, root, day)
        tables = processed.rebuild_prices(root)
        entries = {e.model_id: e for e in registry.load_registry()}
        for day in days:
            truth = _truth(tables, day)
            if truth is None:
                run.waiting.append(day)
                continue
            documents = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((forecasts_dir / day.isoformat()).glob("*.json"))
            ]
            try:
                completed = job_times(documents, gh)
            except (subprocess.CalledProcessError, OSError, ValueError, KeyError) as exc:
                run.waiting.append(day)
                run.notes.append(f"{day}: GitHub job times unavailable, retried later ({exc})")
                continue
            previous = _truth(tables, day - timedelta(days=1))
            models = {}
            for document in documents:
                entry = entries.get(document["model_id"])
                effective = entry is not None and (
                    entry.has_started(day) or (dry_run and entry.status == "active")
                )
                models[document["model_id"]] = score_forecast(
                    document,
                    truth,
                    previous,
                    effective,
                    completed.get(document["model_id"]),
                    require_job_time=not dry_run,
                )
            score = {
                "schema_version": 1,
                "target_date": day.isoformat(),
                "scored_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
                **provenance(),
                "truth": truth,
                "models": models,
            }
            path = scores_dir / "daily" / f"{day}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(score, indent=1) + "\n", encoding="utf-8")
            run.scored.append(day)
            flagged = [z for z, t in truth.items() if t["cross_check_flag"]]
            if flagged:
                run.notes.append(
                    f"{day}: truth differs from ENTSO-E by > 0.01 EUR/MWh in {flagged}"
                )

    summary = build_summary(scores_dir, forecasts_dir, today)
    write_summary(scores_dir / "summary.json", summary)
    if not dry_run and run.out_root == root:
        reports.update_readme(root / "README.md", summary)
    month = _month_just_ended(today)
    report = run.out_root / settings()["paths"]["reports"] / f"{month}.md"
    if summary["n_days"] and not report.exists() and _has_scores_in(scores_dir, month):
        unsettled = _unsettled(reports.delivery_days(month, phase.launch_day()), scores_dir, today)
        if unsettled:  # written once, so it waits for days that may still be scored
            run.notes.append(f"monthly report {month} waits for {', '.join(map(str, unsettled))}")
            return run
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(
            reports.monthly_report(month, scores_dir, forecasts_dir), encoding="utf-8"
        )
        run.notes.append(f"monthly report {month} written")
    return run


# --- Summaries --------------------------------------------------------------


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(frame.replace({np.nan: None}).to_json(orient="records"))


def dm_tests(rows: pd.DataFrame) -> list[dict[str, Any]]:
    """Uncorrected DM tests of every model against the references, per zone and for all zones.

    Descriptive only: about 60 tests without a correction for their number. The
    pre-registered hypotheses are in ``spf.eval.hypotheses``. The caller checks
    that the phase allows tests.
    """
    daily = rows.pivot_table(index=["zone", "target_day"], columns="model_id", values="mae")
    all_zones = rows.groupby(["model_id", "target_day"])["mae"].agg(["mean", "count"]).reset_index()
    all_zones = all_zones[all_zones["count"] == 4].pivot(
        index="target_day", columns="model_id", values="mean"
    )
    results = []
    for zone, table in [
        *((z, daily.xs(z)) for z in daily.index.get_level_values(0).unique()),
        ("all", all_zones),
    ]:
        for reference in DM_REFERENCES:
            if reference not in table:
                continue
            for model_id in table.columns:
                if model_id == reference:
                    continue
                common = table[[model_id, reference]].dropna()
                if len(common) < dm_test.MIN_COMMON_DAYS:
                    continue
                result = dm_test.dm_test((common[model_id] - common[reference]).to_numpy())
                results.append(
                    {"model_id": model_id, "versus": reference, "zone": zone, **result.__dict__}
                )
    return results


def write_summary(path: Path, summary: dict[str, Any]) -> bool:
    """Write the summary unless only its timestamp would change; whether it was written.

    An unchanged file means no commit and no new deployment of the dashboard.
    """
    new = json.loads(json.dumps(summary, default=str))
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old | {"generated_at_utc": None} == new | {"generated_at_utc": None}:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(new, indent=1) + "\n", encoding="utf-8")
    return True


def checkpoint_tests(
    rows: pd.DataFrame, launch: date, scores_dir: Path, forecasts_dir: Path, today: date
) -> list[dict[str, Any]]:
    """The test results of the checkpoints that apply now (PREREGISTRATION.md, amendment 6).

    Each checkpoint has a fixed range of delivery days, for H1 to H7 and for the
    descriptive tests alike. Later days never enter it, so every run gives the
    same numbers. It waits while a day in its range may still be scored late.
    """
    now, _ = phase.current(rows, launch)
    calibrated = hypotheses.calibrated_days(forecasts_dir)
    results = []
    for checkpoint in now.checkpoints:
        last = hypotheses.cutoff(rows, launch, checkpoint)
        waiting = _unsettled(days_between(launch, last), scores_dir, today)
        if waiting:
            results.append({"checkpoint": str(checkpoint), "waiting_for": list(map(str, waiting))})
            continue
        results.append(
            hypotheses.evaluate(rows, launch, calibrated, checkpoint)
            | {"descriptive_tests": dm_tests(rows[rows["target_day"] <= last])}
        )
    return results


def build_summary(scores_dir: Path, forecasts_dir: Path, today: date) -> dict[str, Any]:
    """Averages for every model and, only when the phase allows them, tests."""
    rows = reports.official_rows(scores_dir)
    if rows.empty:
        return {"generated_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}", "n_days": 0}
    first, last = rows["target_day"].min(), rows["target_day"].max()
    months = sorted({f"{d:%Y-%m}" for d in rows["target_day"]})
    launch = phase.launch_day() or first
    now, day = phase.current(rows, launch)
    summary = {
        "generated_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "first_scored_day": first.isoformat(),
        "last_scored_day": last.isoformat(),
        "n_days": int(rows["target_day"].nunique()),
        "day_number": day,  # of the last scored day
        "phase": str(now),
        "phase_note": phase.describe(now, day),
        "since_launch": _records(metrics.summarize(rows)),
        "last_30_days": _records(metrics.summarize(rows, last - timedelta(days=29), last)),
        "by_month": {
            month: _records(
                metrics.summarize(
                    rows[rows["target_day"].map(lambda d, m=month: f"{d:%Y-%m}" == m)]
                )
            )
            for month in months
        },
    }
    if now.tests_allowed:
        summary["tests"] = checkpoint_tests(rows, launch, scores_dir, forecasts_dir, today)
        summary["descriptive_tests_note"] = (
            "Descriptive only: one-sided Diebold-Mariano tests (multivariate L1), not corrected "
            "for their number. Only the hypotheses H1 to H5 are inferential."
        )
    return summary


def _month_just_ended(today: date) -> str:
    return f"{today.replace(day=1) - timedelta(days=1):%Y-%m}"


def _unsettled(days: Iterable[date], scores_dir: Path, today: date) -> list[date]:
    """Those of ``days`` without a score that a later run may still score."""
    return [
        day
        for day in days
        if not (scores_dir / "daily" / f"{day}.json").exists()
        and day >= today - timedelta(days=LOOKBACK_DAYS)
    ]


def _has_scores_in(scores_dir: Path, month: str) -> bool:
    return any((scores_dir / "daily").glob(f"{month}-*.json"))
