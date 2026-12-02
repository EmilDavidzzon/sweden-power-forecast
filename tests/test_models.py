from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
import yaml

from spf.config import REPO_ROOT, zones
from spf.data.features import nominal_issue_time
from spf.models import ensemble, registry
from spf.models.base import MissingInput, ModelInput, ZoneForecast, sort_quantiles
from spf.models.gbm import QuantileGbm, recency_weights
from spf.models.lear import Lear
from spf.models.naive import NaiveD7, NaiveSimilarDay

from .synthetic import simulated_table

START = date(2025, 1, 6)  # a Monday


def model_input(table, target_day: date) -> ModelInput:
    issue = nominal_issue_time(target_day)
    history = table[table["y_available_at_utc"] <= issue]
    return ModelInput(target_day, issue, table[table["target_day"] == target_day], history)


@pytest.fixture(scope="module")
def table():
    return simulated_table(START, 130, seed=1)


@pytest.mark.parametrize(
    ("offset", "column"),
    [(0, "price_d7"), (1, "price_d1"), (4, "price_d1"), (5, "price_d7"), (6, "price_d7")],
)  # Monday, Tuesday, Friday, Saturday, Sunday
def test_naive_rules(table, offset: int, column: str) -> None:
    day = START + timedelta(days=7 + offset)
    data = model_input(table, day)
    rows = data.zone_rows("SE3")
    assert NaiveSimilarDay("naive_sd", {}).predict(data)["SE3"].p50 == tuple(rows[column])
    assert NaiveD7("naive_d7", {}).predict(data)["SE3"].p50 == tuple(rows["price_d7"])


def test_naive_missing_lag_raises(table) -> None:
    day = START + timedelta(days=10)
    data = model_input(table, day)
    target = data.target_rows.copy()
    target.loc[target.index[0], "price_d7"] = np.nan
    with pytest.raises(MissingInput):
        NaiveD7("naive_d7", {}).predict(ModelInput(day, data.issue_time_utc, target, data.history))


LEAR_CONFIG = {
    "calibration_windows_days": [56, 84, 364, 728],
    "first_point_in_time_day": START.isoformat(),
    "max_iter": 10000,
    "min_window_coverage": 0.9,
}


def test_lear_beats_naive_on_the_simulated_market(table) -> None:
    lear = Lear("lear_v1", LEAR_CONFIG)
    errors_lear, errors_naive = [], []
    for offset in range(100, 105):
        day = START + timedelta(days=offset)
        data = model_input(table, day)
        forecast = lear.predict(data)
        naive = NaiveD7("naive_d7", {}).predict(data)
        for zone in zones():
            truth = data.zone_rows(zone)["y"].to_numpy()
            errors_lear.append(np.abs(np.array(forecast[zone].p50) - truth).mean())
            errors_naive.append(np.abs(np.array(naive[zone].p50) - truth).mean())
    assert np.mean(errors_lear) < np.mean(errors_naive)


def test_lear_uses_only_covered_windows(table) -> None:
    early = START + timedelta(days=60)  # 56-day window covered, 84 not yet
    data = model_input(table, early)
    assert len(Lear("lear_v1", LEAR_CONFIG).predict(data)["SE1"].p50) == 24
    too_early = START + timedelta(days=30)
    with pytest.raises(MissingInput, match="calibration window"):
        Lear("lear_v1", LEAR_CONFIG).predict(model_input(table, too_early))


def gbm_config(half_life=None) -> dict:
    path = REPO_ROOT / "config" / "models" / "gbm_v1.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["first_point_in_time_day"] = START.isoformat()
    config["params"] = config["params"] | {"n_estimators": 60, "num_threads": 2}
    return config | {"half_life_days": half_life}


def test_gbm_quantiles_are_ordered_and_deterministic(table) -> None:
    data = model_input(table, START + timedelta(days=90))
    first = QuantileGbm("gbm_v1", gbm_config()).predict(data)
    second = QuantileGbm("gbm_v1", gbm_config()).predict(data)
    assert first == second
    for forecast in first.values():
        assert all(
            lo <= mid <= hi
            for lo, mid, hi in zip(forecast.p10, forecast.p50, forecast.p90, strict=True)
        )


def test_gbm_needs_enough_history(table) -> None:
    with pytest.raises(MissingInput, match="training days"):
        QuantileGbm("gbm_v1", gbm_config()).predict(model_input(table, START + timedelta(days=20)))


def test_recency_weights() -> None:
    days = [date(2026, 12, 1), date(2026, 10, 2), date(2026, 8, 3)]
    weights = recency_weights(days, date(2026, 12, 1), 60)
    assert weights == pytest.approx([1.0, 0.5, 0.25])


def test_adaptive_gbm_follows_a_regime_change() -> None:
    """When the wind effect flips, the recency-weighted model adapts faster."""
    old = simulated_table(START, 120, seed=2, wind_effect=-4.0)
    new = simulated_table(START + timedelta(days=120), 40, seed=3, wind_effect=4.0)
    table = pd.concat([old, new], ignore_index=True)
    errors = {}
    for half_life in (None, 10):
        model = QuantileGbm("gbm", gbm_config(half_life))
        error = []
        for offset in range(150, 155):
            data = model_input(table, START + timedelta(days=offset))
            forecast = model.predict(data)["SE3"]
            error.append(np.abs(np.array(forecast.p50) - data.zone_rows("SE3")["y"]).mean())
        errors[half_life] = np.mean(error)
    assert errors[10] < errors[None]


