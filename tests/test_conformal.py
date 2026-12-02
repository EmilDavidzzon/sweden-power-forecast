"""Conformalized quantile regression: hand-computed cases and point-in-time behaviour."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from spf import timeutil
from spf.data.features import nominal_issue_time
from spf.models import conformal


def test_scores_and_quantile_by_hand() -> None:
    p10, p90 = np.array([10.0, 10.0, 10.0, 10.0]), np.array([20.0, 20.0, 20.0, 20.0])
    truth = np.array([5.0, 15.0, 26.0, 19.0])
    # max(P10 - y, y - P90): 5, -5, 6, -1
    np.testing.assert_allclose(conformal.conformity_scores(p10, p90, truth), [5.0, -5.0, 6.0, -1.0])
    scores = np.array([float(i) for i in range(1, 10)])  # 1..9, n = 9
    # k = ceil((9 + 1) * 0.8) = 8 -> the 8th smallest score = 8
    assert conformal.adjustment(scores, 0.2) == 8.0


def test_widen_keeps_quantiles_ordered() -> None:
    p10, p50, p90 = np.array([40.0]), np.array([50.0]), np.array([60.0])
    assert conformal.widen(p10, p50, p90, 5.0) == (pytest.approx([35.0]), pytest.approx([65.0]))
    low, high = conformal.widen(p10, p50, p90, -20.0)  # narrowing never crosses P50
    assert (low[0], high[0]) == (50.0, 50.0)


def history(n_days: int, half_width: float, noise: float, seed: int = 0) -> pd.DataFrame:
    """A model whose 'P10/P90' are too narrow for the noise it faces."""
    rng = np.random.default_rng(seed)
    rows = []
    start = date(2025, 7, 1)
    for i in range(n_days):
        day = start + timedelta(days=i)
        for hour in range(24):
            y = 50 + rng.normal(0, noise)
            rows.append(
                {
                    "zone": "SE3",
                    "target_day": day,
                    "hour": hour,
                    "p10": 50 - half_width,
                    "p50": 50.0,
                    "p90": 50 + half_width,
                    "y": y,
                    "issue_time_utc": pd.Timestamp(nominal_issue_time(day)),
                    "y_available_at_utc": pd.Timestamp(timeutil.results_available_utc(day)),
                }
            )
    return pd.DataFrame(rows)


def test_calibration_fixes_an_overconfident_interval() -> None:
    frame = conformal.calibrate(history(120, half_width=3.0, noise=10.0))
    later = frame[frame["calibration_days"] > 0]
    raw = ((later["y"] >= later["p10"]) & (later["y"] <= later["p90"])).mean()
    calibrated = ((later["y"] >= later["p10_cal"]) & (later["y"] <= later["p90_cal"])).mean()
    assert raw < 0.3
    assert 0.75 < calibrated < 0.85
    assert (later["q"] > 0).all()


def test_no_adjustment_before_min_days_and_only_public_truth() -> None:
    frame = conformal.calibrate(history(40, half_width=3.0, noise=10.0))
    by_day = frame.groupby("target_day")["calibration_days"].first()
    # Day k (0-based) has k earlier days in its window: even yesterday's truth was public
    # at the 08:00 UTC issue time (published 13:00 UTC the day before). The 28-day
    # minimum is first met on day index 28.
    assert by_day.iloc[27] == 0
    assert by_day.iloc[28] == 28
    # A truth that only became public after the issue time is never used:
    late = history(40, half_width=3.0, noise=10.0)
    late.loc[late["target_day"] == date(2025, 7, 29), "y_available_at_utc"] = pd.Timestamp(
        datetime(2030, 1, 1, tzinfo=UTC)
    )
    days = conformal.calibrate(late).groupby("target_day")["calibration_days"].first()
    assert days[date(2025, 8, 9)] == by_day[date(2025, 8, 9)] - 1


def test_first_calibrated_live_day() -> None:
    assert conformal.first_calibrated_day(date(2027, 1, 10)) == date(2027, 2, 7)
    frame = conformal.calibrate(history(40, half_width=3.0, noise=10.0))
    first = frame[frame["calibration_days"] > 0]["target_day"].min()
    assert first == conformal.first_calibrated_day(frame["target_day"].min())
