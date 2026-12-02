"""Metrics and tests against hand-computed values (worked out in the comments)."""

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from spf.eval import dm_test as dm
from spf.eval import metrics

TRUTH = [10.0, 20.0, 30.0]
P50 = [12.0, 18.0, 33.0]


def test_point_metrics() -> None:
    # errors: -2, 2, -3
    assert metrics.mae(TRUTH, P50) == pytest.approx(7 / 3)
    assert metrics.rmse(TRUTH, P50) == pytest.approx(math.sqrt(17 / 3))
    # predicted mean 21, actual mean 20
    assert metrics.daily_mean_error(TRUTH, P50) == pytest.approx(1.0)


def test_pinball_loss() -> None:
    # truth 10, forecast 12, error -2.
    # alpha 0.1: max(-0.2, 1.8) = 1.8; alpha 0.9: max(-1.8, 0.2) = 0.2
    assert metrics.pinball_loss([10.0], [12.0], 0.1) == pytest.approx(1.8)
    assert metrics.pinball_loss([10.0], [12.0], 0.9) == pytest.approx(0.2)
    assert metrics.pinball_loss([10.0], [12.0], 0.5) == pytest.approx(1.0)
    # mean over the three quantiles: (1.8 + 1.0 + 0.2) / 3 = 1.0 when all three are 12
    assert metrics.mean_pinball([10.0], [12.0], [12.0], [12.0]) == pytest.approx(1.0)


def test_interval_metrics() -> None:
    p10, p90 = [5.0, 21.0, 25.0], [15.0, 25.0, 30.0]
    # 10 in [5, 15]: yes; 20 in [21, 25]: no; 30 in [25, 30]: yes (bounds included)
    assert metrics.coverage(TRUTH, p10, p90) == pytest.approx(2 / 3)
    # widths 10, 4, 5
    assert metrics.interval_width(p10, p90) == pytest.approx(19 / 3)


def test_cheapest_window_regret() -> None:
    truth = [5.0, 1.0, 1.0, 1.0, 9.0, 9.0]
    p50 = [9.0, 9.0, 1.0, 1.0, 1.0, 9.0]
    # model picks hours 2-4 (predicted mean 1); truly cheapest are hours 1-3 (actual mean 1)
    # actual mean of hours 2-4 = (1 + 1 + 9) / 3 = 11/3, regret = 11/3 - 1 = 8/3
    regret, hit = metrics.cheapest_window_regret(truth, p50)
    assert regret == pytest.approx(8 / 3)
    assert not hit
    assert metrics.cheapest_window_regret(truth, truth) == (0.0, True)


def test_direction() -> None:
    previous = [15.0, 15.0, 15.0]
    assert metrics.direction_correct(TRUTH, P50, previous)  # both above 15
    assert not metrics.direction_correct(TRUTH, [10.0, 10.0, 10.0], previous)


def test_score_day_without_intervals() -> None:
    scores = metrics.score_day(TRUTH, P50)
    assert scores["mae"] == pytest.approx(7 / 3)
    assert scores["pinball"] is None and scores["coverage"] is None
    assert scores["direction_correct"] is None
    with pytest.raises(ValueError):
        metrics.score_day(TRUTH, P50[:2])


def test_relative_mae_uses_common_days_only() -> None:
    days = [date(2027, 1, d) for d in (1, 2, 3)]
    model = pd.Series([2.0, 4.0, 6.0], index=days)
    naive = pd.Series([4.0, 4.0], index=days[:2])
    # common days 1 and 2: mean 3 / mean 4
    assert metrics.relative_mae(model, naive) == (pytest.approx(0.75), 2)


def daily_rows(model_id: str, maes: dict[str, list[float]]) -> list[dict]:
    rows = []
    for zone, values in maes.items():
        for i, value in enumerate(values):
            rows.append(
                {
                    "model_id": model_id,
                    "zone": zone,
                    "target_day": date(2027, 1, 1) + timedelta(days=i),
                }
                | {m: None for m in metrics.METRICS}
                | {"mae": value}
            )
    return rows


