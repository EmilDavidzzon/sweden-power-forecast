"""The phase of the experiment and the pre-registered hypotheses, on made-up scores."""

import json
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from spf.eval import dm_test, hypotheses, metrics, phase
from spf.eval.phase import Phase

LAUNCH = date(2026, 12, 5)
MODELS = ("naive_d7", "naive_sd", "lear_v1", "gbm_v1", "gbm_adaptive_v1", "claude_v1")


def rows(n_days: int, maes: dict | None = None, coverage: float = 0.8) -> pd.DataFrame:
    """Official daily scores: ``maes`` maps a model, or (model, zone), to a value or a series."""
    rng = np.random.default_rng(1)
    noise = {m: rng.normal(scale=2, size=n_days) for m in MODELS}
    out = []
    for i in range(n_days):
        for model in MODELS:
            for zone in ("SE1", "SE2", "SE3", "SE4"):
                value = (maes or {}).get((model, zone), (maes or {}).get(model, 20.0))
                value = value[i] if isinstance(value, np.ndarray) else value + noise[model][i]
                out.append(
                    {"model_id": model, "zone": zone, "target_day": LAUNCH + timedelta(days=i)}
                    | dict.fromkeys(metrics.METRICS)
                    | {"mae": value, "coverage": coverage}
                )
    return pd.DataFrame(out)


def by_id(result: dict) -> dict:
    return {r["id"]: r for r in result["hypotheses"]}


def days(first: int, last: int) -> set[date]:
    return {LAUNCH + timedelta(days=i - 1) for i in range(first, last + 1)}


@pytest.mark.parametrize(
    ("day", "common", "expected"),
    [
        (1, 1, Phase.START),
        (29, 29, Phase.START),
        (30, 30, Phase.DESCRIPTIVE),
        (89, 89, Phase.DESCRIPTIVE),
        (90, 90, Phase.INTERIM),
        (180, 179, Phase.INTERIM),  # a missing day moves the primary analysis later
        (181, 180, Phase.PRIMARY),
        (364, 364, Phase.PRIMARY),
        (365, 365, Phase.FINAL),
        (365, 170, Phase.INTERIM),
    ],
)
def test_phase_boundaries(day, common, expected) -> None:
    assert phase.phase_of(day, common) is expected


def test_checkpoint_dates_match_the_registration() -> None:
    assert phase.launch_day() == LAUNCH
    assert phase.day_number(date(2027, 1, 3), LAUNCH) == 30
    assert phase.day_number(date(2027, 3, 4), LAUNCH) == 90
    assert phase.day_number(date(2027, 6, 2), LAUNCH) == 180
    assert phase.day_number(date(2027, 12, 4), LAUNCH) == 365


