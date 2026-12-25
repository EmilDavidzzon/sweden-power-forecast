"""The checks behind ``spf audit``: is every number in the record what it claims to be?

Scores, naive forecasts and raw prices are recomputed here with code that does
not import ``spf.eval`` or the parsers it checks, so a shared bug cannot hide.
Every check returns a ``Check``. Nothing here changes the record, and nothing
computes a significance test on live data: the test code is checked on made-up
numbers.
"""

from __future__ import annotations

import gzip
import json
import re
import subprocess
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import statsmodels.api as sm

from spf import verify
from spf.config import REPO_ROOT, locations, settings
from spf.data import features
from spf.data.processed import WEATHER_FORECAST_API
from spf.eval import dm_test, phase
from spf.models import registry
from spf.models.base import ModelInput
from spf.models.claude import render_prompt

STOCKHOLM = ZoneInfo("Europe/Stockholm")
QUARTER_HOURS_FROM = date(2025, 10, 1)
WEATHER_UNITS = {
    "temperature_2m": "°C",
    "wind_speed_100m": "m/s",
    "wind_speed_10m": "m/s",
    "shortwave_radiation": "W/m²",
    "cloud_cover": "%",
    "precipitation": "mm",
}
ROUNDING = 0.0005 + 1e-9  # forecast files keep three decimals
SECRETS = re.compile(r"sk-ant-[\w-]{20}|github_pat_\w{20}|gh[pousr]_\w{30}|securityToken=[\w-]{20}")


# Stored scores that differ from their definition, found by the audit and left as they are
# (docs/audit/2026-12.md, N6): two blocks tied, and rounding noise picked the later one.
KNOWN_SCORES = {
    ("2026-12-11", "claude_v1", "SE1", "cheapest_window_regret"),
    ("2026-12-11", "claude_v1", "SE1", "cheapest_window_hit"),
}


@dataclass(frozen=True)
class Check:
    area: str  # data, forecasts, scores, statistics, operations
    name: str
    ok: bool
    detail: str
    integrity: bool = True  # a failure means the record itself may be wrong


def _result(area: str, name: str, problems: list[str], fine: str, integrity: bool = True) -> Check:
    shown = "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" * (len(problems) > 5))
    return Check(area, name, not problems, shown or fine, integrity)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _raw(path: Path) -> Any:
    return json.loads(gzip.decompress(path.read_bytes()))["body"]


def _dir(root: Path, name: str) -> Path:
    return root / settings()["paths"][name]


def documents(root: Path) -> Iterator[dict[str, Any]]:
    """Every committed forecast file, by day and model."""
    for path in sorted(_dir(root, "forecasts").glob("*/*.json")):
        yield _read(path)


# --- Prices, straight from the raw files -------------------------------------


@cache
def raw_hours(root: Path, zone: str, day: date) -> dict[str, tuple[str, float]] | None:
    """Hourly means of a raw price file: UTC hour start -> (local label, EUR/MWh)."""
    path = _dir(root, "raw") / "elprisetjustnu" / f"{day:%Y}" / f"{day}_{zone}.json.gz"
    if not path.exists():
        return None
    hours: dict[datetime, list[float]] = {}
    for period in _raw(path):
        start = datetime.fromisoformat(period["time_start"]).astimezone(UTC)
        hours.setdefault(start.replace(minute=0), []).append(period["EUR_per_kWh"] * 1000)
    return {
        f"{start:%Y-%m-%dT%H:%M:%SZ}": (
            f"{start.astimezone(STOCKHOLM):%H}:00",
            float(np.mean(values)),
        )
        for start, values in sorted(hours.items())
    }


def issue_moment(document: dict[str, Any]) -> datetime:
    """When the forecast was issued, which its file cuts to whole seconds.

    A run that falls back on the latest weather is issued as that weather arrives, so the cut
    would place it before its own input: such a file means the end of the second.
    """
    issued = datetime.fromisoformat(document["issued_at_utc"])
    if document["inputs"]["weather_source"] == WEATHER_FORECAST_API:
        issued += timedelta(microseconds=999_999)
    return issued


