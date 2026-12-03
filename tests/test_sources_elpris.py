import itertools
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from spf import timeutil
from spf.data import validate
from spf.sources import elpris


class FakeClient:
    def __init__(self, status_code: int, body: object = None) -> None:
        self.status_code = status_code
        self.body = body
        self.urls: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        self.urls.append(url)
        if self.body is None:
            return httpx.Response(
                self.status_code, text="<p>404: Data not found or not ready yet</p>"
            )
        return httpx.Response(self.status_code, json=self.body)


def test_url_and_raw_key() -> None:
    day = date(2025, 10, 1)
    assert (
        elpris.url_for(day, "SE3")
        == "https://www.elprisetjustnu.se/api/v1/prices/2025/10-01_SE3.json"
    )
    assert elpris.raw_key(day, "SE3") == "2025/2025-10-01_SE3"


@pytest.mark.parametrize(
    ("fixture", "day"),
    [
        ("elprisetjustnu/2026-12-02_SE3.json", date(2026, 12, 2)),
        ("elprisetjustnu/2025-09-30_SE3.json", date(2025, 9, 30)),
        ("elprisetjustnu/2026-10-25_SE3.json", date(2026, 10, 25)),
        ("elprisetjustnu/2026-03-29_SE1.json", date(2026, 3, 29)),
        ("elprisetjustnu/2024-10-27_SE3.json", date(2024, 10, 27)),
        ("elprisetjustnu/2025-10-26_SE3.json", date(2025, 10, 26)),
    ],
)
def test_parse_real_days_covers_the_delivery_day(fixture_body, fixture: str, day: date) -> None:
    periods = elpris.parse_periods(fixture_body(fixture))
    assert len(periods) == timeutil.periods_in_day(day)
    assert periods[0].start_utc == timeutil.local_midnight_utc(day)
    assert periods[-1].end_utc == timeutil.local_midnight_utc(day + timedelta(days=1))
    for previous, current in itertools.pairwise(periods):
        assert current.start_utc == previous.end_utc  # contiguous, no gaps
    assert validate.check_day(periods, day, "SE3", elpris.SOURCE).ok


@pytest.mark.parametrize(
    ("fixture", "index"),
    [("elprisetjustnu/2024-10-27_SE3.json", 2), ("elprisetjustnu/2025-10-26_SE3.json", 11)],
)
def test_wrong_time_end_before_the_clocks_go_back_is_not_used(
    fixture_body, fixture: str, index: int
) -> None:
    body = fixture_body(fixture)
    # The real response: this period's time_end is one hour too late.
    assert body[index]["time_end"].endswith("T03:00:00+01:00")
    assert body[index + 1]["time_start"].endswith("T02:00:00+01:00")
    periods = elpris.parse_periods(body)
    assert periods[index].end_utc == periods[index + 1].start_utc


def test_parse_still_shows_a_missing_period(fixture_body) -> None:
    body = fixture_body("elprisetjustnu/2026-12-02_SE3.json")
    del body[40]
    issues = validate.check_day(elpris.parse_periods(body), date(2026, 12, 2), "SE3", "x").issues
    assert "95 periods, expected 96" in issues
    assert "period length is not 0:15:00" in issues


def test_parse_converts_eur_per_kwh_to_eur_per_mwh(fixture_body) -> None:
    body = fixture_body("elprisetjustnu/2026-12-02_SE3.json")
    first = elpris.parse_periods(body)[0]
    assert first.start_utc == datetime(2026, 12, 1, 23, tzinfo=UTC)
    assert first.eur_mwh == round(body[0]["EUR_per_kWh"] * 1000, 3) == 99.06
    assert first.sek_kwh == body[0]["SEK_per_kWh"]
    assert first.eur_sek == body[0]["EXR"]


def test_fetch_returns_none_when_not_published() -> None:
    client = FakeClient(404)
    assert elpris.fetch_day(client, date(2026, 12, 4), "SE3") is None
    assert client.urls == ["https://www.elprisetjustnu.se/api/v1/prices/2026/12-04_SE3.json"]


def test_fetch_wraps_body_with_provenance(fixture_body) -> None:
    body = fixture_body("elprisetjustnu/2025-09-30_SE3.json")
    raw = elpris.fetch_day(FakeClient(200, body), date(2025, 9, 30), "SE3")
    assert raw is not None
    assert raw.source == "elprisetjustnu"
    assert raw.body == body
    assert raw.fetched_at_utc.tzinfo is not None