@pytest.mark.parametrize("n_days", [1, 30, 89])
def test_no_test_before_day_90(n_days, monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("a test statistic was computed too early")

    monkeypatch.setattr(dm_test, "dm_test", forbidden)
    for checkpoint in (None, Phase.INTERIM, Phase.PRIMARY):
        with pytest.raises(hypotheses.TooEarly):
            hypotheses.evaluate(rows(n_days), LAUNCH, set(), checkpoint)


def test_a_checkpoint_not_reached_is_refused() -> None:
    with pytest.raises(hypotheses.TooEarly, match="primary"):
        hypotheses.evaluate(rows(120), LAUNCH, set(), Phase.PRIMARY)


def test_the_registered_pairs_zones_and_directions() -> None:
    registered = {
        c.id: (c.model_a, c.model_b, c.zone, c.two_sided, c.confirmatory)
        for c in hypotheses.COMPARISONS
    }
    assert registered == {
        "H1": ("gbm_v1", "naive_sd", "SE3", False, True),
        "H2": ("gbm_v1", "naive_sd", "SE4", False, True),
        "H3": ("lear_v1", "naive_sd", "SE3", False, True),
        "H4": ("gbm_v1", "lear_v1", "SE3", True, True),
        "H5": ("gbm_v1", "claude_v1", "SE3", False, True),
        "H7": ("gbm_adaptive_v1", "gbm_v1", "SE3", True, False),
    }


def test_p_values_by_hand() -> None:
    # d alternates 1, -3: mean -1, variance 4, so over days 1 to 90 DM = -1 / sqrt(4 / 90)
    gbm = np.tile([21.0, 17.0], 50)
    table = rows(
        100, {"gbm_v1": gbm, "naive_sd": np.full(100, 20.0), "lear_v1": np.full(100, 20.0)}
    )
    result = by_id(hypotheses.evaluate(table, LAUNCH, set()))
    dm = -math.sqrt(90) / 2
    phi = 0.5 * math.erfc(-dm / math.sqrt(2))
    assert result["H1"]["statistic"] == pytest.approx(dm)
    assert result["H1"]["p_value"] == pytest.approx(phi)
    assert result["H4"]["statistic"] == pytest.approx(dm)
    assert result["H4"]["p_value"] == pytest.approx(2 * phi)  # two-sided
    assert result["H1"]["mae_a"] == 19.0 and result["H1"]["mae_b"] == 20.0


def test_h5_is_small_when_claude_is_worse_and_large_when_it_is_better() -> None:
    worse = by_id(hypotheses.evaluate(rows(100, {"claude_v1": 25.0}), LAUNCH, set()))["H5"]
    better = by_id(hypotheses.evaluate(rows(100, {"claude_v1": 15.0}), LAUNCH, set()))["H5"]
    assert worse["p_value"] < 0.001 and better["p_value"] > 0.999


def test_h4_does_not_depend_on_which_model_is_better() -> None:
    low = by_id(hypotheses.evaluate(rows(100, {"lear_v1": 15.0}), LAUNCH, set()))["H4"]
    high = by_id(hypotheses.evaluate(rows(100, {"lear_v1": 25.0}), LAUNCH, set()))["H4"]
    assert low["p_value"] < 0.001 and high["p_value"] < 0.001


def test_h2_uses_se4() -> None:
    table = rows(100, {("gbm_v1", "SE4"): 10.0, ("gbm_v1", "SE3"): 30.0})
    result = by_id(hypotheses.evaluate(table, LAUNCH, set()))
    assert result["H2"]["p_value"] < 0.001 and result["H1"]["p_value"] > 0.999


def test_holm_covers_h1_to_h5_and_a_missing_model_does_not_soften_it() -> None:
    records = [
        {"id": f"H{i}", "confirmatory": True, "p_value": p, "p_value_hac": p}
        for i, p in enumerate([0.01, 0.04, 0.03, 0.005], start=1)
    ]
    records.append({"id": "H5", "confirmatory": True})  # not testable: counts as p = 1
    records.append({"id": "H7", "confirmatory": False, "p_value": 0.001, "p_value_hac": 0.001})
    hypotheses.add_holm(records)
    adjusted = {r["id"]: r.get("p_value_holm") for r in records}
    # sorted 0.005, 0.01, 0.03, 0.04, 1 times 5, 4, 3, 2, 1, then the running maximum
    expected = {"H4": 0.025, "H1": 0.04, "H3": 0.09, "H2": 0.09}
    assert {k: adjusted[k] for k in expected} == pytest.approx(expected)
    assert adjusted["H5"] is None and adjusted["H7"] is None


def test_the_interim_look_draws_no_conclusion() -> None:
    result = hypotheses.evaluate(rows(100, {"gbm_v1": 10.0}), LAUNCH, set())
    assert result["checkpoint"] == "interim"
    assert all("supported" not in r for r in result["hypotheses"])


def test_the_interim_look_uses_days_1_to_90_only() -> None:
    table = rows(120, {"gbm_v1": 15.0})
    at_90 = table[table["target_day"] <= LAUNCH + timedelta(days=89)]
    first = hypotheses.evaluate(at_90, LAUNCH, days(29, 90))
    assert first["last_day"] == "2027-03-04" and by_id(first)["H1"]["n"] == 90
    table.loc[table["target_day"] > LAUNCH + timedelta(days=89), "mae"] = 500.0
    assert hypotheses.evaluate(table, LAUNCH, days(29, 120)) == first


def test_the_primary_analysis_never_changes_with_later_days() -> None:
    table = rows(250, {"gbm_v1": 15.0})
    at_180 = table[table["target_day"] <= LAUNCH + timedelta(days=179)]
    first = hypotheses.evaluate(at_180, LAUNCH, days(29, 180))
    assert first["checkpoint"] == "primary" and first["last_day"] == "2027-06-02"
    assert hypotheses.evaluate(table, LAUNCH, days(29, 250)) == first
    assert by_id(first)["H1"]["supported"] and by_id(first)["H1"]["robust"]
    assert by_id(first)["H1"]["n"] == 180


def test_a_missing_day_moves_the_primary_analysis_by_a_day() -> None:
    table = rows(181)
    lost = (table["model_id"] == "gbm_v1") & (table["target_day"] == LAUNCH + timedelta(days=9))
    result = hypotheses.evaluate(table[~lost], LAUNCH, set())
    assert result["checkpoint"] == "primary" and result["last_day"] == "2027-06-03"
    assert by_id(result)["H1"]["n"] == 180 and by_id(result)["H3"]["n"] == 181


def test_h6_uses_calibrated_days_up_to_day_180(tmp_path) -> None:
    table = rows(250)
    table.loc[table["target_day"] < LAUNCH + timedelta(days=28), "coverage"] = 0.1  # warm-up
    table.loc[table["target_day"] > LAUNCH + timedelta(days=179), "coverage"] = 0.1
    h6 = by_id(hypotheses.evaluate(table, LAUNCH, days(29, 250)))["H6"]
    assert h6["n"] == 152 and h6["coverage"] == pytest.approx(0.8) and h6["in_range"]
    assert h6["first_day"] == "2027-01-02"
    for day, q in (("2027-01-01", None), ("2027-01-02", 3.5)):
        folder = tmp_path / day
        folder.mkdir()
        zone = {"days": 28, "q": q}
        document = {"target_date": day, "calibration": {"zones": {"SE3": zone}}}
        (folder / "gbm_v1.json").write_text(json.dumps(document))
    assert hypotheses.calibrated_days(tmp_path) == {date(2027, 1, 2)}