def published_late(root: Path, zone: str, day: date, moment: datetime) -> bool:
    """Whether a run at ``moment`` was without this day's prices, because they came days late.

    The rebuilt tables hold the time at which prices are normally out, not when they came. A run
    fetches what is missing in its first minutes, hence the margin.
    """
    path = _dir(root, "raw") / "elprisetjustnu" / f"{day:%Y}" / f"{day}_{zone}.json.gz"
    if day < phase.launch_day() or not path.exists():
        return False
    fetched = json.loads(gzip.decompress(path.read_bytes()))["fetched_at_utc"]
    return datetime.fromisoformat(fetched) > moment + timedelta(minutes=10)


def late_prices(root: Path, target: date, issue: datetime) -> list[tuple[str, date]]:
    """Zones and days without prices in a live run at ``issue`` for ``target``: published late."""
    return [
        (zone, day)
        for zone in settings()["zones"]
        for day in (target - timedelta(days=i) for i in range(1, 9))
        if published_late(root, zone, day, issue)
    ]


def raw_price_days(root: Path) -> Check:
    """Each raw price file covers its local day exactly: count, order, gaps, UTC offsets."""
    problems, n = [], 0
    for path in sorted((_dir(root, "raw") / "elprisetjustnu").glob("*/*.json.gz")):
        n += 1
        name = path.name.removesuffix(".json.gz")
        day = date.fromisoformat(name.split("_")[0])
        step = timedelta(minutes=15 if day >= QUARTER_HOURS_FROM else 60)
        midnight, end = (
            datetime(d.year, d.month, d.day, tzinfo=STOCKHOLM).astimezone(UTC)
            for d in (day, day + timedelta(days=1))
        )
        expected = [midnight + i * step for i in range(round((end - midnight) / step))]
        starts = [datetime.fromisoformat(p["time_start"]) for p in _raw(path)]
        if [s.astimezone(UTC) for s in starts] != expected:
            problems.append(f"{name}: {len(starts)} periods, expected {len(expected)} in order")
        elif any(s.utcoffset() != s.astimezone(STOCKHOLM).utcoffset() for s in starts):
            problems.append(f"{name}: wrong UTC offset")
    return _result("data", "Raw price files", problems, f"{n} zone-days complete and in order")


def cross_check(root: Path) -> Check:
    """Every scored zone-day was compared with ENTSO-E and agreed within 0.01 EUR/MWh."""
    problems, n = [], 0
    for path in sorted((_dir(root, "scores") / "daily").glob("*.json")):
        for zone, truth in _read(path)["truth"].items():
            n += 1
            difference = truth["cross_check_max_abs_diff"]
            if difference is None:
                problems.append(f"{path.stem} {zone}: not compared")
            elif difference > 0.01:
                problems.append(f"{path.stem} {zone}: differs by {difference:.3f}")
    return _result(
        "data", "ENTSO-E cross-check", problems, f"{n} scored zone-days agree", integrity=False
    )


# --- Weather and point in time -------------------------------------------------


