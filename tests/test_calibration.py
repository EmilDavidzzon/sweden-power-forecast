"""Live conformal calibration (option A): warm-up, the window rules, and the forecast files."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from spf import timeutil, verify
from spf.config import zones
from spf.data import processed
from spf.models import conformal, registry
from spf.models.base import ZoneForecast
from spf.pipeline import calibration, forecast

from .conftest import Offline

CONFIG = {"window_days": 56, "min_days": 28, "alpha": 0.2}
TARGET = date(2026, 12, 2)
ISSUE = datetime(2026, 12, 1, 6, 42, tzinfo=UTC)


def write_forecast(root: Path, day: date, status: str = "ok", on_time: bool = True) -> None:
    """A gbm_v1 file with the raw interval [40, 60] in every zone and hour."""
    hours = [
        {
            "hour_start_utc": f"{hour.start_utc:%Y-%m-%dT%H:%M:%SZ}",
            "p10": 40.0,
            "p50": 50.0,
            "p90": 60.0,
            "p10_raw": 40.0,
            "p90_raw": 60.0,
        }
        for hour in timeutil.delivery_hours(day)
    ]
    path = root / "forecasts" / day.isoformat() / "gbm_v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"status": status, "on_time": on_time, "zones": {z: hours for z in zones()}}
    path.write_text(json.dumps(document))


def truth(days: list[date], se3: float = 70.0, others: float = 50.0) -> pd.DataFrame:
    """Hourly truth: SE3 always above the interval, the other zones inside it."""
    rows = []
    for day in days:
        for hour in timeutil.delivery_hours(day):
            for zone in zones():
                rows.append(
                    {
                        "zone": zone,
                        "hour_start_utc": pd.Timestamp(hour.start_utc),
                        "eur_mwh": se3 if zone == "SE3" else others,
                        "available_at_utc": pd.Timestamp(timeutil.results_available_utc(day)),
                    }
                )
    return pd.DataFrame(rows)


def flat_forecast() -> dict[str, ZoneForecast]:
    return {z: ZoneForecast(p50=(50.0,) * 24, p10=(40.0,) * 24, p90=(60.0,) * 24) for z in zones()}


def days_before(target: date, n: int) -> list[date]:
    return [target - timedelta(days=k) for k in range(n, 0, -1)]


def test_no_adjustment_during_the_warm_up(tmp_path) -> None:
    days = days_before(TARGET, 27)
    for day in days:
        write_forecast(tmp_path, day)
    result = calibration.calibrate(
        "gbm_v1", CONFIG, flat_forecast(), TARGET, ISSUE, truth(days), tmp_path
    )
    assert result.zones["SE3"] == calibration.ZoneCalibration(days=27, q=None)
    assert result.forecast == result.raw  # day 28 of 28: still the model's own interval
    assert result.record()["zones"]["SE3"] == {"days": 27, "q": None}


def test_adjustment_after_28_live_days_by_hand(tmp_path) -> None:
    days = days_before(TARGET, 30)
    for day in days:
        write_forecast(tmp_path, day)
    result = calibration.calibrate(
        "gbm_v1", CONFIG, flat_forecast(), TARGET, ISSUE, truth(days), tmp_path
    )
    # SE3: every score is 70 - 60 = 10, so q = 10 and the interval widens to [30, 70]
    assert result.zones["SE3"] == calibration.ZoneCalibration(days=30, q=10.0)
    assert result.forecast["SE3"].p10 == (30.0,) * 24 and result.forecast["SE3"].p90 == (70.0,) * 24
    # SE1: every score is max(40 - 50, 50 - 60) = -10; narrowing stops at P50
    assert result.zones["SE1"].q == -10.0
    assert result.forecast["SE1"].p10 == (50.0,) * 24 and result.forecast["SE1"].p90 == (50.0,) * 24
    assert result.forecast["SE3"].p50 == result.raw["SE3"].p50
    assert result.raw["SE3"].p10 == (40.0,) * 24  # the raw interval is kept


def test_only_official_forecasts_and_public_truth_count(tmp_path) -> None:
    days = days_before(TARGET, 31)
    for day in days[:28]:
        write_forecast(tmp_path, day)
    write_forecast(tmp_path, days[28], on_time=False)  # late: left out
    write_forecast(tmp_path, days[29], status="failed")  # failed: left out
    prices = truth(days)
    first = pd.Timestamp(timeutil.local_midnight_utc(days[0]))
    prices.loc[prices["hour_start_utc"] < first + pd.Timedelta(days=1), "available_at_utc"] = (
        pd.Timestamp(ISSUE) + pd.Timedelta(hours=1)  # this day's truth was not public yet
    )
    result = calibration.calibrate(
        "gbm_v1", CONFIG, flat_forecast(), TARGET, ISSUE, prices, tmp_path
    )
    assert result.zones["SE3"] == calibration.ZoneCalibration(days=27, q=None)


def test_files_older_than_the_window_are_ignored(tmp_path) -> None:
    days = days_before(TARGET, 90)
    for day in days:
        write_forecast(tmp_path, day)
    window = calibration.window(
        "gbm_v1", TARGET, ISSUE, truth(days), tmp_path, conformal.ConformalSettings()
    )
    assert window["target_day"].min() == TARGET - timedelta(days=56)
    assert window["target_day"].max() == TARGET - timedelta(days=1)


@pytest.mark.usefixtures("small_gbm")
def test_the_morning_job_writes_calibrated_gbm_files(data_root, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ENTSOE_API_TOKEN", raising=False)
    history = [date(2026, 11, 1) + timedelta(days=k) for k in range(30)]
    for day in history:
        write_forecast(data_root, day)  # gbm_v1 only: gbm_adaptive_v1 is still warming up
    out = tmp_path / "out"
    now = datetime(2026, 12, 4, tzinfo=UTC)  # a past day: the dry run simulates 08:00 UTC on D
    forecast.run_forecast(
        Offline(),
        now,
        target_day=TARGET,
        dry_run=True,
        only={"gbm_v1", "gbm_adaptive_v1", "naive_d7"},
        root=data_root,
        out_root=out,
        history_start=TARGET - timedelta(days=40),
    )
    folder = out / "forecasts" / TARGET.isoformat()
    gbm = json.loads((folder / "gbm_v1.json").read_text())
    adaptive = json.loads((folder / "gbm_adaptive_v1.json").read_text())
    naive = json.loads((folder / "naive_d7.json").read_text())

    hourly = processed.rebuild_prices(data_root).hourly
    se3 = hourly[(hourly["zone"] == "SE3") & hourly["delivery_day"].isin(history)]
    expected = conformal.adjustment(np.maximum(40.0 - se3["eur_mwh"], se3["eur_mwh"] - 60.0), 0.2)
    record = gbm["calibration"]
    assert record["min_days"] == 28 and record["zones"]["SE3"]["days"] == 30
    assert record["zones"]["SE3"]["q"] == pytest.approx(expected, abs=1e-3)
    hour = gbm["zones"]["SE3"][0]
    assert hour["p10"] == pytest.approx(min(hour["p10_raw"] - expected, hour["p50"]), abs=2e-3)
    assert hour["p90"] == pytest.approx(max(hour["p90_raw"] + expected, hour["p50"]), abs=2e-3)

    assert adaptive["calibration"]["zones"]["SE3"] == {"days": 0, "q": None}  # day 1 of 28
    assert all(h["p10"] == h["p10_raw"] for h in adaptive["zones"]["SE3"])
    assert "calibration" not in naive and "p10_raw" not in naive["zones"]["SE3"][0]
    assert verify.schema_problems(out) == []


def test_only_the_gbm_configs_calibrate() -> None:
    calibrated = {e.model_id for e in registry.load_registry() if "conformal" in e.config()}
    assert calibrated == {"gbm_v1", "gbm_adaptive_v1"}  # claude_v1's intervals stay its own
