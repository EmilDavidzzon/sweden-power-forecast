from datetime import UTC, date, datetime, timedelta

import httpx
import pandas as pd
import pytest

from spf import timeutil
from spf.config import locations
from spf.data import coverage, processed
from spf.data.store import RawResponse, raw_path, save_raw
from spf.data.validate import check_day, cross_check
from spf.sources import elpris, entsoe, openmeteo

from .conftest import FIXTURES, load_fixture

FETCHED = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def put_elpris(root, day: date, zone: str, body: list | None = None) -> None:
    body = body if body is not None else load_fixture(f"elprisetjustnu/{day}_{zone}.json")
    raw = RawResponse(elpris.SOURCE, elpris.url_for(day, zone), FETCHED, 200, body)
    save_raw(raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root), raw)


def put_entsoe(root, day: date, zone: str) -> None:
    xml = (FIXTURES / "entsoe" / f"synthetic_A44_{day}_{zone}.xml").read_text(encoding="utf-8")
    raw = RawResponse(entsoe.SOURCE, entsoe.API_URL, FETCHED, 200, xml)
    save_raw(raw_path(entsoe.SOURCE, f"{day:%Y}/{day}_{zone}", root), raw)


def put_weather(root) -> None:
    base = openmeteo._location_params(locations())
    run = datetime(2026, 12, 1, tzinfo=UTC)
    single_url = httpx.URL(
        openmeteo.SINGLE_RUNS_URL, params=base | {"run": "2026-12-01T00:00", "forecast_days": "3"}
    )
    single = RawResponse(
        openmeteo.SOURCE_SINGLE_RUNS,
        str(single_url),
        FETCHED,
        200,
        load_fixture("openmeteo/single_run_2026-12-01T00Z.json"),
    )
    save_raw(raw_path(openmeteo.SOURCE_SINGLE_RUNS, openmeteo.single_run_key(run), root), single)
    previous_url = httpx.URL(
        openmeteo.PREVIOUS_RUNS_URL,
        params=base | {"start_date": "2026-11-28", "end_date": "2026-11-30"},
    )
    previous = RawResponse(
        openmeteo.SOURCE_PREVIOUS_RUNS,
        str(previous_url),
        FETCHED,
        200,
        load_fixture("openmeteo/previous_runs_2026-11-28_2026-11-30.json"),
    )
    save_raw(raw_path(openmeteo.SOURCE_PREVIOUS_RUNS, "2026/2026-11-28_2026-11-30", root), previous)


@pytest.fixture
def price_root(tmp_path):
    for day in (date(2026, 12, 2), date(2026, 10, 25), date(2025, 9, 30)):
        put_elpris(tmp_path, day, "SE3")
        put_entsoe(tmp_path, day, "SE3")
    put_entsoe(tmp_path, date(2025, 10, 1), "SE3")  # ENTSO-E only
    return tmp_path


def test_results_available_time() -> None:
    assert timeutil.results_available_utc(date(2026, 12, 3)) == datetime(
        2026, 12, 2, 13, tzinfo=UTC
    )
    assert timeutil.results_available_utc(date(2026, 7, 1)) == datetime(2026, 6, 30, 12, tzinfo=UTC)


def test_elprisetjustnu_is_the_truth_and_entsoe_only_a_cross_check(price_root) -> None:
    tables = processed.rebuild_prices(price_root)
    used = tables.checks[tables.checks["used"]].set_index("delivery_day")["source"].to_dict()
    assert used[date(2026, 12, 2)] == "elprisetjustnu"
    assert set(used.values()) == {"elprisetjustnu"}
    assert date(2025, 10, 1) not in used  # ENTSO-E alone is never the truth (not open for re-use)
    assert date(2025, 10, 1) not in set(tables.hourly["delivery_day"])
    both = tables.checks.dropna(subset=["cross_check_max_abs_diff"])
    assert len(both) == 6  # three days, two sources each
    # the ENTSO-E fixtures carry made-up prices, so the recorded difference is large and exact
    day = date(2026, 12, 2)
    ours = {
        p.start_utc: p.eur_mwh
        for p in elpris.parse_periods(load_fixture(f"elprisetjustnu/{day}_SE3.json"))
    }
    xml = (FIXTURES / "entsoe" / f"synthetic_A44_{day}_SE3.xml").read_text(encoding="utf-8")
    theirs = {p.start_utc: p.eur_mwh for p in entsoe.parse_day_ahead(xml)}
    expected = max(abs(ours[k] - theirs[k]) for k in ours)
    recorded = both[both["delivery_day"] == day]["cross_check_max_abs_diff"]
    assert recorded.tolist() == pytest.approx([expected] * 2) and expected > 0.01
    assert (processed.processed_dir(price_root) / "prices_hourly.parquet").exists()


def test_hourly_target_is_the_mean_of_quarter_hours(price_root) -> None:
    tables = processed.rebuild_prices(price_root)
    day = date(2026, 12, 2)
    hourly = tables.hourly[tables.hourly["delivery_day"] == day]
    assert len(hourly) == 24
    assert set(hourly["n_periods"]) == {4}
    quarters = [
        p.eur_mwh for p in elpris.parse_periods(load_fixture(f"elprisetjustnu/{day}_SE3.json"))
    ]
    assert hourly["eur_mwh"].iloc[0] == pytest.approx(sum(quarters[:4]) / 4)
    assert hourly["available_at_utc"].iloc[0] == pd.Timestamp("2026-12-01T13:00Z")


