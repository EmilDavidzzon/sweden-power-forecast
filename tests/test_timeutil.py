from datetime import UTC, date, datetime

import pytest

from spf import timeutil as tu


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


@pytest.mark.parametrize(
    ("delivery_day", "expected"),
    [
        (date(2026, 12, 9), utc(2026, 12, 8, 11)),  # winter, CET: 11:00 UTC
        (date(2026, 7, 1), utc(2026, 6, 30, 10)),  # summer, CEST: 10:00 UTC
        (date(2026, 3, 30), utc(2026, 3, 29, 10)),  # gate closure on the spring DST day
        (date(2026, 10, 26), utc(2026, 10, 25, 11)),  # gate closure on the autumn DST day
    ],
)
def test_gate_closure(delivery_day: date, expected: datetime) -> None:
    assert tu.gate_closure_utc(delivery_day) == expected


@pytest.mark.parametrize(
    ("day", "hours"),
    [
        (date(2026, 12, 9), 24),
        (date(2026, 3, 29), 23),
        (date(2026, 10, 25), 25),
        (date(2027, 3, 28), 23),
        (date(2027, 10, 31), 25),
    ],
)
def test_hours_in_day(day: date, hours: int) -> None:
    assert tu.hours_in_day(day) == hours


def test_normal_day_starts_at_local_midnight() -> None:
    hours = tu.delivery_hours(date(2026, 12, 9))
    assert hours[0].start_utc == utc(2026, 12, 8, 23)
    assert hours[0].hour_local == "00:00"
    assert [h.canonical_hour for h in hours] == list(range(24))


def test_spring_day_has_no_0200() -> None:
    hours = tu.delivery_hours(date(2026, 3, 29))
    labels = [h.hour_local for h in hours]
    assert "02:00" not in labels
    assert labels[:3] == ["00:00", "01:00", "03:00"]
    assert hours[2].start_utc == utc(2026, 3, 29, 1)


def test_autumn_day_repeats_0200() -> None:
    hours = tu.delivery_hours(date(2026, 10, 25))
    labels = [h.hour_local for h in hours]
    assert labels.count("02:00") == 2
    assert [h.canonical_hour for h in hours[:5]] == [0, 1, 2, 2, 3]
    assert hours[2].start_utc == utc(2026, 10, 25, 0)  # first 02:00 is CEST
    assert hours[3].start_utc == utc(2026, 10, 25, 1)  # second 02:00 is CET


@pytest.mark.parametrize(
    ("day", "periods"),
    [
        (date(2025, 9, 30), 24),  # last hourly day
        (date(2025, 10, 1), 96),  # first quarter-hour day
        (date(2026, 3, 29), 92),
        (date(2026, 10, 25), 100),
    ],
)
def test_periods_in_day(day: date, periods: int) -> None:
    assert tu.periods_in_day(day) == periods


@pytest.mark.parametrize(
    ("issue_time", "expected_target"),
    [
        (utc(2026, 12, 8, 6, 41), date(2026, 12, 9)),
        (utc(2026, 12, 8, 23, 30), date(2026, 12, 10)),  # already 00:30 local on 9 Dec
        (utc(2026, 6, 30, 22, 30), date(2026, 7, 2)),  # 00:30 CEST on 1 Jul
    ],
)
def test_target_day(issue_time: datetime, expected_target: date) -> None:
    assert tu.target_day(issue_time) == expected_target


def test_on_time_is_strictly_before_gate_closure() -> None:
    day = date(2026, 12, 9)
    assert tu.is_on_time(utc(2026, 12, 8, 10, 59, 59), day)
    assert not tu.is_on_time(utc(2026, 12, 8, 11, 0, 0), day)


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        tu.target_day(datetime(2026, 12, 8, 7))


def test_canonical_roundtrip_normal_day() -> None:
    day = date(2026, 12, 9)
    values = [float(i) for i in range(24)]
    assert tu.to_canonical(day, values) == values
    assert tu.from_canonical(day, values) == values


def test_canonical_25_hour_day() -> None:
    day = date(2026, 10, 25)
    local = [float(i) for i in range(25)]  # 02:00 values are 2.0 and 3.0
    canonical = tu.to_canonical(day, local)
    assert len(canonical) == 24
    assert canonical[2] == 2.5
    assert canonical[3] == 4.0
    back = tu.from_canonical(day, canonical)
    assert len(back) == 25
    assert back[2] == back[3] == 2.5


def test_canonical_23_hour_day() -> None:
    day = date(2026, 3, 29)
    local = [10.0, 20.0, 40.0, *[50.0] * 20]  # 00:00, 01:00, 03:00, ...
    canonical = tu.to_canonical(day, local)
    assert len(canonical) == 24
    assert canonical[2] == 30.0  # mean of 01:00 and 03:00, for lags only
    back = tu.from_canonical(day, canonical)
    assert back == local


def test_canonical_rejects_wrong_length() -> None:
    with pytest.raises(ValueError):
        tu.to_canonical(date(2026, 3, 29), [0.0] * 24)
    with pytest.raises(ValueError):
        tu.from_canonical(date(2026, 3, 29), [0.0] * 23)
