from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from spf import timeutil
from spf.config import locations, zones
from spf.data import calendar, features, processed

from .test_processed import put_weather

T = date(2026, 12, 2)  # covered by the recorded ECMWF run of 2026-12-01 00 UTC
ZONE_CODE = {"SE1": 1, "SE2": 2, "SE3": 3, "SE4": 4}


def price(zone: str, day: date, hour: int) -> float:
    """Synthetic but traceable test prices: zone, day of month and hour are readable."""
    return ZONE_CODE[zone] * 1000 + day.day * 10 + hour / 100


def synthetic_hourly(days: list[date]) -> pd.DataFrame:
    rows = []
    for zone in zones():
        for day in days:
            for hour in timeutil.delivery_hours(day):
                rows.append(
                    {
                        "zone": zone,
                        "delivery_day": day,
                        "hour_start_utc": pd.Timestamp(hour.start_utc),
                        "hour_local": hour.hour_local,
                        "canonical_hour": hour.canonical_hour,
                        "eur_mwh": price(zone, day, hour.canonical_hour),
                        "n_periods": 4,
                        "source": "test",
                        "available_at_utc": pd.Timestamp(timeutil.results_available_utc(day)),
                    }
                )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def prices() -> pd.DataFrame:
    days = [T - timedelta(days=k) for k in range(0, 15)]
    return features.daily_prices(synthetic_hourly(days))


@pytest.fixture(scope="module")
def weather(tmp_path_factory) -> features.WeatherIndex:
    root = tmp_path_factory.mktemp("raw")
    put_weather(root)
    return features.WeatherIndex(processed.rebuild_weather(root))


def test_rows_use_the_right_lags_and_truth(prices, weather) -> None:
    rows = features.build_rows(T, features.nominal_issue_time(T), prices, weather)
    assert len(rows) == 4 * 24
    se3 = rows[(rows["zone"] == "SE3")].set_index("canonical_hour")
    assert se3.loc[5, "price_d1"] == price("SE3", T - timedelta(days=1), 5)
    assert se3.loc[5, "price_d7"] == price("SE3", T - timedelta(days=7), 5)
    assert se3.loc[5, "p3_h0"] == price("SE3", T - timedelta(days=3), 0)
    assert se3.loc[5, "mean_d1_SE1"] == pytest.approx(
        np.mean([price("SE1", T - timedelta(days=1), h) for h in range(24)])
    )
    assert se3.loc[5, "y"] == price("SE3", T, 5)
    assert se3.loc[5, "y_available_at_utc"] == pd.Timestamp("2026-12-01T13:00Z")
    assert se3.loc[5, "weather_source"] == "single_run"
    assert se3.loc[5, "weather_run_init_utc"] == pd.Timestamp("2026-12-01T00:00Z")


def test_weather_is_population_weighted(prices, weather) -> None:
    rows = features.build_rows(T, features.nominal_issue_time(T), prices, weather)
    hour = pd.Timestamp(timeutil.delivery_hours(T)[10].start_utc)
    raw = weather.choose(T, features.nominal_issue_time(T)).rows
    raw = raw[raw["valid_time_utc"] == hour].set_index("location_id")["temperature_2m"]
    load = [loc for loc in locations() if loc.area == "SE3" and "load" in loc.roles]
    expected = sum(raw[loc.id] * loc.population for loc in load) / sum(
        loc.population for loc in load
    )
    se3 = rows[rows["zone"] == "SE3"].set_index("canonical_hour")
    assert se3.loc[10, "temp"] == pytest.approx(expected)
    assert se3.loc[10, "wind3"] == pytest.approx(min(se3.loc[10, "wind"], 25.0) ** 3)


def test_time_travel_inputs_after_issue_time_are_not_used(prices, weather) -> None:
    """SPEC.md 12(a): nothing public after the issue time is used."""
    early = datetime(
        2026, 11, 30, 12, 0, tzinfo=UTC
    )  # before T-1 prices (13:00) and the run (06:00 next day)
    rows = features.build_rows(T, early, prices, weather)
    assert rows["price_d1"].isna().all()  # prices of 1 Dec were published 30 Nov 13:00 UTC
    assert rows["price_d2"].notna().all()  # prices of 30 Nov were public on 29 Nov
    assert (rows["weather_source"] == "missing").all()
    assert rows["temp"].isna().all()