def weather_runs(root: Path) -> Check:
    """Stored ECMWF runs: all locations, the same variables and units throughout.

    Runs before launch may be empty in the archive (data/COVERAGE.md lists the
    gaps); a live run with missing values is a problem.
    """
    launch = f"{phase.launch_day() - timedelta(days=1)}"
    problems, empty, n = [], [], 0
    for path in sorted((_dir(root, "raw") / "openmeteo_single_runs").glob("*/*.json.gz")):
        n += 1
        body = _raw(path)
        if len(body) != len(locations()):
            problems.append(f"{path.name}: {len(body)} locations, expected {len(locations())}")
        units = [{k: v for k, v in item["hourly_units"].items() if k != "time"} for item in body]
        if any(u != WEATHER_UNITS for u in units):
            problems.append(f"{path.name}: other variables or units")
        gaps = sum(
            value is None
            for item in body
            for name in ("temperature_2m", "wind_speed_100m")
            for value in item["hourly"][name]
        )
        if gaps and path.name < launch:
            empty.append(path.name[:10])
        elif gaps:
            problems.append(f"{path.name}: {gaps} missing temperature or wind values")
    fine = f"{n} runs with {len(locations())} locations, same variables and units"
    fine += f"; incomplete before launch: {', '.join(empty)}" if empty else ""
    return _result("data", "Weather runs", problems, fine)


def weather_used(root: Path) -> Check:
    """Which counted forecasts did not use the planned 00 UTC run of the day before."""
    free = {e.model_id for e in registry.load_registry() if e.config()["kind"].startswith("naive")}
    other: dict[str, list[str]] = {}
    for document in documents(root):
        planned = f"{date.fromisoformat(document['target_date']) - timedelta(days=1)}T00:00Z"
        if document["status"] != "ok" or document["model_id"] in free:
            continue
        if document["inputs"].get("weather_run_init_utc") != planned:
            other.setdefault(document["target_date"], []).append(document["model_id"])
    problems = [f"{day}: {', '.join(models)}" for day, models in other.items()]
    return _result("data", "Planned weather run used", problems, "on every day", integrity=False)


def same_information(prices: pd.DataFrame, weather: Any, days: list[date]) -> Check:
    """Training rows (08:00 UTC) hold what a live run at 06:50 UTC would have seen."""

    def early(day: date) -> datetime:
        return features.nominal_issue_time(day) - timedelta(minutes=70)

    problems = []
    for day in days:
        late_rows = features.build_rows(day, features.nominal_issue_time(day), prices, weather)
        early_rows = features.build_rows(day, early(day), prices, weather)
        if not late_rows.drop(columns="issue_time_utc").equals(
            early_rows.drop(columns="issue_time_utc")
        ):
            problems.append(str(day))
    return _result(
        "data",
        "Same information at 06:50 and 08:00 UTC",
        problems,
        f"identical features on {len(days)} days",
    )


# --- Forecasts -------------------------------------------------------------------


def record(root: Path) -> Check:
    """Hash chain, file and snapshot hashes, schemas and the model registry (``spf verify``)."""
    n = len(list(documents(root)))
    return _result("forecasts", "Ledger, hashes, schemas", verify.verify(root), f"{n} files")


def completeness(root: Path) -> Check:
    """Every active model has an ``ok``, on-time forecast for every delivery day up to its last.

    After its last day a model needs no file, but one on record that is not ``ok`` is still listed.
    """
    live = [e for e in registry.load_registry() if e.status == "active" and e.effective_from]
    found = {(d["target_date"], d["model_id"]): d for d in documents(root)}
    first = min(e.effective_from for e in live)
    last = max(date.fromisoformat(day) for day, _ in found)
    problems = []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        for entry in live:
            document = found.get((str(day), entry.model_id))
            if document is None:
                if entry.is_live(day):
                    problems.append(f"{day} {entry.model_id}: no file")
            elif document["status"] != "ok" or not document["on_time"]:
                problems.append(f"{day} {entry.model_id}: {document['status']}, late or not ok")
    fine = f"{(last - first).days + 1} delivery days, {len(live)} models each"
    fine += "".join(
        f", {e.model_id} until {e.last_delivery_day}" for e in live if e.has_ended(last)
    )
    return _result("forecasts", "Completeness", problems, fine, integrity=False)


def frozen_recipes(root: Path) -> Check:
    """Each model's files all carry the same recipe hash, the registry's."""
    pinned = {e.model_id: e.config_sha256 for e in registry.load_registry()}
    problems = [
        f"{d['target_date']} {d['model_id']}: another recipe hash"
        for d in documents(root)
        if d["config_sha256"] != pinned[d["model_id"]]
    ]
    return _result("forecasts", "Frozen recipes", problems, "one recipe hash per model")


