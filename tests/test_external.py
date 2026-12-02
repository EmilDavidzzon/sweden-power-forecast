"""external_unagi on a synthetic fixture in the observed schema (none of the feed's numbers)."""

import copy
from datetime import UTC, date, datetime

import httpx
import pytest

from spf import timeutil
from spf.config import zones
from spf.data.store import RawResponse, raw_path, save_raw
from spf.models import registry
from spf.models.base import MissingInput, ModelInput
from spf.models.external import ExternalReference
from spf.sources import elpris, external

from .conftest import load_fixture

T = date(2026, 12, 3)
FETCHED = datetime(2026, 12, 2, 7, tzinfo=UTC)


def feed(zone: str = "SE3") -> dict:
    body = copy.deepcopy(load_fixture("external/synthetic_SE3.json"))
    body["area"] = zone
    return body


def test_parse_uses_only_the_forecast_day() -> None:
    hours = external.parse_target_day(feed(), T, "SE3")
    assert len(hours) == 24
    assert hours[0].start_utc == timeutil.local_midnight_utc(T)
    assert hours[0].p50_sek_kwh == 1.0  # not the settled 9.99 of the "actual" day
    assert (hours[0].p10_sek_kwh, hours[0].p90_sek_kwh) == (0.7, 1.4)
    with pytest.raises(external.ExternalSchemaError, match="no single forecast day"):
        external.parse_target_day(feed(), date(2026, 12, 2), "SE3")  # kind "actual"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda b: b.update(unit="EUR/MWh"), "unit"),
        (lambda b: b.update(area="SE1"), "area"),
        (lambda b: b["days"][1]["hours"][5].update(forecast="NaN"), "finite"),
    ],
)
def test_schema_changes_are_rejected(change, message) -> None:
    body = feed()
    change(body)
    with pytest.raises(external.ExternalSchemaError, match=message):
        external.parse_target_day(body, T, "SE3")


def test_snapshot_fetch_caps_size() -> None:
    class Client:
        def __init__(self, response: httpx.Response) -> None:
            self.response = response

        def get(self, url, params=None):
            return self.response

    big = httpx.Response(200, content=b"x" * (external.MAX_BYTES + 1))
    assert external.fetch_snapshot(Client(big), "SE3") is None
    assert external.fetch_snapshot(Client(httpx.Response(503)), "SE3") is None
    ok = external.fetch_snapshot(Client(httpx.Response(200, json=feed())), "SE3")
    assert ok is not None and ok.body["area"] == "SE3"


def test_model_converts_sek_per_kwh_with_day_d_rate(tmp_path) -> None:
    for zone in zones():
        raw = RawResponse(external.SOURCE, external.URL.format(zone=zone), FETCHED, 200, feed(zone))
        save_raw(raw_path(external.SOURCE, external.raw_key(T, zone), tmp_path), raw)
    d_prices = load_fixture("elprisetjustnu/2026-12-02_SE3.json")  # EXR 11.187955 on day D
    raw = RawResponse(elpris.SOURCE, "x", FETCHED, 200, d_prices)
    save_raw(raw_path(elpris.SOURCE, elpris.raw_key(date(2026, 12, 2), "SE3"), tmp_path), raw)
    model = ExternalReference("external_unagi", {}, tmp_path)
    data = ModelInput(T, FETCHED, target_rows=None, history=None)
    forecast = model.predict(data)
    assert forecast["SE3"].p50[0] == pytest.approx(1.0 / 11.187955 * 1000)
    assert forecast["SE3"].p10[0] < forecast["SE3"].p50[0] < forecast["SE3"].p90[0]


def test_model_without_snapshot_is_missing(tmp_path) -> None:
    raw = RawResponse(
        elpris.SOURCE, "x", FETCHED, 200, load_fixture("elprisetjustnu/2026-12-02_SE3.json")
    )
    save_raw(raw_path(elpris.SOURCE, elpris.raw_key(date(2026, 12, 2), "SE3"), tmp_path), raw)
    with pytest.raises(MissingInput, match="no snapshot"):
        ExternalReference("external_unagi", {}, tmp_path).predict(
            ModelInput(T, FETCHED, None, None)
        )


def test_registered_as_disabled() -> None:
    entry = next(e for e in registry.load_registry() if e.model_id == "external_unagi")
    assert entry.status == "disabled"
    assert not entry.is_live(T)
