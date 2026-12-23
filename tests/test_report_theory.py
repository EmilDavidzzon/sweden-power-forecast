"""The propositions of chapter 4 and appendix I, checked numerically on random numbers.

A proof can hold for something slightly different from what the code does. These
tests use the project's own loss, sorting, weighting and conformal functions.
"""

import math
from datetime import date, timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from spf.eval import metrics
from spf.models import conformal, gbm
from spf.report import examples

RNG = np.random.default_rng(4)


def rho(a: float, u: np.ndarray) -> np.ndarray:
    return np.maximum(a * u, (a - 1) * u)


@pytest.mark.parametrize("a", [0.1, 0.5, 0.9])
def test_quantile_minimises_the_pinball_loss_and_the_difference_is_an_integral(a) -> None:
    y = np.sort(RNG.gamma(1.5, 30, 401))
    grid = np.linspace(y[0], y[-1], 4001)
    loss = [metrics.pinball_loss(y, q, a) for q in grid]
    assert abs(grid[int(np.argmin(loss))] - np.quantile(y, a)) < 0.5
    # E rho(Y - r) - E rho(Y - q) = integral of F(t) - a from q to r
    q, r = 20.0, 70.0
    t = np.linspace(q, r, 200_001)
    integral = np.trapezoid(np.searchsorted(y, t, side="right") / len(y) - a, t)
    difference = metrics.pinball_loss(y, r, a) - metrics.pinball_loss(y, q, a)
    assert difference == pytest.approx(integral, abs=1e-3)


def test_crps_is_twice_the_integrated_pinball_loss() -> None:
    normal, y = NormalDist(50, 20), 71.0
    levels = (np.arange(20_000) + 0.5) / 20_000
    integrated = 2 * np.mean([rho(a, y - normal.inv_cdf(a)) for a in levels])
    t = np.linspace(-250, 350, 600_001)
    cdf = 0.5 * (1 + np.vectorize(math.erf)((t[::50] - 50) / (20 * math.sqrt(2))))
    crps = np.trapezoid((cdf - (t[::50] >= y)) ** 2, t[::50])
    assert integrated == pytest.approx(crps, abs=0.05)


def test_interval_score_is_ten_times_the_two_outer_pinball_losses() -> None:
    for y in (5.0, 25.0, 60.0):
        low, high = 10.0, 40.0
        score = (high - low) + 10 * max(low - y, 0) + 10 * max(y - high, 0)
        assert 10 * (rho(0.1, y - low) + rho(0.9, y - high)) == pytest.approx(score)


def test_relative_mae_is_a_weighted_mean_of_daily_ratios() -> None:
    model, naive = RNG.gamma(2, 10, 50), RNG.gamma(2, 20, 50)
    weights = naive / naive.sum()
    ratio, _ = metrics.relative_mae(pd.Series(model), pd.Series(naive))
    assert ratio == pytest.approx(float((weights * model / naive).sum()))


def test_sorting_crossed_quantiles_gains_exactly_the_stated_amount() -> None:
    for _ in range(200):
        a, b = np.sort(RNG.uniform(0, 1, 2))
        low, high = np.sort(RNG.normal(50, 30, 2))
        y = RNG.normal(50, 40)
        crossed = rho(a, y - high) + rho(b, y - low)
        assert crossed - rho(a, y - low) - rho(b, y - high) == pytest.approx((b - a) * (high - low))


def test_sorting_never_raises_the_mean_pinball_loss() -> None:
    for _ in range(200):
        raw, y = RNG.normal(50, 30, (3, 24)), RNG.normal(50, 40, 24)
        fixed = gbm.sort_quantiles(*raw)
        after = metrics.mean_pinball(y, fixed.p10, fixed.p50, fixed.p90)
        assert after <= metrics.mean_pinball(y, *raw) + 1e-12


def test_average_of_two_forecasts() -> None:
    e1, e2 = RNG.normal(0, 10, 1000), RNG.normal(3, 15, 1000)
    gain = (np.abs(e1) + np.abs(e2)) / 2 - np.abs((e1 + e2) / 2)
    expected = np.where(e1 * e2 < 0, np.minimum(np.abs(e1), np.abs(e2)), 0)
    np.testing.assert_allclose(gain, expected, atol=1e-12)


def test_effective_sample_size_formula() -> None:
    issue, eta = date(2026, 12, 23), 60.0
    r = 0.5 ** (1 / eta)
    for n in (30, 200, 1000):
        days = pd.Series([issue - timedelta(days=i) for i in range(n)])  # ages 0 to n - 1, as live
        w = gbm.recency_weights(days, issue, eta)
        exact = (1 + r) / (1 - r) * (1 - r**n) / (1 + r**n)
        assert w.sum() ** 2 / (w**2).sum() == pytest.approx(exact)
    assert (1 + r) / (1 - r) == pytest.approx(2 * eta / math.log(2), abs=0.01)


def test_asinh_back_transform_of_a_normal_variable() -> None:
    z = RNG.normal(0.8, 0.5, 2_000_000)
    assert np.median(np.sinh(z)) == pytest.approx(math.sinh(0.8), abs=0.005)
    assert np.mean(np.sinh(z)) == pytest.approx(math.exp(0.125) * math.sinh(0.8), abs=0.005)


def test_conformal_rank_covers_as_the_theorem_says() -> None:
    n, miss, trials = 19, 0.2, 40_000
    scores = RNG.normal(size=(trials, n + 1))
    k = math.ceil((n + 1) * (1 - miss))
    limit = np.sort(scores[:, :n], axis=1)[:, k - 1]
    assert limit[0] == conformal.adjustment(scores[0, :n], miss)
    assert np.mean(scores[:, n] <= limit) == pytest.approx(k / (n + 1), abs=0.01)


def test_false_alarms_at_repeated_looks() -> None:
    assert examples.false_alarm((90,)) == pytest.approx(0.05)
    # five equally spaced two-sided looks: 0.142 in Armitage, McPherson and Rowe (1969)
    assert examples.false_alarm((1, 2, 3, 4, 5), two_sided=True) == pytest.approx(0.142, abs=5e-4)
    z = RNG.normal(size=(20_000, 365)).cumsum(axis=1)[:, [89, 179, 364]] / np.sqrt([90, 180, 365])
    simulated = np.mean((z > 1.6449).any(axis=1))
    assert examples.false_alarm(examples.CHECKPOINTS) == pytest.approx(simulated, abs=0.01)


def test_registered_test_detects_the_stated_difference_with_the_stated_power() -> None:
    n = examples.POWER_DAYS
    d = RNG.normal(0, 8, 5000)  # independent days: every version of the formula agrees
    r = examples.detectable(d, two_sided=False)
    shifted = RNG.normal(-r.registered, r.sd, (20_000, n))
    statistic = shifted.mean(axis=1) / (shifted.std(axis=1) / math.sqrt(n))
    assert np.mean(statistic < -1.6449) == pytest.approx(0.8, abs=0.03)
