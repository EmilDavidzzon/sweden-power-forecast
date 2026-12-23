"""Diebold-Mariano test, multivariate L1 version (Lago et al. 2021), and Holm correction.

For models A and B, the daily loss differential is

    d_t = mean_h |e_A,t,h| - mean_h |e_B,t,h|

(a mean over the day's hours, so 23- and 25-hour days are comparable). The test
is one-sided: H0 says A is not more accurate than B, H1 says it is (E[d] < 0).
The standard statistic divides the mean by sqrt(gamma_0 / n); the robust
version uses a Newey-West (HAC) long-run variance instead.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.stats import norm

# A pair with fewer common scored days is never tested, whatever the phase. When tests
# may be computed at all is decided by the pre-registration (spf.eval.phase): from day 90.
MIN_COMMON_DAYS = 30


@dataclass(frozen=True)
class DmResult:
    n: int
    mean_differential: float  # negative: A had the smaller errors
    statistic: float
    p_value: float  # one-sided, H1: A is more accurate than B
    statistic_hac: float
    p_value_hac: float
    hac_lag: int


def loss_differential(errors_a: list[np.ndarray], errors_b: list[np.ndarray]) -> np.ndarray:
    """d_t = mean |e_A| - mean |e_B| for each common day (lists of per-day hourly errors)."""
    return np.array(
        [np.mean(np.abs(a)) - np.mean(np.abs(b)) for a, b in zip(errors_a, errors_b, strict=True)]
    )


def _autocovariance(centered: np.ndarray, lag: int) -> float:
    return float(np.sum(centered[lag:] * centered[: len(centered) - lag]) / len(centered))


def _ratio(mean: float, variance: float, n: int) -> float:
    """mean / sqrt(variance / n); 0 for identical models, +-inf for a constant difference."""
    if variance <= 0:
        return 0.0 if mean == 0 else math.copysign(math.inf, mean)
    return mean / math.sqrt(variance / n)


def newey_west_lag(n: int) -> int:
    """The usual automatic bandwidth floor(4 * (n / 100) ** (2 / 9))."""
    return math.floor(4 * (n / 100) ** (2 / 9))


def dm_test(differential: np.ndarray, hac_lag: int | None = None) -> DmResult:
    """One-sided DM test on a series of daily loss differentials (A minus B)."""
    d = np.asarray(differential, dtype=float)
    n = len(d)
    if n < 2:
        raise ValueError("need at least two days")
    mean = float(d.mean())
    centered = d - mean
    gamma0 = _autocovariance(centered, 0)
    lag = newey_west_lag(n) if hac_lag is None else hac_lag
    long_run = gamma0 + 2 * sum(
        (1 - k / (lag + 1)) * _autocovariance(centered, k) for k in range(1, lag + 1)
    )
    statistic = _ratio(mean, gamma0, n)
    statistic_hac = _ratio(mean, long_run, n)
    return DmResult(
        n=n,
        mean_differential=mean,
        statistic=statistic,
        p_value=float(norm.cdf(statistic)),
        statistic_hac=statistic_hac,
        p_value_hac=float(norm.cdf(statistic_hac)),
        hac_lag=lag,
    )


def holm(p_values: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni adjusted p-values for a family of hypotheses."""
    ordered = sorted(p_values.items(), key=lambda item: item[1])
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for i, (name, p) in enumerate(ordered):
        running_max = max(running_max, min(1.0, (m - i) * p))
        adjusted[name] = running_max
    return adjusted
