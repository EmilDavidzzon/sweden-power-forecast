"""An unofficial public forecast (``external_unagi``), snapshotted before gate closure.

Third-party data: treated as untrusted. Responses are size-capped and checked
against the schema seen live on 2026-12-02; only numbers are extracted, nothing
is executed or rendered as HTML. Field names (observed, undocumented):

- top level: ``schema_version``, ``generated_at``, ``area``, ``unit``
  (``SEK/kWh``), ``resolution`` (``PT1H``), ``timezone``, ``days``, ``license``;
- each day: ``date``, ``horizon_days``, ``kind`` (``actual`` or ``forecast``),
  ``hours``;
- each hour: ``start``, ``end``, ``value``, ``low``, ``high`` (80% interval),
  ``forecast``.

Days of kind ``actual`` carry settled prices and are never used.

Licence: "Free for personal, non-commercial use with attribution". Publishing
daily snapshots in a public repository goes beyond that, so ``external_unagi``
is registered as disabled until the author gives permission.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from spf.data.store import RawResponse
from spf.sources.http import HttpGetter

SOURCE = "external_unagi"
URL = "https://catch.unagieel.net/v1/forecast/{zone}.json"
MAX_BYTES = 2_000_000
EXPECTED = {"unit": "SEK/kWh", "resolution": "PT1H", "timezone": "Europe/Stockholm"}


class ExternalSchemaError(Exception):
    """The feed's format changed; the snapshot is recorded as missing."""


@dataclass(frozen=True)
class ExternalHour:
    start_utc: datetime
    p10_sek_kwh: float
    p50_sek_kwh: float
    p90_sek_kwh: float


def raw_key(target_day: date, zone: str) -> str:
    return f"{target_day:%Y}/{target_day.isoformat()}_{zone}"


def fetch_snapshot(client: HttpGetter, zone: str) -> RawResponse | None:
    """One snapshot of the feed for a zone; ``None`` if it is down or too large."""
    url = URL.format(zone=zone)
    response = client.get(url)
    if response.status_code != 200 or len(response.content) > MAX_BYTES:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    return RawResponse(SOURCE, url, datetime.now(UTC), response.status_code, body)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ExternalSchemaError(f"not a finite number: {value!r}")
    return float(value)


def parse_target_day(body: Any, target_day: date, zone: str) -> list[ExternalHour]:
    """The forecast hours for ``target_day`` only; raises ``ExternalSchemaError``."""
    if not isinstance(body, dict):
        raise ExternalSchemaError("top level is not an object")
    for key, value in EXPECTED.items():
        if body.get(key) != value:
            raise ExternalSchemaError(f"{key} is {body.get(key)!r}, expected {value!r}")
    if body.get("area") != zone:
        raise ExternalSchemaError(f"area is {body.get('area')!r}, expected {zone}")
    days = [
        d
        for d in body.get("days", [])
        if isinstance(d, dict) and d.get("date") == target_day.isoformat()
    ]
    if len(days) != 1 or days[0].get("kind") != "forecast":
        raise ExternalSchemaError(f"no single forecast day for {target_day}")
    hours = []
    for hour in days[0].get("hours", []):
        start = datetime.fromisoformat(str(hour["start"])).astimezone(UTC)
        hours.append(
            ExternalHour(
                start_utc=start,
                p10_sek_kwh=_number(hour["low"]),
                p50_sek_kwh=_number(hour["forecast"]),
                p90_sek_kwh=_number(hour["high"]),
            )
        )
    return hours
