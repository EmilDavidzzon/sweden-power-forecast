"""``external_unagi``: an unofficial public forecast, stored as a competitor (SPEC.md 5.5).

Label on the dashboard: "Unofficial reference. Method unknown. Snapshot time
is ours, not theirs." The feed is in SEK/kWh; it is converted to EUR/MWh with
the exchange rate of day D from elprisetjustnu.se, the most recent rate known
when the snapshot is taken.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np

from spf import timeutil
from spf.config import zones
from spf.data.store import load_raw, raw_path
from spf.models.base import MissingInput, Model, ModelInput, ZoneForecast, sort_quantiles
from spf.sources import elpris, external


class ExternalReference(Model):
    """Reads the snapshots taken this morning for the target day."""

    has_intervals = True

    def __init__(self, model_id: str, config: dict[str, Any], data_root: Path) -> None:
        super().__init__(model_id, config)
        self.data_root = data_root

    def exchange_rate(self, data: ModelInput) -> float:
        """SEK per EUR on day D, from elprisetjustnu.se (any zone)."""
        day = data.target_day - timedelta(days=1)
        for zone in zones():
            path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), self.data_root)
            if path.exists():
                return elpris.parse_periods(load_raw(path).body)[0].eur_sek
        raise MissingInput(f"no SEK/EUR rate for {day}")

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        eur_sek = self.exchange_rate(data)
        expected = [hour.start_utc for hour in timeutil.delivery_hours(data.target_day)]
        out = {}
        for zone in zones():
            path = raw_path(
                external.SOURCE, external.raw_key(data.target_day, zone), self.data_root
            )
            if not path.exists():
                raise MissingInput(f"{zone}: no snapshot for {data.target_day}")
            try:
                hours = external.parse_target_day(load_raw(path).body, data.target_day, zone)
            except (external.ExternalSchemaError, KeyError, TypeError, ValueError) as exc:
                raise MissingInput(f"{zone}: snapshot unusable ({exc})") from None
            if [h.start_utc for h in hours] != expected:
                raise MissingInput(f"{zone}: snapshot hours do not match {data.target_day}")

            def to_eur_mwh(values: list[float]) -> np.ndarray:
                local = [v / eur_sek * 1000 for v in values]
                return np.array(timeutil.to_canonical(data.target_day, local))

            out[zone] = sort_quantiles(
                to_eur_mwh([h.p10_sek_kwh for h in hours]),
                to_eur_mwh([h.p50_sek_kwh for h in hours]),
                to_eur_mwh([h.p90_sek_kwh for h in hours]),
            )
        return out
