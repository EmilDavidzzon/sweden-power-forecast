"""What every model receives and returns."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from spf import timeutil


class MissingInput(Exception):
    """A model cannot forecast because an input it needs is missing."""


class ModelSkipped(Exception):
    """A model chose not to run (forecast status ``skipped_no_key`` or ``skipped_budget``)."""

    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status


@dataclass(frozen=True)
class ModelInput:
    """Everything a model may use for one forecast. All of it was public at issue time."""

    target_day: date
    issue_time_utc: datetime
    target_rows: pd.DataFrame  # features.build_rows: 4 zones x 24 canonical hours
    history: pd.DataFrame  # features.training_rows: past rows with public truth

    def zone_rows(self, zone: str) -> pd.DataFrame:
        """The target day's 24 rows for one zone, ordered by canonical hour."""
        rows = self.target_rows[self.target_rows["zone"] == zone]
        return rows.sort_values("canonical_hour").reset_index(drop=True)

    def zone_history(self, zone: str) -> pd.DataFrame:
        return self.history[self.history["zone"] == zone]


@dataclass(frozen=True)
class ZoneForecast:
    """24 canonical-hour values in EUR/MWh; intervals are the 80% P10-P90 band."""

    p50: tuple[float, ...]
    p10: tuple[float, ...] | None = None
    p90: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        for name in ("p10", "p50", "p90"):
            values = getattr(self, name)
            if values is None:
                continue
            if len(values) != timeutil.CANONICAL_HOURS:
                raise ValueError(f"{name}: expected 24 values, got {len(values)}")
            if not all(np.isfinite(values)):
                raise ValueError(f"{name}: non-finite values")


def sort_quantiles(p10: np.ndarray, p50: np.ndarray, p90: np.ndarray) -> ZoneForecast:
    """Order the three quantiles hour by hour so that P10 <= P50 <= P90."""
    stacked = np.sort(np.vstack([p10, p50, p90]), axis=0)
    return ZoneForecast(
        p50=tuple(map(float, stacked[1])),
        p10=tuple(map(float, stacked[0])),
        p90=tuple(map(float, stacked[2])),
    )


class Model(ABC):
    """A competitor. Its recipe is the config file whose hash is in the registry."""

    has_intervals: bool = False

    def __init__(self, model_id: str, config: dict[str, Any]) -> None:
        self.model_id = model_id
        self.config = config

    @abstractmethod
    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        """Forecast all four zones. Raises ``MissingInput`` if it cannot."""
