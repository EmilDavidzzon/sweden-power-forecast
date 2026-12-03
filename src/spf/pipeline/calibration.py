"""Live conformal calibration of the GBM intervals (option A, adopted at STOP 3).

For a model whose config has a ``conformal`` section, the morning job moves
today's P10 and P90 by the conformal quantile ``q`` of the model's own interval
misses (``spf.models.conformal``). The window is the trailing ``window_days``
delivery days before T and holds only the model's own live forecasts that are
``ok`` and on time, with their raw intervals (before calibration) and the truth
public at the issue time. Until ``min_days`` such days exist nothing is
adjusted: the warm-up, about the first 28 days after launch.

Each calibrated forecast file keeps the raw interval per hour (``p10_raw``,
``p90_raw``) and records, per zone, the days in the window and ``q`` (None
while warming up), so every adjustment can be recomputed from the repository.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from spf.config import settings, zones
from spf.models.base import ZoneForecast
from spf.models.conformal import ConformalSettings, widen, window_adjustment

WINDOW_COLUMNS = ["zone", "target_day", "p10", "p90", "y"]


@dataclass(frozen=True)
class ZoneCalibration:
    days: int  # days in the window
    q: float | None  # None while warming up


@dataclass(frozen=True)
class Calibrated:
    """A forecast after calibration, with what the file needs to show how it was made."""

    forecast: dict[str, ZoneForecast]
    raw: dict[str, ZoneForecast]
    zones: dict[str, ZoneCalibration]
    settings: ConformalSettings

    def record(self) -> dict[str, Any]:
        """The forecast file's ``calibration`` block."""
        return {
            "method": "cqr",
            "window_days": self.settings.window_days,
            "min_days": self.settings.min_days,
            "alpha": self.settings.alpha,
            "zones": {
                zone: {"days": c.days, "q": None if c.q is None else round(c.q, 3)}
                for zone, c in self.zones.items()
            },
        }


def window(
    model_id: str,
    target_day: date,
    issue_time: datetime,
    truth: pd.DataFrame,
    history_root: Path,
    conformal: ConformalSettings,
) -> pd.DataFrame:
    """The calibration window for ``target_day``: one row per hour with raw P10/P90 and truth.

    ``truth`` is the processed hourly price table (``zone``, ``hour_start_utc``,
    ``eur_mwh``, ``available_at_utc``); only prices public at ``issue_time``
    are used. Forecast files come from ``history_root``, the repository's
    official forecasts, also in a dry run.
    """
    public = truth[truth["available_at_utc"] <= pd.Timestamp(issue_time)]
    prices = {
        (zone, f"{start:%Y-%m-%dT%H:%M:%SZ}"): value
        for zone, start, value in zip(
            public["zone"], public["hour_start_utc"], public["eur_mwh"], strict=True
        )
    }
    forecasts_dir = history_root / settings()["paths"]["forecasts"]
    rows = []
    for offset in range(conformal.window_days, 0, -1):
        day = target_day - timedelta(days=offset)
        path = forecasts_dir / day.isoformat() / f"{model_id}.json"
        if not path.exists():
            continue
        document = json.loads(path.read_text(encoding="utf-8"))
        if document["status"] != "ok" or not document["on_time"]:
            continue
        for zone, hours in document["zones"].items():
            for hour in hours:
                y = prices.get((zone, hour["hour_start_utc"]))
                if y is not None:
                    rows.append([zone, day, hour["p10_raw"], hour["p90_raw"], y])
    return pd.DataFrame(rows, columns=WINDOW_COLUMNS)


def calibrate(
    model_id: str,
    config: dict[str, Any],
    forecast: dict[str, ZoneForecast],
    target_day: date,
    issue_time: datetime,
    truth: pd.DataFrame,
    history_root: Path,
) -> Calibrated:
    """Calibrate one model's forecast for ``target_day``, zone by zone."""
    conformal = ConformalSettings.from_config(config)
    history = window(model_id, target_day, issue_time, truth, history_root, conformal)
    calibrated, result = {}, {}
    for zone in zones():
        days, q = window_adjustment(history[history["zone"] == zone], conformal)
        result[zone] = ZoneCalibration(days, q)
        raw = forecast[zone]
        if q is None or raw.p10 is None or raw.p90 is None:
            calibrated[zone] = raw
            continue
        p10, p90 = widen(np.array(raw.p10), np.array(raw.p50), np.array(raw.p90), q)
        calibrated[zone] = ZoneForecast(
            p50=raw.p50, p10=tuple(map(float, p10)), p90=tuple(map(float, p90))
        )
    return Calibrated(forecast=calibrated, raw=forecast, zones=result, settings=conformal)
