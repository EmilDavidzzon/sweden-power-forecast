"""The walk-forward backtest, its report and the shift test, on recorded fixtures only."""

import dataclasses
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
import yaml

from spf.config import zones
from spf.data import features, processed
from spf.eval import backtest_report, metrics
from spf.models import registry
from spf.models.base import ModelInput
from spf.models.lear import Lear
from spf.pipeline import backtest

from .synthetic import simulated_table

START, END = date(2026, 11, 30), date(2026, 12, 2)
HISTORY_START = date(2026, 10, 2)  # the recorded fixtures start in October 2026
EXPECTED = {"naive_d7", "naive_sd", "lear_v1", "gbm_v1", "gbm_adaptive_v1", "ensemble_v1"}


def rebuilt(data_root):
    processed.rebuild_prices(data_root)
    processed.rebuild_weather(data_root)
    return data_root


def test_claude_and_external_are_never_backtested() -> None:
    entries = backtest.backtest_entries()
    assert {e.model_id for e in entries} == EXPECTED  # hard rule 7
    assert entries[-1].model_id == "ensemble_v1"  # after its members


@pytest.mark.usefixtures("small_gbm")
def test_backtest_runs_the_live_path_and_writes_a_labelled_report(data_root) -> None:
    root = rebuilt(data_root)
    main = backtest.run(START, END, root=root, history_start=HISTORY_START)
    shift = backtest.run(END, END, root=root, weather_lag_days=1, history_start=HISTORY_START)
    assert [d.target_day for d in main.days] == [START, date(2026, 12, 1), END]
    for day in main.days:
        assert day.issue_time == features.nominal_issue_time(day.target_day)  # 08:00 UTC on D
        assert set(day.statuses) == EXPECTED
        assert day.statuses["naive_d7"] == "ok" and day.statuses["gbm_v1"] == "ok"
        assert "failed" not in day.statuses.values()
    assert main.days[-1].weather_source == "single_run"  # the recorded 2026-12-01 00 UTC run
    assert shift.label == backtest.SHIFT and shift.days[0].weather_source == "missing"

    paths = backtest.write([main, shift], root)
    forecasts = pd.read_parquet(paths["forecasts"])
    assert set(forecasts["run"]) == {backtest.MAIN, backtest.SHIFT}
    se3 = forecasts[(forecasts["run"] == backtest.MAIN) & (forecasts["zone"] == "SE3")]
    assert se3.groupby(["model_id", "target_day"]).size().eq(24).all()
    assert se3["y"].notna().all()  # the truth is attached for scoring
    assert "lear_windows" not in paths  # one month of weather covers no LEAR window

    report = backtest_report.build(root)
    md, js = backtest_report.write(report, root)
    text = md.read_text()
    assert backtest_report.STATEMENT in text
    assert "`gbm_adaptive_v1`" in text and "claude_v1` (hard rule 7)" in text
    assert "Fewer than 30 common days" in text  # no tests below 30 common days
    assert all(row["n"] >= 1 for row in report["summary"])
    assert js.exists() and md.parent == backtest.backtest_dir(root)  # only in backtest/


def test_parallel_workers_give_identical_forecasts(data_root) -> None:
    root = rebuilt(data_root)
    one = backtest.run(END, END, root=root, history_start=HISTORY_START)
    two = backtest.run(END, END, root=root, workers=2, history_start=HISTORY_START)
    pd.testing.assert_frame_equal(backtest.forecast_rows(one), backtest.forecast_rows(two))


def test_leakage_stops_the_backtest_instead_of_failing_one_model(data_root, monkeypatch) -> None:
    root = rebuilt(data_root)
    prices, weather = features.load_inputs(root)
    issue = features.nominal_issue_time(END)
    table = features.build_table(END - timedelta(days=1), END - timedelta(days=1), prices, weather)
    leaked = weather.choose(END, issue).rows.copy()
    leaked["available_at_utc"] = issue + timedelta(hours=1)
    monkeypatch.setattr(
        features.WeatherIndex,
        "choose",
        lambda self, day, at: features.WeatherChoice("single_run", None, leaked),
    )
    with pytest.raises(features.LeakageError):
        backtest.forecast_day(END, issue, backtest.backtest_entries(), prices, weather, table, root)


def small_lear(tmp_path) -> registry.RegistryEntry:
    entry = next(e for e in registry.load_registry() if e.model_id == "lear_v1")
    config = entry.config() | {"calibration_windows_days": [14, 28]}
    path = tmp_path / "lear_small.yaml"
    path.write_text(yaml.safe_dump(config))
    return dataclasses.replace(entry, config_path=str(path))


