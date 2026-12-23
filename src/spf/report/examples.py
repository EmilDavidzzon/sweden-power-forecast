"""The small worked examples of chapters 2 and 4, computed by the functions the pipeline uses.

The text shows these numbers through macros, so an example cannot drift away
from the code. ``tests/test_report_examples.py`` checks them by hand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd
from scipy.stats import multivariate_normal
from sklearn.linear_model import LassoLarsIC

from spf.eval import dm_test, metrics
from spf.models import conformal, gbm
from spf.models.lear import MAD_TO_SIGMA

# --- Merit order (chapter 2): made-up plants, GW and EUR/MWh ------------------


@dataclass(frozen=True)
class Plant:
    name: str
    zone: str
    capacity: float
    cost: float


PLANTS = (
    Plant("Wind", "north", 3.0, 2.0),
    Plant("Nuclear", "south", 4.0, 12.0),
    Plant("Reservoir hydro", "north", 5.0, 45.0),
    Plant("Gas", "south", 2.0, 95.0),
)
DEMAND = {"north": 3.0, "south": 7.0}
CALM_WIND = 0.5  # GW of wind left on a calm day
LINE = 2.0  # GW that the line from north to south can carry


def clearing_price(plants: list[Plant], demand: float) -> float:
    """The marginal cost of the last plant needed to cover ``demand``."""
    supplied = 0.0
    for plant in sorted(plants, key=lambda p: p.cost):
        supplied += plant.capacity
        if supplied >= demand:
            return plant.cost
    raise ValueError("not enough capacity")


def merit_order() -> dict[str, float]:
    """One price without a bottleneck, on a calm day, and two prices with a bottleneck."""
    demand = sum(DEMAND.values())
    calm = [p if p.name != "Wind" else Plant(p.name, p.zone, CALM_WIND, p.cost) for p in PLANTS]
    north = [p for p in PLANTS if p.zone == "north"]
    south = [p for p in PLANTS if p.zone == "south"]
    price_north = clearing_price(north, DEMAND["north"] + LINE)
    price_south = clearing_price(south, DEMAND["south"] - LINE)
    return {
        "demand": demand,
        "price": clearing_price(list(PLANTS), demand),
        "calm": clearing_price(calm, demand),
        "north": price_north,
        "south": price_south,
        "congestion_income": (price_south - price_north) * LINE * 1000,
    }


# --- Loss functions -----------------------------------------------------------

FIVE_PRICES = np.array([20.0, 30.0, 35.0, 40.0, 125.0])


def point_forecasts() -> dict[str, float]:
    """The median beats the mean in absolute error, and the mean wins in squared error."""
    mean, median = float(FIVE_PRICES.mean()), float(np.median(FIVE_PRICES))
    return {
        "mean": mean,
        "median": median,
        "mae_of_mean": metrics.mae(FIVE_PRICES, np.full(5, mean)),
        "mae_of_median": metrics.mae(FIVE_PRICES, np.full(5, median)),
        "rmse_of_mean": metrics.rmse(FIVE_PRICES, np.full(5, mean)),
        "rmse_of_median": metrics.rmse(FIVE_PRICES, np.full(5, median)),
    }


def pinball() -> dict[str, float]:
    """A P90 forecast of 40 when the price is 60 (too low) and when it is 20 (too high)."""
    return {
        "low": metrics.pinball_loss([60.0], [40.0], 0.9),
        "high": metrics.pinball_loss([20.0], [40.0], 0.9),
    }


# --- Transformation and LEAR --------------------------------------------------

EXAMPLE_MEDIAN, EXAMPLE_SCALE = 40.0, 20.0


def to_asinh(price: float) -> float:
    return math.asinh((price - EXAMPLE_MEDIAN) / EXAMPLE_SCALE)


def from_asinh(z: float) -> float:
    return EXAMPLE_MEDIAN + EXAMPLE_SCALE * math.sinh(z)


def transformation() -> dict[str, float]:
    """Averaging on the transformed scale is not averaging prices."""
    return {
        "sixty": to_asinh(60.0),
        "spike": to_asinh(240.0),
        "negative": to_asinh(-20.0),
        "back": from_asinh((to_asinh(60.0) + to_asinh(240.0)) / 2),
        "mean": (60.0 + 240.0) / 2,
        "mad_factor": MAD_TO_SIGMA,
    }


def inputs_kept(r_squared: float, n: int = 56) -> int:
    """How many inputs LEAR's criterion keeps, of one standardised input with this R squared.

    The design is exact: the input and the rest of y are orthogonal, and y has
    variance 1. The call is the one in ``spf.models.lear``.
    """
    x = np.tile([1.0, -1.0, 1.0, -1.0], n // 4)
    rest = np.tile([1.0, 1.0, -1.0, -1.0], n // 4)
    y = math.sqrt(r_squared) * x + math.sqrt(1 - r_squared) * rest
    fit = LassoLarsIC(criterion="aic", noise_variance=float(np.var(y))).fit(x[:, None], y)
    return int(np.count_nonzero(fit.coef_))


# --- Recency weights ----------------------------------------------------------


def effective_days(n_days: int, half_life: float = 60.0) -> float:
    """Kish's effective sample size of ``n_days`` daily weights, newest day one day old."""
    issue = date(2026, 12, 23)
    days = pd.Series([issue - timedelta(days=i) for i in range(1, n_days + 1)])
    w = gbm.recency_weights(days, issue, half_life)
    return float(w.sum() ** 2 / (w**2).sum())


