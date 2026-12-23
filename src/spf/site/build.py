"""Build the dashboard's data files, ``site/data/*.json`` (SPEC.md 10.4).

- ``registry.json``: every model with its colour, line style and description;
- ``latest.json``: the newest delivery day with forecasts, and its truth once known;
- ``leaderboard.json``: since launch and last 30 days, per zone and all zones, and the phase;
- ``checkpoints.json``: the three days on which tests are computed, and their results so far;
- ``timeseries.json``: rolling 30-day MAE per model, version markers, and daily
  average prices per zone;
- ``status.json``: last runs, failures, missed days, Claude's cost this month,
  Claude's latest note, health problems, and whether this is a dry run.

Only live results are used here (hard rule 6): backtest files never appear.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from spf import health, timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.eval import hypotheses, phase, reports
from spf.models import registry
from spf.models.claude import month_spend

REPO_URL = "https://github.com/EmilDavidzzon/sweden-power-forecast"
ROLLING_DAYS = 30
MIN_ROLLING_DAYS = 7

# Colours validated with the dataviz palette checks on the paper surface #f2f4f1,
# in this legend order (adjacent pairs). Claude keeps Emil.ai's Sonnet colour;
# naive benchmarks are greys; the twin GBMs share a hue family, the adaptive one dashed.
MODEL_STYLE: dict[str, dict[str, Any]] = {
    "claude_v1": {"label": "Claude", "color": "#a26f0c", "dash": []},
    "gbm_v1": {"label": "GBM", "color": "#1f5fbf", "dash": []},
    "lear_v1": {"label": "LEAR", "color": "#9b3f8f", "dash": []},
    "gbm_adaptive_v1": {"label": "GBM adaptive", "color": "#3b8fd9", "dash": [6, 4]},
    "ensemble_v1": {"label": "Ensemble", "color": "#00866b", "dash": []},
    "naive_sd": {"label": "Naive similar day", "color": "#5b6470", "dash": []},
    "naive_d7": {"label": "Naive last week", "color": "#8a929c", "dash": []},
    "external_unagi": {"label": "Unofficial reference", "color": "#8a929c", "dash": [2, 3]},
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: Any) -> int:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def registry_data() -> list[dict[str, Any]]:
    out = []
    for entry in registry.load_registry():
        style = MODEL_STYLE.get(
            entry.model_id, {"label": entry.model_id, "color": "#8a929c", "dash": []}
        )
        out.append(
            {
                "id": entry.model_id,
                **style,
                "family": entry.family,
                "status": entry.status,
                "effective_from": entry.effective_from,
                "description": entry.description,
                "has_intervals": entry.has_intervals,
                "card": f"{REPO_URL}/blob/main/models/{entry.model_id}/README.md",
            }
        )
    order = list(MODEL_STYLE)
    return sorted(out, key=lambda m: order.index(m["id"]) if m["id"] in order else len(order))


def latest_data(root: Path) -> dict[str, Any] | None:
    """The newest delivery day with forecasts; its truth if scored."""
    paths = settings()["paths"]
    days = sorted(p.name for p in (root / paths["forecasts"]).glob("*") if p.is_dir())
    if not days:
        return None
    day = days[-1]
    models = {}
    for path in sorted((root / paths["forecasts"] / day).glob("*.json")):
        document = _read(path)
        models[document["model_id"]] = {
            "status": document["status"],
            "on_time": document["on_time"],
            "issued_at_utc": document["issued_at_utc"],
            "calibration": document.get("calibration"),  # conformal GBM intervals
            "zones": {
                zone: {key: [h[key] for h in hours] for key in ("p10", "p50", "p90")}
                for zone, hours in document["zones"].items()
            },
        }
    hours = [hour.hour_local for hour in timeutil.delivery_hours(date.fromisoformat(day))]
    score_path = root / paths["scores"] / "daily" / f"{day}.json"
    truth = None
    if score_path.exists():
        truth = {
            zone: [h["eur_mwh"] for h in t["hours"]]
            for zone, t in _read(score_path)["truth"].items()
        }
    return {"target_date": day, "hours": hours, "models": models, "truth": truth}


def leaderboard_data(root: Path) -> dict[str, Any]:
    summary_path = root / settings()["paths"]["scores"] / "summary.json"
    summary = _read(summary_path) if summary_path.exists() else {"n_days": 0}
    return {
        "n_days": summary.get("n_days", 0),
        "first_scored_day": summary.get("first_scored_day"),
        "last_scored_day": summary.get("last_scored_day"),
        "phase": summary.get("phase"),  # decided once, in the scoring job (spf.eval.phase)
        "phase_note": summary.get("phase_note"),
        "since_launch": summary.get("since_launch", []),
        "last_30_days": summary.get("last_30_days", []),
    }


def checkpoints_data(root: Path) -> dict[str, Any]:
    """The three test checkpoints (PREREGISTRATION.md, amendment 6) and the results that exist.

    Before delivery day 90 there are none, and the page only says when the first look comes.
    """
    summary_path = root / settings()["paths"]["scores"] / "summary.json"
    summary = _read(summary_path) if summary_path.exists() else {}
    launch = phase.launch_day()
    first_look = launch + timedelta(days=phase.INTERIM_DAY - 1) if launch else None
    keep = ("checkpoint", "label", "last_day", "waiting_for", "alpha", "hypotheses")
    return {
        "launch_day": launch,
        "first_look": {"day": phase.INTERIM_DAY, "date": first_look},
        "h6_range": hypotheses.H6_RANGE,
        "results": [{k: r[k] for k in keep if k in r} for r in summary.get("tests", [])],
    }


def timeseries_data(root: Path) -> dict[str, Any]:
    scores_dir = root / settings()["paths"]["scores"]
    rows = reports.official_rows(scores_dir)
    rolling: dict[str, list[list[Any]]] = {}
    if not rows.empty:
        daily = rows.groupby(["model_id", "target_day"])["mae"].agg(["mean", "count"]).reset_index()
        daily = daily[daily["count"] == len(zones())]
        for model_id, group in daily.groupby("model_id"):
            series = group.set_index("target_day")["mean"].sort_index()
            series.index = pd.to_datetime(series.index)
            window = (
                series.rolling(f"{ROLLING_DAYS}D", min_periods=MIN_ROLLING_DAYS).mean().dropna()
            )
            rolling[model_id] = [[f"{d:%Y-%m-%d}", round(v, 3)] for d, v in window.items()]
    prices: dict[str, list[list[Any]]] = {zone: [] for zone in zones()}
    for path in sorted((scores_dir / "daily").glob("*.json")):
        score = _read(path)
        for zone, truth in score["truth"].items():
            values = [h["eur_mwh"] for h in truth["hours"]]
            prices[zone].append([score["target_date"], round(sum(values) / len(values), 2)])
    markers = [
        {"model_id": e.model_id, "date": e.effective_from}
        for e in registry.load_registry()
        if e.effective_from is not None and e.version > 1
    ]
    return {"rolling_mae": rolling, "version_markers": markers, "daily_average_price": prices}


def status_data(root: Path, dry_run: bool, now: datetime) -> dict[str, Any]:
    paths = settings()["paths"]
    runs = []
    for path in sorted((root / paths["logs"] / "runs").glob("*.jsonl"))[-2:]:
        runs += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    runs = runs[-10:]
    failures = []
    for path in sorted((root / paths["forecasts"]).glob("*/*.json"))[-200:]:
        document = _read(path)
        if document["status"] != "ok":
            failures.append(
                {
                    "target_date": document["target_date"],
                    "model_id": document["model_id"],
                    "status": document["status"],
                }
            )
    entries = registry.load_registry()
    launch = min((e.effective_from for e in entries if e.effective_from), default=None)
    missed = []
    today = timeutil.local_date(now)
    if launch:
        for offset in range((today - launch).days + 1):
            day = launch + timedelta(days=offset)
            folder = root / paths["forecasts"] / day.isoformat()
            on_time = [p for p in folder.glob("*.json") if _read(p).get("on_time")]
            if not on_time:
                missed.append(day.isoformat())
    note = None
    for path in sorted((root / paths["forecasts"]).glob("*/claude_v1.json"), reverse=True):
        document = _read(path)
        if document.get("notes"):
            note = {"target_date": document["target_date"], "text": document["notes"]}
            break
    return {
        "generated_at_utc": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "dry_run": dry_run,
        "launch_date": launch,
        # Day 1 is the first official delivery day; None before it
        "day_number": (today - launch).days + 1 if launch and today >= launch else None,
        "last_runs": runs,
        "failures": failures[-30:],
        "missed_days": missed,
        "claude_cost_this_month_usd": round(
            month_spend(root / paths["claude_spend"], f"{now:%Y-%m}"), 2
        ),
        "claude_note": note,
        "health_problems": [] if dry_run else health.check(now, root),
    }


def build_site_data(
    source_root: Path = REPO_ROOT, site_dir: Path | None = None, dry_run: bool = False
) -> dict[str, int]:
    """Write ``site/data/*.json``; returns the size of each file in bytes (total must stay < 1 MB)."""
    out = (site_dir or REPO_ROOT / settings()["paths"]["site"]) / "data"
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    sizes = {
        "registry.json": _write(out / "registry.json", registry_data()),
        "latest.json": _write(out / "latest.json", latest_data(source_root)),
        "leaderboard.json": _write(out / "leaderboard.json", leaderboard_data(source_root)),
        "checkpoints.json": _write(out / "checkpoints.json", checkpoints_data(source_root)),
        "timeseries.json": _write(out / "timeseries.json", timeseries_data(source_root)),
        "status.json": _write(out / "status.json", status_data(source_root, dry_run, now)),
    }
    return sizes
