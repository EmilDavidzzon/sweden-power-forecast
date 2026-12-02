"""Day-ahead prices from the ENTSO-E Transparency Platform (free token).

Used for the price backfill, as a daily cross-check of the live truth and as a
fallback truth source. Everything here is optional: without ``ENTSOE_API_TOKEN``
the pipeline runs on elprisetjustnu.se alone.

Checked live on 2026-12-02 (documentType A44, SE1 to SE4):

- The response is a ``Publication_MarketDocument`` (XML) whose ``TimeSeries``
  carry contract type A01 (day-ahead), prices in EUR per MWH and ``curveType``
  A03.
- Resolution is PT15M for delivery days from 2025-10-01 and PT60M before.
- With curve type A03 a ``Point`` is left out when its price equals the
  previous one (e.g. 86 of 100 points on 2026-10-25 in SE3), so missing
  positions are filled forward. A naive parser would silently drop periods.
- A query without data answers with an ``Acknowledgement_MarketDocument``.

The security token travels as a query parameter. It is never logged, never
stored (``RawResponse.url`` is rebuilt without it) and never included in an
exception message.
"""

from __future__ import annotations

import logging
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from spf.data.store import RawResponse
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

SOURCE = "entsoe"
API_URL = "https://web-api.tp.entsoe.eu/api"
TOKEN_ENV = "ENTSOE_API_TOKEN"
DAY_AHEAD_CONTRACT = "A01"
FILL_FORWARD_CURVE = "A03"


class EntsoeError(Exception):
    """A failed ENTSO-E request or an unexpected response. Never contains the token."""


@dataclass(frozen=True)
class EntsoePrice:
    """One day-ahead price period for one bidding zone."""

    start_utc: datetime
    end_utc: datetime
    eur_mwh: float


def token_from_env() -> str | None:
    """The ENTSO-E token, or ``None`` if ENTSO-E features are switched off."""
    return os.environ.get(TOKEN_ENV) or None


def _api_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%d%H%M")


def fetch_day_ahead(
    client: HttpGetter, token: str, eic: str, start_utc: datetime, end_utc: datetime
) -> RawResponse | None:
    """Fetch A44 day-ahead prices for one zone; ``None`` if ENTSO-E has no data."""
    public = {
        "documentType": "A44",
        "in_Domain": eic,
        "out_Domain": eic,
        "periodStart": _api_time(start_utc),
        "periodEnd": _api_time(end_utc),
    }
    try:
        response = client.get(API_URL, params={"securityToken": token, **public})
    except httpx.HTTPError as exc:
        raise EntsoeError(f"ENTSO-E request failed ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise EntsoeError(f"ENTSO-E answered HTTP {response.status_code}")
    if "Acknowledgement_MarketDocument" in response.text[:500]:
        log.info("ENTSO-E has no data for %s %s", eic, public["periodStart"])
        return None
    public_url = str(httpx.URL(API_URL, params=public))
    return RawResponse(SOURCE, public_url, datetime.now(UTC), response.status_code, response.text)


def _resolution(text: str) -> timedelta:
    match = re.fullmatch(r"PT(\d+)M", text)
    if match is None:
        raise EntsoeError(f"unexpected resolution {text!r}")
    return timedelta(minutes=int(match.group(1)))


def _parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def parse_day_ahead(xml_text: str) -> list[EntsoePrice]:
    """Parse an A44 response into contiguous price periods, sorted by start time."""
    root = ET.fromstring(xml_text)
    ns = {"d": root.tag[1 : root.tag.index("}")]} if root.tag.startswith("{") else {"d": ""}
    if root.tag.endswith("Acknowledgement_MarketDocument"):
        return []

    prices: dict[datetime, EntsoePrice] = {}
    for series in root.iterfind("d:TimeSeries", ns):
        contract = series.findtext("d:contract_MarketAgreement.type", DAY_AHEAD_CONTRACT, ns)
        if contract != DAY_AHEAD_CONTRACT:
            continue
        currency = series.findtext("d:currency_Unit.name", "", ns)
        unit = series.findtext("d:price_Measure_Unit.name", "", ns)
        if (currency, unit) != ("EUR", "MWH"):
            raise EntsoeError(f"unexpected price unit {currency}/{unit}")
        curve = series.findtext("d:curveType", FILL_FORWARD_CURVE, ns)

        for period in series.iterfind("d:Period", ns):
            start = _parse_time(period.findtext("d:timeInterval/d:start", "", ns))
            end = _parse_time(period.findtext("d:timeInterval/d:end", "", ns))
            step = _resolution(period.findtext("d:resolution", "", ns))
            n_positions = int((end - start) / step)
            points = {
                int(point.findtext("d:position", "", ns)): float(
                    point.findtext("d:price.amount", "", ns)
                )
                for point in period.iterfind("d:Point", ns)
            }
            if 1 not in points:
                raise EntsoeError(f"period starting {start:%Y-%m-%d %H:%M} has no first point")
            if curve != FILL_FORWARD_CURVE and len(points) != n_positions:
                raise EntsoeError(f"curve {curve}: {len(points)} of {n_positions} points")

            price = points[1]
            for position in range(1, n_positions + 1):
                price = points.get(position, price)  # A03: a missing point repeats the last
                period_start = start + (position - 1) * step
                if period_start in prices:
                    raise EntsoeError(f"duplicate period {period_start:%Y-%m-%d %H:%M}")
                prices[period_start] = EntsoePrice(period_start, period_start + step, price)

    return [prices[key] for key in sorted(prices)]