def test_sort_quantiles() -> None:
    forecast = sort_quantiles(np.full(24, 3.0), np.full(24, 1.0), np.full(24, 2.0))
    assert (forecast.p10[0], forecast.p50[0], forecast.p90[0]) == (1.0, 2.0, 3.0)


def test_zone_forecast_rejects_bad_values() -> None:
    with pytest.raises(ValueError):
        ZoneForecast(p50=(1.0,) * 23)
    with pytest.raises(ValueError):
        ZoneForecast(p50=(float("nan"),) * 24)


def test_ensemble_mean_and_missing_member() -> None:
    lear = {zone: ZoneForecast(p50=(10.0,) * 24) for zone in zones()}
    gbm = {
        zone: ZoneForecast(p50=(20.0,) * 24, p10=(5.0,) * 24, p90=(30.0,) * 24) for zone in zones()
    }
    combined = ensemble.combine({"lear_v1": lear, "gbm_v1": gbm}, ["lear_v1", "gbm_v1"])
    assert combined["SE3"].p50 == (15.0,) * 24
    assert combined["SE3"].p10 is None
    with pytest.raises(MissingInput, match="gbm_v1"):
        ensemble.combine({"lear_v1": lear, "gbm_v1": None}, ["lear_v1", "gbm_v1"])


def test_registry_is_consistent() -> None:
    assert registry.check_registry() == []
    entries = registry.load_registry()
    assert len({e.model_id for e in entries}) == len(entries)
    for entry in entries:
        if entry.config()["kind"] in registry.MODEL_CLASSES:
            model = registry.build_model(entry)
            assert model.has_intervals == entry.has_intervals


def test_gbm_twins_differ_only_in_recency_weights() -> None:
    by_id = {e.model_id: e.config() for e in registry.load_registry()}
    base, adaptive = by_id["gbm_v1"], by_id["gbm_adaptive_v1"]
    assert {k for k in base if base[k] != adaptive.get(k)} == {"model_id", "half_life_days"}
    assert adaptive["half_life_days"] == 60


def test_lear_skips_windows_with_gaps(table) -> None:
    day = START + timedelta(days=100)
    data = model_input(table, day)
    last_known = data.history["target_day"].max()

    def with_gaps(first_offset: int, last_offset: int) -> ModelInput:
        history = data.history.copy()
        days = history["target_day"]
        older = (days >= last_known - timedelta(days=last_offset)) & (
            days <= last_known - timedelta(days=first_offset)
        )
        every_third = days.map(lambda d: d.toordinal() % 3 == 0)
        history.loc[older & every_third, "temp"] = np.nan
        return ModelInput(day, data.issue_time_utc, data.target_rows, history)

    lear = Lear("lear_v1", LEAR_CONFIG)
    # gaps only in days 57-83 back: the 84-day window drops below 90%, the 56-day one is intact
    assert [f.window_days for f in lear.fit_windows(with_gaps(56, 83), "SE3")] == [56]
    with pytest.raises(MissingInput, match="covered"):
        lear.fit_windows(with_gaps(0, 83), "SE3")


def test_lear_window_diagnostics(table) -> None:
    data = model_input(table, START + timedelta(days=100))
    fits = Lear("lear_v1", LEAR_CONFIG).fit_windows(data, "SE3")
    assert [f.window_days for f in fits] == [56, 84]
    for fit in fits:
        assert fit.p50.shape == (24,)
        assert fit.selected_inputs.shape == (24,)
        assert 0 < fit.selected_inputs.mean() < 107  # the lasso keeps some inputs, not all
        assert fit.training_days >= 0.9 * fit.window_days


def test_tuning_choice_prefers_the_simplest_setting_within_one_percent() -> None:
    from spf.models import tuning

    results = pd.DataFrame(
        [
            {
                "n_estimators": 600,
                "learning_rate": 0.03,
                "num_leaves": 63,
                "min_child_samples": 20,
                "mean_pinball": 10.00,
            },
            {
                "n_estimators": 600,
                "learning_rate": 0.06,
                "num_leaves": 15,
                "min_child_samples": 20,
                "mean_pinball": 10.08,
            },
            {
                "n_estimators": 300,
                "learning_rate": 0.06,
                "num_leaves": 15,
                "min_child_samples": 60,
                "mean_pinball": 10.09,
            },
            {
                "n_estimators": 300,
                "learning_rate": 0.03,
                "num_leaves": 15,
                "min_child_samples": 20,
                "mean_pinball": 10.50,
            },
        ]
    )
    chosen = tuning.choose(results)
    # within 1% of 10.00: rows 1-3; fewest leaves (15), then fewest trees (300) -> row 3
    assert (chosen["num_leaves"], chosen["n_estimators"], chosen["mean_pinball"]) == (
        15,
        300,
        10.09,
    )
    section = tuning.card_section({1: results}, chosen, date(2024, 3, 15), "test")
    assert "`num_leaves=15`" in section and section.count("| yes |") == 1