def test_lear_windows_are_kept_for_diagnostics(tmp_path) -> None:
    table = simulated_table(date(2025, 6, 1), 40)
    target = date(2025, 7, 10)
    issue = features.nominal_issue_time(target)
    data = ModelInput(
        target, issue, table[table["target_day"] == target], features.training_rows(table, issue)
    )
    entry = small_lear(tmp_path)
    model = registry.build_model(entry)
    forecast = model.predict(data)
    assert isinstance(model, Lear) and set(model.last_fits) == set(zones())
    fits = model.last_fits["SE3"]
    assert [f.window_days for f in fits] == [14, 28]
    np.testing.assert_allclose(np.mean([f.p50 for f in fits], axis=0), forecast["SE3"].p50)
    assert all(0 <= f.selected_inputs.mean() <= backtest_report.LEAR_INPUTS for f in fits)

    day = backtest.DayResult(target, issue, "single_run", {}, {}, {}, model.last_fits)
    rows = backtest.lear_window_rows(
        backtest.BacktestRun("backtest", target, target, 0, 1, 0.0, [day])
    )
    assert len(rows) == 4 * 2 * 24  # zones x windows x hours


def test_lear_window_table_by_hand() -> None:
    day1, day2 = date(2025, 7, 1), date(2025, 7, 2)
    windows = pd.DataFrame(
        [
            # window 56 is off by 2 on day 1 and by 4 on day 2; window 728 is exact
            {
                "zone": "SE3",
                "target_day": d,
                "window_days": w,
                "training_days": t,
                "selected_inputs": s,
                "hour": h,
                "p50": 50 + e,
                "y": 50.0,
            }
            for d, e56 in ((day1, 2.0), (day2, 4.0))
            for w, t, s, e in ((56, 56, 2.0, e56), (728, 700, 30.0, 0.0))
            for h in range(24)
        ]
    )
    daily = pd.DataFrame(
        [
            {"model_id": "lear_v1", "zone": "SE3", "target_day": day1, "mae": 1.0},
            {"model_id": "lear_v1", "zone": "SE3", "target_day": day2, "mae": 2.0},
        ]
    )
    table = backtest_report.lear_windows(windows, daily).set_index(["zone", "window_days"])
    short = table.loc[("SE3", 56)]
    assert (short["n"], short["window_mae"], short["lear_v1_mae"]) == (2, 3.0, 1.5)
    assert short["flag_almost_nothing"] and not table.loc[("SE3", 728), "flag_almost_nothing"]
    assert table.loc[("all", 728), "training_days"] == 700


def test_shift_test_and_gbm_intervals_by_hand() -> None:
    def row(run, model, day, mae, coverage=None, width=None):
        return {
            "run": run,
            "model_id": model,
            "zone": "SE3",
            "target_day": day,
            "mae": mae,
            "coverage": coverage,
            "interval_width": width,
        }

    july, august = date(2025, 7, 31), date(2025, 8, 1)
    daily = pd.DataFrame(
        [
            row(backtest.MAIN, "gbm_v1", july, 10.0, 0.75, 40.0),
            row(backtest.MAIN, "gbm_v1", august, 20.0, 0.85, 60.0),
            row(backtest.SHIFT, "gbm_v1", august, 22.0, 0.80, 60.0),
        ]
    )
    shift = backtest_report.shift_test(daily).set_index(["model_id", "zone"])
    assert shift.loc[("gbm_v1", "SE3"), "n"] == 1  # only the common day counts
    assert shift.loc[("gbm_v1", "SE3"), "change"] == pytest.approx(0.10)
    intervals = backtest_report.gbm_intervals(daily[daily["run"] == backtest.MAIN])
    overall = intervals.set_index(["model_id", "month", "zone"]).loc[("gbm_v1", "overall", "SE3")]
    assert (overall["coverage"], overall["width"], overall["n"]) == (pytest.approx(0.8), 50.0, 2)


def test_daily_scores_use_the_live_metrics_and_skip_unknown_truth() -> None:
    day = date(2025, 7, 2)
    hourly = pd.DataFrame(
        [
            {
                "zone": "SE3",
                "delivery_day": d,
                "hour_start_utc": pd.Timestamp(d) + pd.Timedelta(hours=h),
                "eur_mwh": 40.0 + h,
            }
            for d in (day - timedelta(days=1), day)
            for h in range(24)
        ]
    )
    truth = 40.0 + np.arange(24)
    forecasts = pd.DataFrame(
        [
            {
                "run": "backtest",
                "model_id": "gbm_v1",
                "zone": "SE3",
                "target_day": d,
                "hour": h,
                "p10": 30.0,
                "p50": 45.0,
                "p90": 60.0,
                "y": truth[h] if d == day else np.nan,
            }
            for d in (day, day + timedelta(days=1))
            for h in range(24)
        ]
    )
    scores = backtest_report.daily_scores(forecasts, hourly)
    assert list(scores["target_day"]) == [day]  # the day without truth is left out
    expected = metrics.score_day(
        truth, np.full(24, 45.0), np.full(24, 30.0), np.full(24, 60.0), truth
    )
    assert scores.iloc[0]["mae"] == pytest.approx(expected["mae"])
    assert scores.iloc[0]["coverage"] == pytest.approx(expected["coverage"])
