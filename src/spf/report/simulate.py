"""A made-up live record, to see the report in phases that have not come yet.

``write_record`` fills a directory with the same files the pipeline writes:
forecasts, daily scores, Claude's call logs and the ledger. Prices, forecasts
and errors are random numbers with a fixed seed. Nothing here is a result, and
the report marks every page made from it as simulated.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from spf import ledger, timeutil
from spf.config import settings
from spf.eval import metrics, phase
from spf.models.conformal import ConformalSettings, adjustment, conformity_scores, widen
from spf.report.names import INTERVAL_MODELS, MODELS, ZONES

# Delivery days that give each phase. One day is missing, so the primary phase needs one more.
PHASE_DAYS = {"start": 20, "descriptive": 45, "interim": 120, "primary": 200, "final": 372}
MISSING_DAY = 15  # no forecasts at all: a gap the report has to show
FAILED_CLAUDE_DAY = 18
CLAUDE_ENDS = 310  # amendment 7: the language model is retired before day 365
ERROR_SCALE = {
    "naive_d7": 45.0,
    "naive_sd": 34.0,
    "lear_v1": 22.0,
    "gbm_v1": 23.0,
    "gbm_adaptive_v1": 24.0,
    "ensemble_v1": 20.0,
    "claude_v1": 26.0,
}


def _shape(n_hours: int) -> np.ndarray:
    hours = np.arange(n_hours)
    return 12 * np.sin(2 * np.pi * (hours - 7) / 24) + 8 * np.sin(4 * np.pi * (hours - 5) / 24)


def write_record(root: Path, n_days: int, seed: int = 7) -> Path:
    """Write ``n_days`` simulated delivery days from launch into ``root``; returns ``root``."""
    rng = np.random.default_rng(seed)
    paths = settings()["paths"]
    launch = phase.launch_day()
    conformal = ConformalSettings()
    levels = {zone: 60.0 + 15 * i for i, zone in enumerate(ZONES)}
    level = dict(levels)
    history: dict[tuple[str, str], list[np.ndarray]] = {}
    previous: dict[str, np.ndarray] | None = None
    for number in range(1, n_days + 1):
        day = launch + timedelta(days=number - 1)
        n_hours = timeutil.hours_in_day(day)
        common = rng.normal(0, 14)
        truth = {}
        for zone in ZONES:
            level[zone] = levels[zone] + 0.8 * (level[zone] - levels[zone]) + common
            spikes = rng.gamma(0.4, 9, n_hours)
            truth[zone] = level[zone] + _shape(n_hours) + spikes + rng.normal(0, 4, n_hours)
        if number != MISSING_DAY:
            _write_day(root, day, number, truth, previous, history, conformal, rng)
        previous = truth
    (root / paths["logs"]).mkdir(parents=True, exist_ok=True)
    return root


def _forecast(model_id, day_truth, rng):
    """Truth plus a daily error and an hourly error, slightly too low, as in the real models."""
    scale = ERROR_SCALE[model_id]
    daily = rng.normal(-0.15 * scale, 0.75 * scale)
    return day_truth + daily + rng.normal(0, 0.6 * scale, len(day_truth))


def _write_day(root, day: date, number, truth, previous, history, conformal, rng) -> None:
    hours = timeutil.delivery_hours(day)
    labels = [(f"{h.start_utc:%Y-%m-%dT%H:%M:%SZ}", h.hour_local) for h in hours]
    paths = settings()["paths"]
    issued = f"{day - timedelta(days=1)}T06:50:40Z"
    score = {
        "target_date": day.isoformat(),
        "truth": {
            zone: {
                "hours": [
                    {"hour_start_utc": start, "hour_local": local, "eur_mwh": round(float(y), 4)}
                    for (start, local), y in zip(labels, truth[zone], strict=True)
                ]
            }
            for zone in ZONES
        },
        "models": {},
    }
    folder = root / paths["forecasts"] / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    for model_id in MODELS:
        if model_id == "claude_v1" and number > CLAUDE_ENDS:
            continue
        failed = model_id == "claude_v1" and number == FAILED_CLAUDE_DAY
        document = {
            "model_id": model_id,
            "target_date": day.isoformat(),
            "issued_at_utc": issued,
            "on_time": True,
            "status": "failed" if failed else "ok",
            "trigger": {"source": "cf-cron"},
            "inputs": {
                "weather_source": "single_run",
                "weather_run_init_utc": f"{day - timedelta(days=1)}T00:00Z",
            },
            "zones": {},
            "calibration": {"zones": {}},
        }
        result = {"status": document["status"], "on_time": True, "scored": not failed}
        result |= {"reason": "status failed" if failed else None, "zones": {}}
        for zone in () if failed else ZONES:
            p50 = _forecast(model_id, truth[zone], rng)
            p10 = p90 = p10_raw = p90_raw = None
            if model_id in INTERVAL_MODELS:
                p10_raw, p90_raw = (
                    p50 - 28 * rng.uniform(0.8, 1.2),
                    p50 + 28 * rng.uniform(0.8, 1.2),
                )
                p10, p90 = p10_raw, p90_raw
                if model_id != "claude_v1":
                    past = history.setdefault((model_id, zone), [])
                    window = past[-conformal.window_days :]
                    q = None
                    if len(window) >= conformal.min_days:
                        q = adjustment(np.concatenate(window), conformal.alpha)
                        p10, p90 = widen(p10_raw, p50, p90_raw, q)
                    document["calibration"]["zones"][zone] = {"days": len(window), "q": q}
                    past.append(conformity_scores(p10_raw, p90_raw, truth[zone]))
            columns = {"p10": p10, "p50": p50, "p90": p90, "p10_raw": p10_raw, "p90_raw": p90_raw}
            document["zones"][zone] = [
                {"hour_start_utc": start, "hour_local": local}
                | {k: None if v is None else round(float(v[i]), 3) for k, v in columns.items()}
                for i, (start, local) in enumerate(labels)
            ]
            result["zones"][zone] = metrics.score_day(
                truth[zone], p50, p10, p90, previous[zone] if previous else None
            )
        path = folder / f"{model_id}.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        ledger.append(root / paths["ledger"], root, path, str(day), model_id, issued, True)
        score["models"][model_id] = result
        if model_id == "claude_v1":
            _write_claude_log(root / paths["logs"] / "claude" / f"{day}.json", day, number)
    daily = root / paths["scores"] / "daily" / f"{day}.json"
    daily.parent.mkdir(parents=True, exist_ok=True)
    daily.write_text(json.dumps(score), encoding="utf-8")


def _write_claude_log(path: Path, day: date, number: int) -> None:
    attempt = {"input_tokens": 9300, "output_tokens": 3000, "latency_seconds": 20.0}
    n = 2 if number % 10 == 0 else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    log = {"target_date": day.isoformat(), "attempts": [attempt] * n, "cost_usd": 0.0486 * n}
    path.write_text(json.dumps(log), encoding="utf-8")
