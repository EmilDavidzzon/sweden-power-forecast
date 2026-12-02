"""Naive benchmarks (SPEC.md Section 6)."""

from __future__ import annotations

from spf.config import zones
from spf.models.base import MissingInput, Model, ModelInput, ZoneForecast

TUESDAY_TO_FRIDAY = {1, 2, 3, 4}  # date.weekday(): Monday = 0


def _lagged(data: ModelInput, zone: str, column: str) -> ZoneForecast:
    values = data.zone_rows(zone)[column]
    if values.isna().any():
        raise MissingInput(f"{zone}: {column} is missing for {data.target_day}")
    return ZoneForecast(p50=tuple(map(float, values)))


class NaiveD7(Model):
    """The same canonical hour seven days before the target day (the rMAE denominator)."""

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        return {zone: _lagged(data, zone, "price_d7") for zone in zones()}


class NaiveSimilarDay(Model):
    """Similar-day rule of Lago et al. (2021): T-1 for Tuesday to Friday, T-7 otherwise."""

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        column = "price_d1" if data.target_day.weekday() in TUESDAY_TO_FRIDAY else "price_d7"
        return {zone: _lagged(data, zone, column) for zone in zones()}