def test_leaked_weather_raises(prices, weather, monkeypatch) -> None:
    real_choice = weather.choose(T, features.nominal_issue_time(T))
    leaked = real_choice.rows.copy()
    leaked.loc[leaked.index[0], "available_at_utc"] = pd.Timestamp("2026-12-01T09:00Z")
    monkeypatch.setattr(
        features.WeatherIndex,
        "choose",
        lambda self, day, issue: features.WeatherChoice("single_run", None, leaked),
    )
    with pytest.raises(features.LeakageError, match="weather"):
        features.build_rows(T, features.nominal_issue_time(T), prices, weather)


def test_weather_lag_uses_the_forecast_public_a_day_earlier(prices, weather) -> None:
    """The shift test's input: the same prices, weather that was public 24 hours earlier."""
    issue = features.nominal_issue_time(T)
    live = features.build_rows(T, issue, prices, weather)
    lagged = features.build_rows(T, issue, prices, weather, weather_lag_days=1)
    assert (live["weather_run_init_utc"] == pd.Timestamp("2026-12-01T00:00Z")).all()
    pd.testing.assert_series_equal(live["price_d1"], lagged["price_d1"])
    earlier = weather.choose(T, issue - timedelta(days=1))
    if earlier is None:
        assert (lagged["weather_source"] == "missing").all() and lagged["temp"].isna().all()
    else:
        assert (earlier.rows["available_at_utc"] <= issue - timedelta(days=1)).all()
        assert (lagged["weather_source"] == earlier.source).all()


def test_assert_available() -> None:
    issue = datetime(2026, 12, 1, 8, tzinfo=UTC)
    features.assert_available([pd.Timestamp("2026-12-01T08:00Z")], issue, "ok")
    with pytest.raises(features.LeakageError):
        features.assert_available([pd.Timestamp("2026-12-01T08:00:01Z")], issue, "late")


def test_previous_runs_are_the_fallback(prices, weather) -> None:
    target = date(2026, 11, 29)  # no single run recorded, previous runs cover it
    choice = weather.choose(target, features.nominal_issue_time(target))
    assert choice is not None
    assert choice.source == "previous_runs_day2"
    assert (choice.rows["available_at_utc"] <= features.nominal_issue_time(target)).all()


def test_training_rows_only_include_public_truth(prices, weather) -> None:
    table = features.build_table(T - timedelta(days=1), T, prices, weather)
    at_t_minus_1 = datetime(2026, 11, 30, 13, 0, tzinfo=UTC)  # truth for 1 Dec just public
    rows = features.training_rows(table, at_t_minus_1)
    assert set(rows["target_day"]) == {T - timedelta(days=1)}
    assert len(features.training_rows(table, datetime(2026, 12, 1, 13, tzinfo=UTC))) == 2 * 96


def test_daily_prices_on_dst_days() -> None:
    spring, autumn = date(2026, 3, 29), date(2026, 10, 25)
    daily = features.daily_prices(synthetic_hourly([spring, autumn]))
    row = daily.loc[("SE3", spring)]
    assert row["p2"] == pytest.approx((price("SE3", spring, 1) + price("SE3", spring, 3)) / 2)
    assert np.isnan(row["y2"])  # filled for lags only, never a truth value
    assert daily.loc[("SE3", autumn), "y2"] == price("SE3", autumn, 2)


def test_calendar_flags() -> None:
    assert calendar.is_holiday(date(2026, 6, 19))  # Midsummer Eve
    assert calendar.is_holiday(date(2026, 12, 24))  # Christmas Eve
    assert not calendar.is_holiday(date(2026, 12, 31))  # New Year's Eve is not
    assert not calendar.is_holiday(date(2026, 1, 4))  # an ordinary Sunday
    assert calendar.is_bridge_day(date(2026, 5, 15))  # Friday after Ascension Day
    assert not calendar.is_bridge_day(date(2026, 5, 13))
    assert calendar.is_day_before_holiday(date(2026, 12, 23))