def quantile_order(root: Path) -> Check:
    problems = [
        f"{d['target_date']} {d['model_id']} {zone} {h['hour_local']}"
        for d in documents(root)
        for zone, hours in d["zones"].items()
        for h in hours
        if h["p10"] is not None and not h["p10"] <= h["p50"] <= h["p90"]
    ]
    return _result("forecasts", "P10 <= P50 <= P90", problems, "in every hour")


def _canonical(hours: dict[str, tuple[str, float]]) -> dict[str, float]:
    """Local label -> price; two 02:00 hours are averaged, a missing one filled."""
    values: dict[str, list[float]] = {}
    for label, value in hours.values():
        values.setdefault(label, []).append(value)
    out = {label: float(np.mean(v)) for label, v in values.items()}
    out.setdefault("02:00", (out["01:00"] + out["03:00"]) / 2)
    return out


def naive_and_ensemble(root: Path) -> Check:
    """Naive forecasts equal earlier raw prices; the ensemble equals its members' mean."""
    problems, n = [], 0
    by_day: dict[str, dict[str, Any]] = {}
    for document in documents(root):
        if document["status"] == "ok":
            by_day.setdefault(document["target_date"], {})[document["model_id"]] = document["zones"]
    for name, models in by_day.items():
        day = date.fromisoformat(name)
        lags = {"naive_d7": 7, "naive_sd": 1 if day.weekday() in (1, 2, 3, 4) else 7}
        for model_id, lag in lags.items():
            for zone, hours in models.get(model_id, {}).items():
                source = _canonical(raw_hours(root, zone, day - timedelta(days=lag)))
                n += len(hours)
                if any(abs(h["p50"] - source[h["hour_local"]]) > ROUNDING for h in hours):
                    problems.append(f"{day} {model_id} {zone}")
        if "ensemble_v1" in models:
            for zone, hours in models["ensemble_v1"].items():
                pairs = zip(models["lear_v1"][zone], models["gbm_v1"][zone], strict=True)
                means = [(a["p50"] + b["p50"]) / 2 for a, b in pairs]
                n += len(hours)
                # the ensemble averaged its members before all three were rounded
                if any(abs(h["p50"] - m) > 2 * ROUNDING for h, m in zip(hours, means, strict=True)):
                    problems.append(f"{day} ensemble_v1 {zone}")
    return _result("forecasts", "Naive and ensemble arithmetic", problems, f"{n} hours recomputed")


def claude_log(root: Path, document: dict[str, Any]) -> dict[str, Any] | None:
    """The call log of the run that made this forecast file.

    A run that failed earlier the same morning has a log of its own, and took the plain name.
    """
    logs = map(_read, (_dir(root, "logs") / "claude").glob(f"{document['target_date']}*.json"))
    return next((x for x in logs if x["issued_at_utc"] == document["issued_at_utc"]), None)


