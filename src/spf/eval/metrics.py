"""Forecast accuracy metrics (SPEC.md Section 8).

Daily metrics compare a forecast with the truth over the local hours of one
delivery day (23, 24 or 25 values). Aggregates average the daily values, so
every scored day counts equally, and always report ``n``.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

QUANTILES = (0.1, 0.5, 0.9)
CHEAPEST_WINDOW_HOURS = 3
BENCHMARK = "naive_d7"  # rMAE denominator
METRICS = (
    "mae",
    "rmse",
    "daily_mean_error",
    "pinball",
    "coverage",
    "interval_width",
    "cheapest_window_regret",
    "cheapest_window_hit",
    "direction_correct",
)


def _arr(values) -> np.ndarray:
    return np.asarray(values, dtype=float)


def pinball_loss(truth, quantile, alpha: float) -> float:
    """Mean pinball (quantile) loss of ``quantile`` as the ``alpha`` quantile forecast."""
    error = _arr(truth) - _arr(quantile)
    return float(np.mean(np.maximum(alpha * error, (alpha - 1) * error)))


def mae(truth, p50) -> float:
    return float(np.mean(np.abs(_arr(truth) - _arr(p50))))


def rmse(truth, p50) -> float:
    return float(np.sqrt(np.mean((_arr(truth) - _arr(p50)) ** 2)))


def daily_mean_error(truth, p50) -> float:
    """|predicted daily mean - actual daily mean|."""
    return float(abs(np.mean(_arr(p50)) - np.mean(_arr(truth))))


def mean_pinball(truth, p10, p50, p90) -> float:
    """Pinball loss averaged over P10, P50 and P90."""
    return float(
        np.mean(
            [pinball_loss(truth, q, a) for q, a in zip((p10, p50, p90), QUANTILES, strict=True)]
        )
    )


def coverage(truth, p10, p90) -> float:
    """Share of hours whose truth lies inside [P10, P90] (target: 0.8)."""
    truth = _arr(truth)
    return float(np.mean((truth >= _arr(p10)) & (truth <= _arr(p90))))


def interval_width(p10, p90) -> float:
    return float(np.mean(_arr(p90) - _arr(p10)))


def cheapest_window(prices, length: int = CHEAPEST_WINDOW_HOURS) -> int:
    """Start index of the contiguous block of ``length`` hours with the lowest mean.

    The earliest block wins a tie. The means are rounded before they are
    compared, because equal blocks can differ in the last binary digit.
    """
    means = np.convolve(_arr(prices), np.ones(length) / length, mode="valid")
    return int(np.argmin(np.round(means, 9)))


def cheapest_window_regret(truth, p50, length: int = CHEAPEST_WINDOW_HOURS) -> tuple[float, bool]:
    """Cost of charging when the model said, versus the truly cheapest block (EUR/MWh).

    Returns (actual mean in the model's block - actual mean in the cheapest
    block, whether the model picked the cheapest block).
    """
    truth = _arr(truth)
    chosen, best = cheapest_window(p50, length), cheapest_window(truth, length)
    regret = truth[chosen : chosen + length].mean() - truth[best : best + length].mean()
    return float(regret), chosen == best


def direction_correct(truth, p50, previous_truth) -> bool:
    """Did the forecast get the sign of (mean of T - mean of D) right?"""
    previous = np.mean(_arr(previous_truth))
    return bool(np.sign(np.mean(_arr(p50)) - previous) == np.sign(np.mean(_arr(truth)) - previous))


def score_day(
    truth,
    p50,
    p10=None,
    p90=None,
    previous_truth=None,
) -> dict[str, float | bool | None]:
    """All daily metrics for one model, zone and delivery day.

    Interval metrics are None without P10/P90; direction is None without the
    previous day's truth.
    """
    if not len(truth) == len(p50):
        raise ValueError(f"truth has {len(truth)} hours, forecast {len(p50)}")
    regret, hit = cheapest_window_regret(truth, p50)
    has_interval = p10 is not None and p90 is not None
    return {
        "mae": mae(truth, p50),
        "rmse": rmse(truth, p50),
        "daily_mean_error": daily_mean_error(truth, p50),
        "pinball": mean_pinball(truth, p10, p50, p90) if has_interval else None,
        "coverage": coverage(truth, p10, p90) if has_interval else None,
        "interval_width": interval_width(p10, p90) if has_interval else None,
        "cheapest_window_regret": regret,
        "cheapest_window_hit": hit,
        "direction_correct": (
            direction_correct(truth, p50, previous_truth) if previous_truth is not None else None
        ),
    }


def relative_mae(model_mae: pd.Series, benchmark_mae: pd.Series) -> tuple[float | None, int]:
    """rMAE on the days both have scores: mean model MAE / mean benchmark MAE, and n."""
    common = model_mae.index.intersection(benchmark_mae.index)
    if len(common) == 0 or benchmark_mae[common].mean() == 0:
        return None, len(common)
    return float(model_mae[common].mean() / benchmark_mae[common].mean()), len(common)


def summarize(
    daily: pd.DataFrame, first: date | None = None, last: date | None = None
) -> pd.DataFrame:
    """Aggregate daily scores per model and zone, plus an all-zone row per model.

    ``daily`` has one row per (model_id, zone, target_day) of *official* scores
    (on-time forecasts only) with the columns in ``METRICS``. The all-zone row
    uses days on which all four zones were scored, averaging the zones first.
    rMAE always uses only the days the benchmark was also scored.
    """
    rows = daily
    if first is not None:
        rows = rows[rows["target_day"] >= first]
    if last is not None:
        rows = rows[rows["target_day"] <= last]
    rows = rows.astype({m: "float64" for m in METRICS})

    zone_count = rows.groupby(["model_id", "target_day"])["zone"].transform("nunique")
    all_zones = (
        rows[zone_count == 4]
        .groupby(["model_id", "target_day"], as_index=False)[list(METRICS)]
        .mean()
        .assign(zone="all")
    )
    combined = pd.concat([rows, all_zones], ignore_index=True)

    out = []
    for (model_id, zone), group in combined.groupby(["model_id", "zone"], sort=True):
        record: dict[str, object] = {"model_id": model_id, "zone": zone, "n": len(group)}
        record |= {m: group[m].mean() if group[m].notna().any() else None for m in METRICS}
        benchmark = combined[(combined["model_id"] == BENCHMARK) & (combined["zone"] == zone)]
        rmae, n_common = relative_mae(
            group.set_index("target_day")["mae"], benchmark.set_index("target_day")["mae"]
        )
        record |= {"rmae": rmae, "n_rmae": n_common}
        out.append(record)
    return pd.DataFrame(out)
