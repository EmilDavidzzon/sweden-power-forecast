"""The backtest comparison of conformal calibration options, on synthetic forecasts."""

from datetime import date

import pytest

from spf.eval import cqr_compare

from .test_conformal import history


def test_simulated_launches_leave_room_for_seed_and_warm_up() -> None:
    launches = cqr_compare.simulated_launches(date(2025, 7, 1), date(2025, 12, 31))
    # first with a full 56-day seed, then every 28 days while 56 warm-up days fit
    assert launches == [date(2025, 8, 26), date(2025, 9, 23), date(2025, 10, 21)]


def by(frame, **keys):
    for name, value in keys.items():
        frame = frame[frame[name] == value]
    assert len(frame) == 1, keys
    return frame.iloc[0]


def test_overconfident_intervals_are_widened_and_seed_starts_on_launch_day() -> None:
    result = cqr_compare.compare_model(history(200, half_width=3.0, noise=10.0))
    steady = result["steady_state"]
    raw = by(steady, zone="all", variant="uncalibrated")
    calibrated = by(steady, zone="all", variant="calibrated")
    assert raw["coverage"] < 0.3 and 0.75 < calibrated["coverage"] < 0.85
    assert calibrated["width"] > raw["width"] and calibrated["pinball"] < raw["pinball"]
    assert calibrated["q_negative"] == 0.0  # every adjustment widened
    assert raw["n"] == 200 - 56  # days with a full window, one zone

    warmup = result["warmup"]
    first = {
        v: by(warmup, phase="days 1-28", zone="SE3", variant=v)
        for v in ("uncalibrated", "A: 28-day minimum", "B: 56-day seed")
    }
    assert (
        first["A: 28-day minimum"]["coverage"] == first["uncalibrated"]["coverage"]
    )  # no window yet
    assert 0.7 < first["B: 56-day seed"]["coverage"] < 0.9  # the seed calibrates from day one
    later = by(warmup, phase="days 29-56", zone="SE3", variant="A: 28-day minimum")
    assert 0.7 < later["coverage"] < 0.9
    assert first["uncalibrated"]["n"] == 28 * len(result["launches"])


def test_too_wide_intervals_are_narrowed() -> None:
    result = cqr_compare.compare_model(history(120, half_width=30.0, noise=5.0))
    calibrated = by(result["steady_state"], zone="SE3", variant="calibrated")
    raw = by(result["steady_state"], zone="SE3", variant="uncalibrated")
    assert calibrated["q_negative"] == 1.0 and calibrated["width"] < raw["width"]
    assert calibrated["coverage"] == pytest.approx(0.8, abs=0.06)


def test_short_backtests_report_no_comparison() -> None:
    result = cqr_compare.compare_model(history(20, half_width=3.0, noise=10.0))
    assert result["steady_state"].empty and result["warmup"].empty
    lines = cqr_compare.markdown({"gbm_v1": result})
    assert any("Too short" in line for line in lines)
    assert cqr_compare.to_json({"gbm_v1": result})["gbm_v1"]["simulated_launches"] == []