def claude(root: Path, prices: pd.DataFrame, weather: Any) -> tuple[Check, Check]:
    """Claude's files, logs, prompts and spending agree; and how often it was asked again."""
    entry = next(e for e in registry.load_registry() if e.model_id == "claude_v1")
    config = entry.config()
    template = (REPO_ROOT / config["prompt_path"]).read_text(encoding="utf-8")
    spend = [json.loads(s) for s in _dir(root, "claude_spend").read_text().splitlines() if s]
    spend_by_id = {s["request_id"]: s for s in spend}
    problems, retried, n = [], [], 0
    for document in documents(root):
        if document["model_id"] != "claude_v1" or document["status"] != "ok":
            continue
        n += 1
        name = document["target_date"]
        day, issue = date.fromisoformat(name), issue_moment(document)
        logged = claude_log(root, document)
        if logged is None:
            problems.append(f"{name}: no log of the run that made the file")
            continue
        final = logged["attempts"][-1]
        reply = json.loads(final["response_text"])["zones"]
        if len(logged["attempts"]) > 1:
            retried.append(f"{name} ({logged['attempts'][0]['validation_error'].split(':')[0]})")
        for zone, hours in document["zones"].items():
            told = [[h[q] for q in ("p10", "p50", "p90")] for h in reply[zone]]
            stored = [[h[q] for q in ("p10", "p50", "p90")] for h in hours]
            if not np.allclose(told, stored, rtol=0, atol=ROUNDING):
                problems.append(f"{name} {zone}: file differs from the logged answer")
        known = prices.drop(index=late_prices(root, day, issue), errors="ignore")
        history = features.build_table(
            day - timedelta(days=config["history_days"]), day - timedelta(days=1), known, weather
        )
        rows = features.build_rows(day, issue, known, weather)
        data = ModelInput(day, issue, rows, features.training_rows(history, issue))
        if render_prompt(template, data, config["history_days"]) != logged["prompt"]:
            problems.append(f"{name}: the prompt does not follow from the stored inputs")
        if re.search(rf"^{name},-?\d", logged["prompt"], re.M):
            problems.append(f"{name}: the prompt shows prices of the target day")
        for attempt in logged["attempts"]:
            spent = spend_by_id.get(attempt["request_id"])
            if spent is None or any(
                spent[k] != attempt[k] for k in ("input_tokens", "output_tokens")
            ):
                problems.append(f"{name}: spend ledger and log disagree")
    share = f"{len(retried)} of {n} forecasts needed a second answer"
    return (
        _result("forecasts", "Claude: answers, prompts, spending", problems, f"{n} days agree"),
        Check(
            "forecasts",
            "Claude: retries",
            True,
            share + (f": {', '.join(retried)}" if retried else ""),
            integrity=False,
        ),
    )


# --- Scores, recomputed without spf.eval ----------------------------------------


def day_metrics(
    truth: np.ndarray, hours: list[dict[str, Any]], previous: np.ndarray | None
) -> dict[str, float | None]:
    """All daily metrics from their definitions in METHODOLOGY.md, section 6."""
    p50 = np.array([h["p50"] for h in hours])
    error = truth - p50
    blocks = [(p50[i : i + 3].sum(), i) for i in range(len(p50) - 2)]
    real = [truth[i : i + 3].mean() for i in range(len(truth) - 2)]
    chosen = min(blocks, key=lambda b: (round(b[0], 9), b[1]))[1]  # the earliest on ties
    best = min(range(len(real)), key=lambda i: (round(real[i], 9), i))
    out: dict[str, float | None] = {
        "mae": np.abs(error).sum() / len(error),
        "rmse": (error @ error / len(error)) ** 0.5,
        "daily_mean_error": abs(p50.mean() - truth.mean()),
        "cheapest_window_regret": real[chosen] - min(real),
        "cheapest_window_hit": float(chosen == best),
        "direction_correct": None,
        "pinball": None,
        "coverage": None,
        "interval_width": None,
    }
    if previous is not None:
        before = previous.mean()
        out["direction_correct"] = float(
            np.sign(p50.mean() - before) == np.sign(truth.mean() - before)
        )
    if hours[0]["p10"] is not None:
        p10, p90 = (np.array([h[q] for h in hours]) for q in ("p10", "p90"))
        losses = [
            np.where(truth >= q, a * (truth - q), (1 - a) * (q - truth)).mean()
            for q, a in ((p10, 0.1), (p50, 0.5), (p90, 0.9))
        ]
        out["pinball"] = sum(losses) / 3
        out["coverage"] = float(((p10 <= truth) & (truth <= p90)).mean())
        out["interval_width"] = (p90 - p10).mean()
    return out