def test_summarize_reports_n_and_all_zones() -> None:
    full = {"SE1": [1.0, 3.0], "SE2": [1.0, 3.0], "SE3": [1.0, 3.0], "SE4": [1.0, 3.0]}
    gaps = {
        "SE1": [2.0, 2.0],
        "SE2": [2.0, 2.0],
        "SE3": [2.0, 2.0],
        "SE4": [2.0],
    }  # SE4 missing day 2
    daily = pd.DataFrame(daily_rows("naive_d7", full) + daily_rows("gbm_v1", gaps))
    summary = metrics.summarize(daily).set_index(["model_id", "zone"])
    assert summary.loc[("gbm_v1", "SE4"), "n"] == 1
    assert summary.loc[("gbm_v1", "all"), "n"] == 1  # only day 1 has all four zones
    assert summary.loc[("gbm_v1", "all"), "mae"] == pytest.approx(2.0)
    # rMAE SE1: gbm mean 2 / naive mean 2 over both days
    assert summary.loc[("gbm_v1", "SE1"), "rmae"] == pytest.approx(1.0)
    # rMAE all: gbm day 1 = 2, naive day 1 = 1
    assert summary.loc[("gbm_v1", "all"), "rmae"] == pytest.approx(2.0)
    assert summary.loc[("gbm_v1", "all"), "n_rmae"] == 1


def test_loss_differential() -> None:
    a = [np.array([1.0, -1.0]), np.array([3.0, 3.0])]
    b = [np.array([2.0, 2.0]), np.array([1.0, -1.0])]
    np.testing.assert_allclose(dm.loss_differential(a, b), [-1.0, 2.0])


def test_dm_test_by_hand() -> None:
    d = np.array([-1.0, 0.0, -2.0, 1.0, -3.0])
    # mean -1; centered [0, 1, -1, 2, -2]; gamma0 = (0+1+1+4+4)/5 = 2
    # DM = -1 / sqrt(2/5) = -1.58114; p = Phi(-1.58114) = 0.056923
    # gamma1 = (0*1 + 1*-1 + -1*2 + 2*-2)/5 = -7/5; long-run (lag 1) = 2 + 2*(1/2)*(-1.4) = 0.6
    # DM_HAC = -1 / sqrt(0.6/5) = -2.88675; p = Phi(-2.88675) = 0.001946
    result = dm.dm_test(d, hac_lag=1)
    assert result.n == 5
    assert result.mean_differential == pytest.approx(-1.0)
    assert result.statistic == pytest.approx(-1.58114, abs=1e-5)
    assert result.p_value == pytest.approx(0.056923, abs=1e-5)
    assert result.statistic_hac == pytest.approx(-2.88675, abs=1e-5)
    assert result.p_value_hac == pytest.approx(0.001946, abs=1e-5)


def test_newey_west_lag() -> None:
    assert dm.newey_west_lag(30) == 3  # floor(4 * 0.3 ** (2/9)) = floor(3.06)
    assert dm.newey_west_lag(180) == 4  # floor(4 * 1.8 ** (2/9)) = floor(4.55)


def test_holm_by_hand() -> None:
    # sorted: a 0.01 * 3 = 0.03; c 0.03 * 2 = 0.06; b 0.04 * 1 = 0.04 -> raised to 0.06 (monotone)
    adjusted = dm.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "b": 0.06, "c": 0.06})
    assert dm.holm({"x": 0.6, "y": 0.7}) == pytest.approx({"x": 1.0, "y": 1.0})


def test_dm_test_with_identical_or_constant_differences() -> None:
    same = dm.dm_test(np.zeros(30))
    assert (same.statistic, same.p_value) == (0.0, 0.5)
    always_better = dm.dm_test(np.full(30, -1.0))
    assert always_better.statistic == -math.inf and always_better.p_value == 0.0
