"""Calibration seed for conformal GBM intervals. Prepared for STOP 3, NOT enabled.

If conformal calibration (``spf.models.conformal``) joins the GBM recipe, its
56-day window would be empty at launch. This option fills it: regenerate the 56
delivery days before launch with exactly the live recipe (daily refit, the live
issue time of the first scheduled attempt, point-in-time assertions on) and use
those forecasts as calibration input until live forecasts replace them day by day.

Seed files live in ``backtest/cqr_seed/{T}/{model_id}.json``. They are labelled,
never scored, never in the ledger and never shown as results (hard rule 6): they
are calibration input, like training data.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, settings
from spf.data import features
from spf.models import registry
from spf.pipeline import backtest

log = logging.getLogger(__name__)

SEED_DIR = Path("backtest") / "cqr_seed"
WINDOW_DAYS = 56
PURPOSE = "cqr_seed: pre-launch calibration input for conformal intervals; never scored"


def seed_issue_time(target_day: date) -> datetime:
    """The live issue time: the first scheduled forecast attempt on the day before delivery.

    Read from the first cron line of ``schedule.forecast`` in settings.yaml,
    which a test keeps equal to forecast.yml's schedule.
    """
    minute, hour, *_ = settings()["schedule"]["forecast"][0].split()
    return datetime.combine(target_day - timedelta(days=1), time(int(hour), int(minute)), UTC)


def seed_document(entry: registry.RegistryEntry, target_day: date, forecast) -> dict[str, Any]:
    hours = timeutil.delivery_hours(target_day)
    zones_out = {}
    for zone, zone_forecast in forecast.items():
        local = {
            name: timeutil.from_canonical(target_day, list(getattr(zone_forecast, name)))
            for name in ("p10", "p50", "p90")
        }
        zones_out[zone] = [
            {
                "hour_start_utc": f"{hour.start_utc:%Y-%m-%dT%H:%M:%SZ}",
                "hour_local": hour.hour_local,
                **{name: round(local[name][i], 3) for name in ("p10", "p50", "p90")},
            }
            for i, hour in enumerate(hours)
        ]
    return {
        "purpose": PURPOSE,
        "never_scored": True,
        "model_id": entry.model_id,
        "target_date": target_day.isoformat(),
        "issued_at_utc": f"{seed_issue_time(target_day):%Y-%m-%dT%H:%M:%SZ}",
        "config_sha256": entry.config_sha256,
        "unit": "EUR/MWh",
        "zones": zones_out,
    }


def generate(
    launch: date,
    model_ids: tuple[str, ...] = ("gbm_v1", "gbm_adaptive_v1"),
    root: Path = REPO_ROOT,
    history_start: date = date(2024, 3, 15),
) -> list[Path]:
    """Write the seed forecasts for the ``WINDOW_DAYS`` delivery days before ``launch``."""
    prices, weather = features.load_inputs(root)
    table = features.build_table(history_start, launch - timedelta(days=1), prices, weather)
    entries = [e for e in registry.load_registry() if e.model_id in model_ids]
    written = []
    for offset in range(WINDOW_DAYS, 0, -1):
        target = launch - timedelta(days=offset)
        # the backtest's day function: point-in-time features, daily refit, failure isolation
        day = backtest.forecast_day(
            target, seed_issue_time(target), entries, prices, weather, table, root
        )
        for entry in entries:
            if day.statuses[entry.model_id] != "ok":
                log.warning(
                    "cqr seed %s %s: %s", target, entry.model_id, day.errors.get(entry.model_id)
                )
                continue
            path = root / SEED_DIR / target.isoformat() / f"{entry.model_id}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            document = seed_document(entry, target, day.forecasts[entry.model_id])
            path.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
            written.append(path)
        log.info("cqr seed %s: %s", target, day.statuses)
    return written


def _rows(document: dict[str, Any], truth: dict[str, list[float]] | None) -> list[dict[str, Any]]:
    rows = []
    for zone, hours in document["zones"].items():
        values = truth.get(zone) if truth else None
        for i, hour in enumerate(hours):
            rows.append(
                {
                    "zone": zone,
                    "target_day": date.fromisoformat(document["target_date"]),
                    "hour": i,
                    "p10": hour["p10"],
                    "p50": hour["p50"],
                    "p90": hour["p90"],
                    "y": values[i] if values and i < len(values) else None,
                }
            )
    return rows


def calibration_history(
    model_id: str,
    target_day: date,
    launch: date,
    truth: pd.DataFrame,
    root: Path = REPO_ROOT,
) -> pd.DataFrame:
    """The calibration window for ``target_day``: seeds before launch, live forecasts after.

    ``truth`` is ``features.daily_prices``-shaped hourly truth with
    ``available_at_utc``; only truth public at the target day's issue time is
    kept (point-in-time). Live forecasts count only if on time and ``ok``.
    """
    issue = seed_issue_time(target_day)
    rows = []
    for offset in range(WINDOW_DAYS, 0, -1):
        day = target_day - timedelta(days=offset)
        if day < launch:
            path = root / SEED_DIR / day.isoformat() / f"{model_id}.json"
        else:
            path = root / settings()["paths"]["forecasts"] / day.isoformat() / f"{model_id}.json"
        if not path.exists():
            continue
        document = json.loads(path.read_text(encoding="utf-8"))
        if day >= launch and (document.get("status") != "ok" or not document.get("on_time")):
            continue
        day_truth = truth[
            (truth["delivery_day"] == day) & (truth["available_at_utc"] <= pd.Timestamp(issue))
        ]
        values = {
            zone: group.sort_values("hour_start_utc")["eur_mwh"].tolist()
            for zone, group in day_truth.groupby("zone")
        }
        for row in _rows(document, values):
            row["source"] = "seed" if day < launch else "live"
            rows.append(row)
    return pd.DataFrame(rows)
