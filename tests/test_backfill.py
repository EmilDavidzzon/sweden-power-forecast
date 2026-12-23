from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from spf import verify
from spf.data.store import RawResponse, load_raw, raw_path, save_raw
from spf.pipeline import backfill, forecast
from spf.sources import openmeteo

from .conftest import load_fixture


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start
        self.slept: list[float] = []

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)


def test_budget_waits_for_the_hourly_window() -> None:
    clock = FakeClock(datetime(2026, 12, 2, 10, tzinfo=UTC))
    budget = backfill.CallBudget(per_hour=40, per_day=1000, clock=clock, sleep=clock.sleep)
    assert budget.acquire(17)
    assert budget.acquire(17)
    assert budget.acquire(17)  # 51 > 40: waits until the first call is an hour old
    assert max(clock.slept) <= backfill.MAX_NAP_SECONDS  # short naps, clock re-read each time
    assert clock.now >= datetime(2026, 12, 2, 11, tzinfo=UTC)


def test_budget_keeps_under_the_minute_limit() -> None:
    clock = FakeClock(datetime(2026, 12, 3, 6, tzinfo=UTC))
    budget = backfill.CallBudget(per_minute=40, clock=clock, sleep=clock.sleep)
    assert budget.acquire(17) and budget.acquire(17)
    assert budget.acquire(17)  # 51 > 40 within a minute: waits until the first call is a minute old
    assert clock.now >= datetime(2026, 12, 3, 6, 1, tzinfo=UTC)
    assert clock.now < datetime(2026, 12, 3, 6, 2, tzinfo=UTC)


def test_budget_wait_survives_a_sleeping_laptop() -> None:
    """A nap that lasts hours (laptop asleep) ends the wait as soon as the clock is re-read."""
    clock = FakeClock(datetime(2026, 12, 2, 13, tzinfo=UTC))

    def asleep_for_the_night(seconds: float) -> None:
        clock.slept.append(seconds)
        clock.now += timedelta(hours=12)

    budget = backfill.CallBudget(per_hour=1000, per_day=30, clock=clock, sleep=asleep_for_the_night)
    assert budget.acquire(17)
    assert budget.acquire(17)  # daily budget spent: waits for 00:05 UTC
    assert len(clock.slept) == 1 and clock.now.date() == date(2026, 12, 3)


def test_budget_stops_or_waits_at_the_daily_limit() -> None:
    clock = FakeClock(datetime(2026, 12, 2, 22, tzinfo=UTC))
    stopping = backfill.CallBudget(per_hour=1000, per_day=30, wait=False, clock=clock)
    assert stopping.acquire(17)
    assert not stopping.acquire(17)

    waiting = backfill.CallBudget(per_hour=1000, per_day=30, clock=clock, sleep=clock.sleep)
    assert waiting.acquire(17)
    assert waiting.acquire(17)  # resumes after midnight UTC
    assert clock.now.date() == date(2026, 12, 3)


class FakeOpenMeteo:
    """Serves the recorded single run for every requested run time, except ``missing`` days."""

    def __init__(self, missing: set[str] | None = None, status: int = 200) -> None:
        self.missing = missing or set()
        self.status = status
        self.runs: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        params = params or {}
        request = httpx.Request("GET", url, params=params)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": True}, request=request)
        if "run" in params:
            self.runs.append(params["run"])
            if params["run"][:10] in self.missing:
                body = {"error": True, "reason": "The requested model run is not available."}
                return httpx.Response(400, json=body, request=request)
        if "start_date" in params:
            body = load_fixture("openmeteo/previous_runs_2026-11-28_2026-11-30.json")
        else:
            body = load_fixture("openmeteo/single_run_2026-12-01T00Z.json")
        return httpx.Response(200, json=body, request=request)


def unlimited() -> backfill.CallBudget:
    return backfill.CallBudget(per_hour=10**9, per_day=10**9)


def test_weather_backfill_is_resumable(tmp_path) -> None:
    client = FakeOpenMeteo()
    first = backfill.backfill_weather(
        client, date(2026, 11, 28), date(2026, 11, 30), unlimited(), tmp_path
    )
    assert first.fetched == 3
    second = backfill.backfill_weather(
        client, date(2026, 11, 28), date(2026, 12, 1), unlimited(), tmp_path
    )
    assert (second.fetched, second.skipped) == (1, 3)
    assert client.runs[-1] == "2026-12-01T00:00"
    path = raw_path(openmeteo.SOURCE_SINGLE_RUNS, "2026/2026-12-01T00Z", tmp_path)
    assert load_raw(path).source == openmeteo.SOURCE_SINGLE_RUNS


