"""Amendments 4 and 8 on made-up scores: neither may ever produce a test."""

import json

import numpy as np
import pytest

from spf.eval import dm_test, hypotheses, supplements

from .test_hypotheses import LAUNCH, by_id, days, rows


def test_sensitivity_leaves_out_exactly_the_two_days() -> None:
    gbm = np.full(20, 20.0)
    gbm[[6, 7]] = 80.0  # 11 and 12 December are delivery days 7 and 8
    result = supplements.sensitivity(
        rows(20, {"gbm_v1": gbm, "naive_sd": np.full(20, 25.0)}), hypotheses.COMPARISONS
    )
    assert [r["id"] for r in result] == [
        "H1",
        "H2",
        "H3",
        "H4",
        "H5",
    ]  # H7 is not a comparison here
    h1 = result[0]
    assert h1["all_days"] == {"n": 20, "mae_a": 26.0, "mae_b": 25.0}
    assert h1["without_degraded_days"] == {"n": 18, "mae_a": 20.0, "mae_b": 25.0}
    assert h1["same_order"] is False


def test_sensitivity_computes_no_test_and_works_before_day_90(monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("amendment 4 allows no p-values")

    monkeypatch.setattr(dm_test, "dm_test", forbidden)
    text = json.dumps(supplements.sensitivity(rows(20), hypotheses.COMPARISONS))
    assert "p_value" not in text and "statistic" not in text


def test_sensitivity_without_a_model() -> None:
    table = rows(20)
    result = supplements.sensitivity(
        table[table["model_id"] != "claude_v1"], hypotheses.COMPARISONS
    )
    h5 = result[-1]
    assert h5["all_days"]["n"] == 0 and h5["same_order"] is None


def test_bootstrap_interval_known_cases() -> None:
    assert supplements.coverage_interval(np.array([0.8])) is None
    assert supplements.coverage_interval(np.full(50, 0.8)) == [pytest.approx(0.8)] * 2
    values = np.random.default_rng(3).binomial(24, 0.8, size=150) / 24
    low, high = supplements.coverage_interval(values)
    # for a mean of independent days the percentile interval is close to the normal one
    half = 1.96 * values.std() / np.sqrt(len(values))
    assert low == pytest.approx(values.mean() - half, abs=0.002)
    assert high == pytest.approx(values.mean() + half, abs=0.002)
    assert supplements.coverage_interval(values) == [low, high]  # fixed seed


def test_bootstrap_draws_days_not_hours() -> None:
    """Days that are all in or all out give a far wider interval than independent hours would."""
    values = np.tile([1.0, 1.0, 1.0, 1.0, 0.0], 30)
    low, high = supplements.coverage_interval(values)
    as_if_hours_were_independent = 2 * 1.96 * np.sqrt(0.8 * 0.2 / (150 * 24))
    assert high - low > 4 * as_if_hours_were_independent


def test_no_interval_outside_the_locked_evaluation() -> None:
    assert "bootstrap_interval" not in hypotheses.coverage(rows(100), LAUNCH, days(29, 100))
    with pytest.raises(hypotheses.TooEarly):
        hypotheses.evaluate(rows(89), LAUNCH, days(29, 89))


def test_h6_reports_the_interval_but_is_judged_by_the_coverage() -> None:
    table = rows(100)
    h6_rows = (table["model_id"] == "gbm_v1") & (table["zone"] == "SE3")
    table.loc[h6_rows, "coverage"] = np.tile([1.0, 0.5], 50)  # mean 0.75, very uneven
    h6 = by_id(hypotheses.evaluate(table, LAUNCH, days(29, 100)))["H6"]
    assert h6["n"] == 62 and h6["coverage"] == pytest.approx(0.75)
    low, high = h6["bootstrap_interval"]
    assert low < 0.75 < high
    assert h6["in_range"] is True  # although the interval reaches below 75%
