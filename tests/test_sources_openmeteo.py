import copy
from datetime import UTC, datetime

import httpx
import pandas as pd
import pytest

from spf.config import locations
from spf.sources import openmeteo

SINGLE_RUN = "openmeteo/single_run_2026-12-01T00Z.json"
PREVIOUS_RUNS = "openmeteo/previous_runs_2026-11-28_2026-11-30.json"
LOCATION_IDS = [loc.id for loc in locations()]


class FakeClient:
    def __init__(self, status_code: int, body: object) -> None:
        self.status_code = status_code
        self.body = body
        self.params: dict[str, str] | None = None

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        self.params = params
        request = httpx.Request("GET", url, params=params)
        return httpx.Response(self.status_code, json=self.body, request=request)


def test_parse_single_run(fixture_body) -> None:
    frame = openmeteo.parse_hourly(fixture_body(SINGLE_RUN), LOCATION_IDS)
    assert list(frame.columns) == ["location_id", "valid_time_utc", *openmeteo.VARIABLES]
    assert len(frame) == len(LOCATION_IDS) * 72  # 3 forecast days of hourly values
    assert frame["location_id"].unique().tolist() == LOCATION_IDS
    stockholm = frame[frame["location_id"] == "stockholm"]
    assert stockholm["valid_time_utc"].iloc[0] == pd.Timestamp("2026-12-01T00:00Z")
    assert stockholm["valid_time_utc"].iloc[-1] == pd.Timestamp("2026-12-03T23:00Z")


def test_first_hour_of_a_run_has_no_accumulated_values(fixture_body) -> None:
    frame = openmeteo.parse_hourly(fixture_body(SINGLE_RUN), LOCATION_IDS)
    first_hours = frame[frame["valid_time_utc"] == pd.Timestamp("2026-12-01T00:00Z")]
    assert first_hours["shortwave_radiation"].isna().all()
    assert first_hours["temperature_2m"].notna().all()
    later = frame[frame["valid_time_utc"] > pd.Timestamp("2026-12-01T00:00Z")]
    assert later[list(openmeteo.VARIABLES)].notna().all().all()


def test_parse_previous_runs_strips_the_suffix(fixture_body) -> None:
    frame = openmeteo.parse_hourly(
        fixture_body(PREVIOUS_RUNS), LOCATION_IDS, suffix=openmeteo.PREVIOUS_DAY2_SUFFIX
    )
    assert list(frame.columns) == ["location_id", "valid_time_utc", *openmeteo.VARIABLES]
    assert len(frame) == len(LOCATION_IDS) * 72
    assert frame[list(openmeteo.VARIABLES)].notna().all().all()


def test_parse_rejects_wrong_units(fixture_body) -> None:
    body = copy.deepcopy(fixture_body(SINGLE_RUN))
    body[0]["hourly_units"]["wind_speed_100m"] = "km/h"
    with pytest.raises(ValueError, match="km/h"):
        openmeteo.parse_hourly(body, LOCATION_IDS)


def test_parse_rejects_location_count_mismatch(fixture_body) -> None:
    with pytest.raises(ValueError, match="locations"):
        openmeteo.parse_hourly(fixture_body(SINGLE_RUN), LOCATION_IDS[:3])


def test_single_run_request_parameters() -> None:
    client = FakeClient(200, [{"hourly": {}}])
    openmeteo.fetch_single_run(client, datetime(2026, 12, 1, tzinfo=UTC), locations()[:2])
    assert client.params is not None
    assert client.params["run"] == "2026-12-01T00:00"
    assert client.params["models"] == "ecmwf_ifs"
    assert client.params["wind_speed_unit"] == "ms"
    assert client.params["timezone"] == "GMT"
    assert client.params["latitude"] == "65.58,67.86"


def test_unavailable_run_returns_none() -> None:
    error = {"reason": "The requested model run is not available.", "error": True}
    client = FakeClient(400, error)
    assert openmeteo.fetch_single_run(client, datetime(2024, 3, 13, tzinfo=UTC), []) is None


def test_single_run_key() -> None:
    assert openmeteo.single_run_key(datetime(2026, 12, 1, tzinfo=UTC)) == "2026/2026-12-01T00Z"