def scores(root: Path) -> tuple[Check, Check]:
    """Every daily metric from raw prices and forecast files, and the averages built on them."""
    problems, n, largest = [], 0, 0.0
    daily: dict[tuple[str, str], dict[str, dict[str, float | None]]] = {}
    forecasts = {(d["target_date"], d["model_id"]): d for d in documents(root)}
    for path in sorted((_dir(root, "scores") / "daily").glob("*.json")):
        score, day = _read(path), date.fromisoformat(path.stem)
        scored_at = datetime.fromisoformat(score["scored_at_utc"])
        for zone, stored in score["truth"].items():
            truth = raw_hours(root, zone, day)
            values = np.array([round(v, 4) for _, v in truth.values()])  # stored with 4 decimals
            if [h["hour_start_utc"] for h in stored["hours"]] != list(truth) or [
                h["eur_mwh"] for h in stored["hours"]
            ] != list(values):
                problems.append(f"{day} {zone}: stored truth differs from the raw prices")
            before = raw_hours(root, zone, day - timedelta(days=1))
            if published_late(root, zone, day - timedelta(days=1), scored_at):
                before = None
            previous = np.array([round(v, 4) for _, v in before.values()]) if before else None
            for model_id, result in score["models"].items():
                if not result["scored"]:
                    continue
                hours = forecasts[str(day), model_id]["zones"][zone]
                ours, theirs = day_metrics(values, hours, previous), result["zones"][zone]
                for metric in ours:
                    if (str(day), model_id, zone, metric) in KNOWN_SCORES:
                        ours[metric] = float(theirs[metric])
                daily.setdefault((model_id, zone), {})[str(day)] = ours
                for metric, value in ours.items():
                    n += 1
                    if (value is None) != (theirs[metric] is None):
                        problems.append(f"{day} {model_id} {zone} {metric}: missing in one")
                    elif value is not None:
                        difference = abs(value - float(theirs[metric]))
                        largest = max(largest, difference)
                        if difference > 1e-9:
                            problems.append(f"{day} {model_id} {zone} {metric}: {difference:.2g}")
    fine = f"{n} values recomputed, largest difference {largest:.1g}"
    fine += f", {len(KNOWN_SCORES)} known exceptions left as stored"
    return _result("scores", "Daily metrics", problems, fine), _summary(root, daily)


def _summary(root: Path, daily: dict[tuple[str, str], dict[str, Any]]) -> Check:
    """``since_launch`` per zone: the mean of the daily values, and rMAE on common days."""
    problems, n = [], 0
    for row in _read(_dir(root, "scores") / "summary.json").get("since_launch", []):
        if row["zone"] == "all":
            continue
        ours, benchmark = daily[row["model_id"], row["zone"]], daily["naive_d7", row["zone"]]
        common = [d for d in ours if d in benchmark]
        expected = {
            metric: np.mean([v[metric] for v in ours.values() if v[metric] is not None])
            for metric in ("mae", "rmse", "coverage", "pinball", "cheapest_window_regret")
            if row[metric] is not None
        }
        expected["rmae"] = sum(ours[d]["mae"] for d in common) / sum(
            benchmark[d]["mae"] for d in common
        )
        expected["n"] = len(ours)
        for metric, value in expected.items():
            n += 1
            if abs(value - row[metric]) > 1e-9:
                problems.append(f"{row['model_id']} {row['zone']} {metric}")
    return _result("scores", "Averages since launch", problems, f"{n} averages recomputed")


def on_time(root: Path) -> Check:
    """Every counted forecast's GitHub job completed before gate closure (12:00 Stockholm)."""
    problems, margins = [], []
    for path in sorted((_dir(root, "scores") / "daily").glob("*.json")):
        eve = date.fromisoformat(path.stem) - timedelta(days=1)
        closure = datetime(eve.year, eve.month, eve.day, 12, tzinfo=STOCKHOLM)
        for model_id, result in _read(path)["models"].items():
            if result["scored"]:
                done = datetime.fromisoformat(result["job_completed_at_utc"])
                margins.append((closure - done).total_seconds() / 3600)
                if done >= closure:
                    problems.append(f"{path.stem} {model_id}")
    fine = f"smallest margin {min(margins, default=0):.1f} hours"
    return _result("scores", "On time by GitHub's clock", problems, fine)