def test_weather_backfill_starts_at_the_archive_start(tmp_path) -> None:
    client = FakeOpenMeteo()
    backfill.backfill_weather(client, date(2024, 3, 12), date(2024, 3, 14), unlimited(), tmp_path)
    assert client.runs == ["2024-03-14T00:00"]


def test_missing_run_is_filled_from_previous_runs(tmp_path) -> None:
    client = FakeOpenMeteo(missing={"2026-11-29"})
    summary = backfill.backfill_weather(
        client, date(2026, 11, 28), date(2026, 11, 30), unlimited(), tmp_path
    )
    assert summary.missing == ["2026-11-29"]
    filled = raw_path(openmeteo.SOURCE_PREVIOUS_RUNS, "2026/2026-11-29_2026-11-30", tmp_path)
    assert filled.exists()


def test_runs_that_must_stay_missing_are_never_fetched(tmp_path) -> None:
    """2026-12-10 and 2026-12-11: fetching them would change later training data."""
    client = FakeOpenMeteo()
    summary = backfill.backfill_weather(
        client, date(2026, 12, 9), date(2026, 12, 12), unlimited(), tmp_path
    )
    assert client.runs == ["2026-12-09T00:00", "2026-12-12T00:00"]
    assert (summary.fetched, summary.skipped, summary.missing) == (2, 2, [])  # no substitute either
    assert verify.weather_run_problems(tmp_path) == []


def test_a_dry_run_of_a_past_day_does_not_fetch_them(tmp_path) -> None:
    client = FakeOpenMeteo()
    assert not forecast.ingest_weather_run(client, tmp_path, date(2026, 12, 11))
    assert not forecast.ingest_weather_run(client, tmp_path, date(2026, 12, 12))
    assert client.runs == []


@pytest.mark.parametrize("day", ["2026-12-10", "2026-12-11"])
def test_verify_fails_if_one_of_them_appears(tmp_path, day) -> None:
    path = raw_path(openmeteo.SOURCE_SINGLE_RUNS, f"2026/{day}T00Z", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"")
    problems = [p for p in verify.verify(tmp_path) if "must stay missing" in p]
    assert len(problems) == 1 and day in problems[0]


def test_rate_limit_stops_the_backfill(tmp_path) -> None:
    summary = backfill.backfill_weather(
        FakeOpenMeteo(status=429), date(2026, 11, 28), date(2026, 11, 30), unlimited(), tmp_path
    )
    assert summary.stopped_early
    assert summary.fetched == 0


def test_budget_survives_a_restart(tmp_path) -> None:
    clock = FakeClock(datetime(2026, 12, 2, 10, tzinfo=UTC))
    state = tmp_path / "state.json"
    first = backfill.CallBudget(
        per_hour=10**6, per_day=40, wait=False, clock=clock, state_path=state
    )
    assert first.acquire(17) and first.acquire(17)  # 34 used today, saved at once
    restarted = backfill.CallBudget(
        per_hour=10**6, per_day=40, wait=False, clock=clock, state_path=state
    )
    assert restarted.used_today() == 34
    assert not restarted.acquire(17)  # would overshoot today's limit
    clock.now += timedelta(days=1)
    assert restarted.acquire(17)  # a new UTC day


def test_lost_state_is_rebuilt_from_raw_files(tmp_path) -> None:
    now = datetime.now(UTC)
    url = str(
        httpx.URL(
            openmeteo.SINGLE_RUNS_URL, params={"latitude": "1.00,2.00,3.00", "longitude": "1,2,3"}
        )
    )
    for hours_ago, key in ((2, "a"), (30, "b")):  # the second is older than a day
        raw = RawResponse(
            openmeteo.SOURCE_SINGLE_RUNS, url, now - timedelta(hours=hours_ago), 200, []
        )
        save_raw(raw_path(openmeteo.SOURCE_SINGLE_RUNS, key, tmp_path), raw)
    budget = backfill.persistent_budget(tmp_path, tmp_path / "state.json")
    assert budget.used_today() in (0, 3)  # 3 unless the call two hours ago was before midnight UTC
    assert sum(c for _, c in budget._spent) == 3
    assert (tmp_path / "state.json").exists()
