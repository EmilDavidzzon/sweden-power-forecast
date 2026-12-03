import itertools
import math
import re
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from spf import timeutil
from spf.sources import entsoe

from .conftest import FIXTURES

FAKE_TOKEN = "00000000-1111-2222-3333-444444444444"
SE3 = "10Y1001A1001A46L"
# Synthetic fixtures (see tests/fixtures/entsoe/README.md): the real structure of
# recorded responses, including the curve A03 gaps, with made-up prices.
DAYS = [
    ("synthetic_A44_2025-09-30_SE3.xml", date(2025, 9, 30)),  # hourly
    ("synthetic_A44_2025-10-01_SE3.xml", date(2025, 10, 1)),  # first 15-minute day
    ("synthetic_A44_2026-03-29_SE1.xml", date(2026, 3, 29)),  # 23-hour day
    ("synthetic_A44_2026-10-25_SE3.xml", date(2026, 10, 25)),  # 25-hour day, 14 omitted points
    ("synthetic_A44_2026-12-02_SE3.xml", date(2026, 12, 2)),
]


def made_up(k: int) -> float:
    """The made-up price of the k-th listed point (the fixtures' README)."""
    return round(50 + 60 * math.sin(k / 3) - k / 7, 2)


def read_xml(name: str) -> str:
    return (FIXTURES / "entsoe" / name).read_text(encoding="utf-8")


class FakeClient:
    def __init__(self, status_code: int = 200, text: str = "", error: Exception | None = None):
        self.status_code = status_code
        self.text = text
        self.error = error

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status_code, text=self.text)


@pytest.mark.parametrize(("name", "day"), DAYS)
def test_parse_gives_every_period(name: str, day: date) -> None:
    prices = entsoe.parse_day_ahead(read_xml(name))
    assert len(prices) == timeutil.periods_in_day(day)
    assert prices[0].start_utc == timeutil.local_midnight_utc(day)
    assert prices[-1].end_utc == timeutil.local_midnight_utc(day + timedelta(days=1))
    for previous, current in itertools.pairwise(prices):
        assert current.start_utc == previous.end_utc


def test_omitted_points_repeat_the_previous_price() -> None:
    xml = read_xml("synthetic_A44_2026-10-25_SE3.xml")
    positions = {int(p) for p in re.findall(r"<position>(\d+)</position>", xml)}
    assert 27 not in positions and 26 in positions  # position 27 is omitted (curve A03)
    prices = entsoe.parse_day_ahead(xml)
    assert prices[26].eur_mwh == prices[25].eur_mwh


@pytest.mark.parametrize(("name", "day"), DAYS)
def test_every_period_gets_the_last_listed_price(name: str, day: date) -> None:
    """Curve A03: a missing position repeats the price of the last position listed before it."""
    xml = read_xml(name)
    points = [
        (int(position), float(amount))
        for position, amount in re.findall(
            r"<position>(\d+)</position>\s*<price\.amount>([^<]+)</price\.amount>", xml
        )
    ]
    assert [amount for _, amount in points] == [made_up(k) for k in range(len(points))]
    listed = dict(points)
    expected, last = [], None
    for position in range(1, timeutil.periods_in_day(day) + 1):
        last = listed.get(position, last)
        expected.append(last)
    assert [p.eur_mwh for p in entsoe.parse_day_ahead(xml)] == expected


def test_fixtures_are_labelled_synthetic() -> None:
    for name, _ in DAYS:
        assert "SYNTHETIC test fixture, not ENTSO-E data" in read_xml(name)


def test_acknowledgement_means_no_data() -> None:
    ack = read_xml("ack_no_data.xml")  # real reply for a day not yet auctioned
    assert entsoe.parse_day_ahead(ack) == []
    start = datetime(2026, 12, 5, 23, tzinfo=UTC)
    client = FakeClient(text=ack)
    assert entsoe.fetch_day_ahead(client, FAKE_TOKEN, SE3, start, start + timedelta(days=1)) is None


def test_stored_url_never_contains_the_token() -> None:
    client = FakeClient(text=read_xml("synthetic_A44_2026-12-02_SE3.xml"))
    start = timeutil.local_midnight_utc(date(2026, 12, 2))
    raw = entsoe.fetch_day_ahead(client, FAKE_TOKEN, SE3, start, start + timedelta(days=1))
    assert raw is not None
    assert FAKE_TOKEN not in raw.url
    assert "securityToken" not in raw.url
    assert "periodStart=202612012300" in raw.url


@pytest.mark.parametrize(
    "client",
    [
        FakeClient(error=httpx.ConnectError(f"failed to reach ...?securityToken={FAKE_TOKEN}")),
        FakeClient(status_code=401, text=f"invalid token {FAKE_TOKEN}"),
    ],
)
def test_errors_never_contain_the_token(client: FakeClient) -> None:
    start = datetime(2026, 12, 1, 23, tzinfo=UTC)
    with pytest.raises(entsoe.EntsoeError) as info:
        entsoe.fetch_day_ahead(client, FAKE_TOKEN, SE3, start, start + timedelta(days=1))
    assert FAKE_TOKEN not in str(info.value)
    assert info.value.__cause__ is None


def test_rejects_unexpected_currency() -> None:
    xml = read_xml("synthetic_A44_2026-12-02_SE3.xml").replace(
        "<currency_Unit.name>EUR</currency_Unit.name>",
        "<currency_Unit.name>SEK</currency_Unit.name>",
    )
    with pytest.raises(entsoe.EntsoeError, match="SEK"):
        entsoe.parse_day_ahead(xml)
