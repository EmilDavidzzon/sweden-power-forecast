"""LightGBM quantile regression (``gbm_v1``) and its recency-weighted twin (``gbm_adaptive_v1``).

One model per zone and quantile (P10, P50, P90), all canonical hours in one
model with the hour as a feature. Training uses every history row from the
first day with point-in-time weather onwards (an expanding window) and is
refit on every forecast. The adaptive version weights each row by
``0.5 ** (age_days / half_life_days)``; everything else is identical.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import zones
from spf.models.base import MissingInput, Model, ModelInput, ZoneForecast, sort_quantiles

QUANTILES = (0.1, 0.5, 0.9)
MIN_TRAINING_DAYS = 28


def recency_weights(target_days: pd.Series, issue_day: date, half_life_days: float) -> np.ndarray:
    """``0.5 ** (age / half_life)``; age = days from a row's target day to the issue day."""
    ages = np.array([(issue_day - day).days for day in target_days], dtype=float)
    return 0.5 ** (ages / half_life_days)


def fit_predict(
    config: dict[str, Any],
    train: pd.DataFrame,
    predict: pd.DataFrame,
    weights: np.ndarray | None = None,
) -> dict[float, np.ndarray]:
    """Fit one LightGBM model per quantile on ``train`` and predict ``predict``."""
    features = config["features"]
    out = {}
    for alpha in QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            random_state=config["seed"],
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
            **config["params"],
        )
        model.fit(train[features], train["y"], sample_weight=weights)
        out[alpha] = model.predict(predict[features])
    return out


class QuantileGbm(Model):
    """Gradient-boosted quantile model; recency weights when ``half_life_days`` is set."""

    has_intervals = True

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        return {zone: self._predict_zone(data, zone) for zone in zones()}

    def _predict_zone(self, data: ModelInput, zone: str) -> ZoneForecast:
        first_day = date.fromisoformat(self.config["first_point_in_time_day"])
        history = data.zone_history(zone)
        history = history[history["target_day"] >= first_day]
        if history["target_day"].nunique() < MIN_TRAINING_DAYS:
            raise MissingInput(f"{zone}: fewer than {MIN_TRAINING_DAYS} training days")
        weights = None
        if self.config.get("half_life_days") is not None:
            issue_day = timeutil.local_date(data.issue_time_utc)
            weights = recency_weights(
                history["target_day"], issue_day, self.config["half_life_days"]
            )
        quantiles = fit_predict(self.config, history, data.zone_rows(zone), weights)
        return sort_quantiles(quantiles[0.1], quantiles[0.5], quantiles[0.9])