def test_dst_and_hourly_days(price_root) -> None:
    hourly = processed.rebuild_prices(price_root).hourly
    autumn = hourly[hourly["delivery_day"] == date(2026, 10, 25)]
    assert len(autumn) == 25
    assert autumn["hour_local"].tolist().count("02:00") == 2
    assert autumn["canonical_hour"].tolist()[:5] == [0, 1, 2, 2, 3]
    old = hourly[hourly["delivery_day"] == date(2025, 9, 30)]
    assert len(old) == 24
    assert set(old["n_periods"]) == {1}


def test_invalid_day_is_not_replaced_by_entsoe(tmp_path) -> None:
    day = date(2026, 12, 2)
    body = load_fixture(f"elprisetjustnu/{day}_SE3.json")
    put_elpris(tmp_path, day, "SE3", body[:-1])  # one quarter-hour missing
    put_entsoe(tmp_path, day, "SE3")
    checks = processed.rebuild_prices(tmp_path).checks.set_index("source")
    assert not checks.loc["elprisetjustnu", "ok"]
    assert "95 periods, expected 96" in checks.loc["elprisetjustnu", "issues"]
    assert checks.loc["entsoe", "ok"] and not checks["used"].any()  # the day stays missing
    assert pd.isna(checks.loc["entsoe", "cross_check_max_abs_diff"])  # periods differ


def test_day_with_an_extreme_but_possible_price_is_used_unchanged(tmp_path) -> None:
    """The auction has allowed -600 EUR/MWh since May 2026; such a day must count."""
    day = date(2026, 12, 2)
    body = load_fixture(f"elprisetjustnu/{day}_SE3.json")
    body[8:12] = [period | {"EUR_per_kWh": -0.55} for period in body[8:12]]  # 02:00 to 03:00
    put_elpris(tmp_path, day, "SE3", body)
    tables = processed.rebuild_prices(tmp_path)
    assert tables.checks["ok"].all() and tables.checks["used"].all()
    assert tables.hourly["eur_mwh"].min() == -550


@pytest.mark.parametrize("price", [-1000.01, 5000.01])
def test_price_far_beyond_the_auction_limits_is_broken_data(price: float) -> None:
    day = date(2025, 9, 30)
    first, *rest = elpris.parse_periods(load_fixture(f"elprisetjustnu/{day}_SE3.json"))
    broken = type(first)(first.start_utc, first.end_utc, price, 0, 0)
    assert "outside [-1000, 5000]" in check_day([broken, *rest], day, "SE3", "x").issues[0]


def test_check_day_reports_bad_values() -> None:
    day = date(2025, 9, 30)
    periods = elpris.parse_periods(load_fixture(f"elprisetjustnu/{day}_SE3.json"))
    assert check_day(periods, day, "SE3", "x").ok
    nan = [
        *periods[:5],
        type(periods[5])(periods[5].start_utc, periods[5].end_utc, float("nan"), 0, 0),
    ]
    assert any("non-finite" in i for i in check_day(nan + periods[6:], day, "SE3", "x").issues)
    spike = [type(periods[0])(periods[0].start_utc, periods[0].end_utc, 9999.0, 0, 0)]
    assert any("outside" in i for i in check_day(spike + periods[1:], day, "SE3", "x").issues)
    duplicate = [periods[0], *periods[:-1]]
    assert any("duplicate" in i for i in check_day(duplicate, day, "SE3", "x").issues)


def test_weather_table_has_availability_times(tmp_path) -> None:
    put_weather(tmp_path)
    weather = processed.rebuild_weather(tmp_path)
    single = weather[weather["source"] == processed.WEATHER_SINGLE_RUN]
    assert len(single) == 17 * 72
    assert set(single["location_id"]) == {loc.id for loc in locations()}
    assert (single["available_at_utc"] == pd.Timestamp("2026-12-01T06:00Z")).all()
    previous = weather[weather["source"] == processed.WEATHER_PREVIOUS_DAY2]
    lag = previous["valid_time_utc"] - previous["available_at_utc"]
    assert (lag == timedelta(hours=39)).all()


def test_coverage_lists_gaps(price_root) -> None:
    put_weather(price_root)
    checks = processed.rebuild_prices(price_root).checks
    weather = processed.rebuild_weather(price_root)
    prices, gaps = coverage.price_coverage(checks, date(2026, 12, 1), date(2026, 12, 2))
    assert prices.loc[0, "SE3"] == 1
    assert "prices SE3 2026-12-01" in gaps
    runs, weather_gaps = coverage.weather_coverage(weather, date(2026, 11, 30), date(2026, 12, 1))
    assert runs["00 UTC runs"].sum() == 1
    assert "weather run 2026-11-30 (target day 2026-12-01)" in weather_gaps
    report = coverage.coverage_report(checks, weather, date(2026, 12, 1), date(2026, 12, 2))
    assert "## Gaps" in report


def test_cross_check_by_hand() -> None:
    periods = elpris.parse_periods(load_fixture("elprisetjustnu/2025-09-30_SE3.json"))
    assert cross_check(periods, periods) == 0.0
    assert cross_check(periods, periods[:-1]) is None  # different periods: not comparable


def test_coverage_counts_each_cross_checked_zone_day_once() -> None:
    day = date(2026, 12, 2)
    checks = pd.DataFrame(
        {
            "zone": ["SE3", "SE3"],
            "delivery_day": [day, day],
            "source": ["elprisetjustnu", "entsoe"],
            "n_periods": [96, 96],
            "ok": [True, True],
            "used": [True, False],
            "cross_check_max_abs_diff": [0.0, 0.0],
            "issues": ["", ""],
        }
    )
    report = coverage.coverage_report(checks, pd.DataFrame(), day, day)
    assert "1 zone-days compared; largest difference 0.0000 EUR/MWh" in report