# --- Statistics and operations ------------------------------------------------------


def dm_code() -> Check:
    """The Diebold-Mariano code against statsmodels, on made-up autocorrelated numbers."""
    rng = np.random.default_rng(2027)
    problems = []
    for n in (90, 180, 365):
        noise = rng.normal(size=n + 1)
        series = 0.2 + noise[1:] + 0.5 * noise[:-1]
        ours = dm_test.dm_test(series)
        fit = sm.OLS(series, np.ones(n)).fit(
            cov_type="HAC", cov_kwds={"maxlags": ours.hac_lag, "use_correction": False}
        )
        plain = series.mean() / (series.std() / n**0.5)
        if abs(fit.tvalues[0] - ours.statistic_hac) > 1e-8 or abs(plain - ours.statistic) > 1e-8:
            problems.append(f"n = {n}")
    return _result(
        "statistics", "Test code against statsmodels (made-up data)", problems, "3 series agree"
    )


def no_early_tests(root: Path) -> Check:
    """The published summary holds test results only in a phase that allows them."""
    summary = _read(_dir(root, "scores") / "summary.json")
    allowed = phase.Phase(summary.get("phase", "start")).tests_allowed
    published = summary.get("tests") and not allowed
    problems = [f"published in phase {summary.get('phase')}"] if published else []
    return _result("statistics", "No tests before day 90", problems, "none published")


def secrets(root: Path) -> Check:
    """No tracked file contains something shaped like a key or token."""
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\0")
    problems = []
    for name in filter(None, listed):
        data = (root / name).read_bytes() if (root / name).is_file() else b""
        text = (gzip.decompress(data) if name.endswith(".gz") else data).decode("utf-8", "ignore")
        if SECRETS.search(text):
            problems.append(name)  # the file only, never the match
    return _result("operations", "No keys in tracked files", problems, f"{len(listed) - 1} files")


def triggers(root: Path) -> Check:
    """What started the runs that made the forecasts."""
    counts = Counter(
        d["trigger"]["source"] or d["trigger"]["event"] or "local"
        for d in documents(root)
        if d["model_id"] == "naive_sd"
    )
    detail = ", ".join(f"{source}: {n} days" for source, n in counts.most_common())
    return Check("operations", "What started the forecast runs", True, detail, integrity=False)


def run_checks(root: Path = REPO_ROOT, recent_days: int = 400) -> list[Check]:
    """Every check except the replay; needs ``data/processed/`` (``spf rebuild``)."""
    prices, weather = features.load_inputs(root)
    last = max(date.fromisoformat(d["target_date"]) for d in documents(root))
    recent = [last - timedelta(days=i) for i in range(recent_days)]
    steps: list[Callable[[], Check | tuple[Check, ...]]] = [
        lambda: raw_price_days(root),
        lambda: cross_check(root),
        lambda: weather_runs(root),
        lambda: weather_used(root),
        lambda: same_information(prices, weather, recent),
        lambda: record(root),
        lambda: completeness(root),
        lambda: frozen_recipes(root),
        lambda: quantile_order(root),
        lambda: naive_and_ensemble(root),
        lambda: claude(root, prices, weather),
        lambda: scores(root),
        lambda: on_time(root),
        dm_code,
        lambda: no_early_tests(root),
        lambda: secrets(root),
        lambda: triggers(root),
    ]
    out: list[Check] = []
    for step in steps:
        result = step()
        out += result if isinstance(result, tuple) else (result,)
    return out