# --- Conformal calibration ----------------------------------------------------

CQR_P10, CQR_P90, CQR_P50 = 30.0, 60.0, 44.0
CQR_PRICES = np.array([45.0, 28.0, 66.0, 58.0, 75.0, 33.0, 61.0, 50.0, 40.0, 64.0])


def cqr() -> dict[str, float]:
    """Ten hours with the same interval, 30 to 60, and an 80% target."""
    p10, p90 = np.full(10, CQR_P10), np.full(10, CQR_P90)
    scores = conformal.conformity_scores(p10, p90, CQR_PRICES)
    q = conformal.adjustment(scores, 0.2)
    low, high = conformal.widen(p10, np.full(10, CQR_P50), p90, q)
    return {
        "k": math.ceil(11 * 0.8),
        "q": q,
        "low": float(low[0]),
        "high": float(high[0]),
        "covered_before": 10 * metrics.coverage(CQR_PRICES, p10, p90),
        "covered_after": 10 * metrics.coverage(CQR_PRICES, low, high),
        "above": float((p90 < CQR_PRICES).sum()),
        "below": float((p10 > CQR_PRICES).sum()),
    }


# --- Tests --------------------------------------------------------------------

DM_DIFFERENCES = np.array([-5.0, -4.0, -1.0, 1.0, -1.0, -2.0])
HOLM_P = {"H1": 0.004, "H2": 0.030, "H3": 0.011, "H4": 0.200, "H5": 0.020}


def diebold_mariano() -> dm_test.DmResult:
    """Six made-up daily differences."""
    return dm_test.dm_test(DM_DIFFERENCES)


def holm() -> dict[str, float]:
    return dm_test.holm(HOLM_P)


CHECKPOINTS = (90, 180, 365)


def false_alarm(looks: tuple[int, ...], two_sided: bool = False, alpha: float = 0.05) -> float:
    """Chance that at least one look rejects at ``alpha`` when nothing differs.

    Each look tests the mean of all days up to then. For independent days with a
    known variance the statistics of looks at n1 < n2 days have correlation
    sqrt(n1 / n2).
    """
    n = np.array(looks, dtype=float)
    correlation = np.sqrt(np.minimum.outer(n, n) / np.maximum.outer(n, n))
    limit = NormalDist().inv_cdf(1 - alpha / (2 if two_sided else 1))
    lower = np.full(len(n), -limit if two_sided else -np.inf)
    quiet = multivariate_normal.cdf(
        np.full(len(n), limit), cov=correlation, lower_limit=lower, abseps=1e-6, releps=1e-6, rng=1
    )
    return 1 - float(quiet)


# --- Power, from the backtest ---------------------------------------------------

POWER_DAYS, POWER = 180, 0.8


@dataclass(frozen=True)
class Detectable:
    """The smallest true MAE difference found with 80% probability, for one hypothesis."""

    sd: float  # standard deviation of the daily differences
    ratio: float  # long-run variance / variance
    standard: float  # if the days were independent
    hac: float  # if the test used the long-run variance
    registered: float  # for the registered test, whose statistic uses the plain variance
    strictest: float  # the same in Holm's strictest step
    size: float  # how often the registered test rejects at 5% when nothing differs


def detectable(d: np.ndarray, two_sided: bool, n: int = POWER_DAYS) -> Detectable:
    """Power calculation from a series of daily loss differences (backtest data only)."""
    normal = NormalDist()
    centered = d - d.mean()
    gamma0 = float(np.mean(centered**2))
    test = dm_test.dm_test(d)
    long_run = gamma0 * (test.statistic / test.statistic_hac) ** 2
    sides = 2 if two_sided else 1
    z_power = normal.inv_cdf(POWER)
    s0, s1 = math.sqrt(gamma0), math.sqrt(long_run)

    def z(alpha: float) -> float:
        return normal.inv_cdf(1 - alpha / sides)

    root = math.sqrt(n)
    return Detectable(
        sd=s0,
        ratio=long_run / gamma0,
        standard=(z(0.05) + z_power) * s0 / root,
        hac=(z(0.05) + z_power) * s1 / root,
        registered=(z(0.05) * s0 + z_power * s1) / root,
        strictest=(z(0.05 / 5) * s0 + z_power * s1) / root,
        size=sides * normal.cdf(-z(0.05) * s0 / s1),
    )
