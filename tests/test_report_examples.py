"""The worked examples in chapters 2 and 4, checked by hand against the real functions."""

import math

import numpy as np
import pytest

from spf.report import examples


def test_merit_order() -> None:
    result = examples.merit_order()
    # wind 3 + nuclear 4 = 7 GW, so 10 GW needs reservoir hydro; with 0.5 GW of wind it needs gas
    assert (result["price"], result["calm"]) == (45.0, 95.0)
    # the north covers 3 + 2 GW with hydro; the south lacks 1 GW and starts the gas plant
    assert (result["north"], result["south"]) == (45.0, 95.0)
    assert result["congestion_income"] == 100_000


def test_median_and_mean() -> None:
    result = examples.point_forecasts()
    assert (result["mean"], result["median"]) == (50.0, 35.0)
    assert result["mae_of_median"] == pytest.approx((15 + 5 + 0 + 5 + 90) / 5)
    assert result["mae_of_mean"] == pytest.approx((30 + 20 + 15 + 10 + 75) / 5)
    assert result["rmse_of_mean"] < result["rmse_of_median"]


def test_pinball() -> None:
    assert examples.pinball() == {"low": pytest.approx(18.0), "high": pytest.approx(2.0)}


def test_transformation() -> None:
    result = examples.transformation()
    assert result["sixty"] == pytest.approx(math.log(1 + math.sqrt(2)))
    assert result["back"] == pytest.approx(
        40 + 20 * math.sinh((math.asinh(1) + math.asinh(10)) / 2)
    )
    assert result["back"] < result["mean"]


@pytest.mark.parametrize("n", [56, 84, 364, 728])
def test_an_input_must_raise_r_squared_by_two_over_n(n) -> None:
    assert examples.inputs_kept(2 / n * 0.98, n) == 0
    assert examples.inputs_kept(2 / n * 1.02, n) == 1


def test_effective_sample_size() -> None:
    r = 0.5 ** (1 / 60)
    assert examples.effective_days(5000) == pytest.approx((1 + r) / (1 - r))
    assert examples.effective_days(5000) == pytest.approx(2 * 60 / math.log(2), abs=0.01)
    assert examples.effective_days(500, half_life=1e12) == pytest.approx(500)


def test_cqr_example() -> None:
    result = examples.cqr()
    # scores sorted: -15 -10 -10 -3 -2 1 2 4 6 15; k = ceil(11 * 0.8) = 9
    assert (result["k"], result["q"]) == (9, 6.0)
    assert (result["low"], result["high"]) == (24.0, 66.0)
    assert (result["covered_before"], result["covered_after"]) == (5.0, 9.0)
    assert (result["below"], result["above"]) == (1, 4)


def test_diebold_mariano_example() -> None:
    result = examples.diebold_mariano()
    # mean -2; centred -3 -2 1 3 1 0; variances 4, 10/6 and -8/6; lag 2
    assert result.mean_differential == -2 and result.hac_lag == 2
    assert result.statistic == pytest.approx(-2 / math.sqrt(4 / 6))
    long_run = 4 + 2 * (2 / 3 * 10 / 6 - 1 / 3 * 8 / 6)
    assert result.statistic_hac == pytest.approx(-2 / math.sqrt(long_run / 6))


def test_holm_example() -> None:
    expected = {"H1": 0.020, "H3": 0.044, "H5": 0.060, "H2": 0.060, "H4": 0.200}
    assert examples.holm() == pytest.approx(expected)


def test_power_formula_against_simulation() -> None:
    """The formula's detectable difference is found about 80% of the time, also when days depend."""
    rng = np.random.default_rng(5)

    def series(n: int, mean: float) -> np.ndarray:
        e = rng.normal(size=n + 1)
        return mean + 10 * (
            e[1:] + 0.3 * e[:-1]
        )  # MA(1): long-run variance 1.55 times the variance

    result = examples.detectable(series(20_000, -5.0), two_sided=False)
    assert result.ratio == pytest.approx(1.69 / 1.09, rel=0.05)
    n, draws = examples.POWER_DAYS, 4000

    def rejects(mean: float) -> float:
        hits = 0
        for _ in range(draws):
            d = series(n, mean)
            hits += d.mean() / math.sqrt(d.var() / n) < -1.6449
        return hits / draws

    assert rejects(-result.registered) == pytest.approx(0.8, abs=0.03)
    assert rejects(0.0) == pytest.approx(result.size, abs=0.02)
