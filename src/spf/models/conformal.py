"""Conformalized quantile regression (CQR) for the GBM intervals. Prepared, NOT enabled.

Romano, Patterson and Candès (2019). For each zone and target day T:

1. Take the model's own P10/P90 forecasts and the truth for the trailing
   ``window_days`` days whose truth was public at T's issue time (point-in-time).
2. Conformity score per hour: ``E = max(P10 - y, y - P90)`` (positive when the
   truth fell outside the interval, negative when inside).
3. ``q`` = the k-th smallest score, ``k = ceil((n + 1)(1 - alpha))`` (alpha =
   0.2 for an 80% interval).
4. Calibrated interval: ``[P10 - q, P90 + q]``. P50 is unchanged. A negative
   ``q`` narrows an interval that covered too often; a clamp keeps
   P10 <= P50 <= P90.

With fewer than ``min_days`` days in the window, no adjustment is made. Whether
this becomes part of ``gbm_v1`` is decided at STOP 3, before launch; a recipe
cannot change afterwards (hard rule 4).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ConformalSettings:
    window_days: int = 56
    alpha: float = 0.2
    min_days: int = 28


def conformity_scores(p10: np.ndarray, p90: np.ndarray, truth: np.ndarray) -> np.ndarray:
    """``max(P10 - y, y - P90)`` per hour."""
    return np.maximum(np.asarray(p10) - np.asarray(truth), np.asarray(truth) - np.asarray(p90))


def adjustment(scores: np.ndarray, alpha: float) -> float:
    """The finite-sample conformal quantile: the k-th smallest score, k = ceil((n + 1)(1 - alpha))."""
    ordered = np.sort(np.asarray(scores, dtype=float))
    k = math.ceil((len(ordered) + 1) * (1 - alpha))
    return float(ordered[min(k, len(ordered)) - 1])  # k > n only for tiny windows: use the max


def widen(
    p10: np.ndarray, p50: np.ndarray, p90: np.ndarray, q: float
) -> tuple[np.ndarray, np.ndarray]:
    """Apply the adjustment and keep P10 <= P50 <= P90."""
    return np.minimum(np.asarray(p10) - q, p50), np.maximum(np.asarray(p90) + q, p50)


def calibrate(
    forecasts: pd.DataFrame, settings: ConformalSettings = ConformalSettings()
) -> pd.DataFrame:
    """Calibrated intervals for a history of one model's forecasts.

    ``forecasts`` has one row per (zone, target_day, hour) with ``p10``,
    ``p50``, ``p90``, ``y`` (truth), ``issue_time_utc`` and
    ``y_available_at_utc``. Returns it with ``p10_cal``, ``p90_cal``, the
    adjustment ``q`` and ``calibration_days`` (0 when no adjustment was made).
    """
    out = []
    for _zone, rows in forecasts.groupby("zone", sort=True):
        rows = rows.sort_values(["target_day", "hour"])
        by_day = {day: group for day, group in rows.groupby("target_day", sort=True)}
        for day, group in by_day.items():
            issue = group["issue_time_utc"].iloc[0]
            first = day - timedelta(days=settings.window_days)
            window = rows[
                (rows["target_day"] >= first)
                & (rows["target_day"] < day)
                & (rows["y_available_at_utc"] <= issue)  # point-in-time: truth public at issue
                & rows["y"].notna()
            ]
            n_days = window["target_day"].nunique()
            group = group.copy()
            if n_days >= settings.min_days:
                q = adjustment(
                    conformity_scores(window["p10"], window["p90"], window["y"]), settings.alpha
                )
                group["p10_cal"], group["p90_cal"] = widen(
                    group["p10"], group["p50"], group["p90"], q
                )
                group["q"], group["calibration_days"] = q, n_days
            else:
                group["p10_cal"], group["p90_cal"] = group["p10"], group["p90"]
                group["q"], group["calibration_days"] = np.nan, 0
            out.append(group)
    return (
        pd.concat(out, ignore_index=True)
        if out
        else forecasts.assign(p10_cal=[], p90_cal=[], q=[], calibration_days=[])
    )


def first_calibrated_day(launch: date, settings: ConformalSettings = ConformalSettings()) -> date:
    """Without a seed, the first day with ``min_days`` live forecasts in its window.

    The forecast for T is issued on T-1, when T-1's prices are already public,
    so T's window holds every live day from launch to T-1.
    """
    return launch + timedelta(days=settings.min_days)
