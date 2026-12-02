"""LEAR: the lasso-estimated autoregressive benchmark of Lago et al. (2021), adapted.

Per zone and canonical hour, a linear model on:

- the zone's prices for all 24 canonical hours of T-1, T-2, T-3 and T-7 (96);
- the zone's temperature and wind index for the target hour, and their daily
  means for T (4);
- weekday dummies (7).

Prices (inputs and target) are normalised with the calibration window's median
and MAD and passed through ``asinh``; all inputs are then standardised. The
penalty is chosen with ``LassoLarsIC(criterion="aic")`` and ``Lasso`` is refit
with it. The noise variance in the AIC is the variance of the transformed
target: scikit-learn >= 1.1 requires it explicitly when a window has fewer rows
than inputs (56 and 84 days), and ``var(y)`` is what earlier versions, used by
Lago et al.'s epftoolbox, did implicitly. The forecast is the mean over the
calibration windows that lie fully inside the point-in-time history.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import Lasso, LassoLarsIC
from sklearn.preprocessing import StandardScaler

from spf.config import zones
from spf.models.base import MissingInput, Model, ModelInput, ZoneForecast

LAGS = (1, 2, 3, 7)
HOURS = range(24)
PRICE_INPUTS = [f"p{k}_h{i}" for k in LAGS for i in HOURS]
WEATHER_INPUTS = ["temp", "wind", "temp_daily_mean", "wind_daily_mean"]
MAD_TO_SIGMA = 1.4826  # makes the MAD comparable to a standard deviation


class Lear(Model):
    """Lasso-estimated autoregressive model, refit on every forecast."""

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        first_day = date.fromisoformat(self.config["first_point_in_time_day"])
        return {zone: self._predict_zone(data, zone, first_day) for zone in zones()}

    def _predict_zone(self, data: ModelInput, zone: str, first_day: date) -> ZoneForecast:
        target = data.zone_rows(zone)
        if target[PRICE_INPUTS + WEATHER_INPUTS].isna().any().any():
            raise MissingInput(f"{zone}: LEAR inputs missing for {data.target_day}")
        history = data.zone_history(zone)
        last_known = history["target_day"].max() if len(history) else None
        forecasts = []
        for window in self.config["calibration_windows_days"]:
            if last_known is None or last_known - timedelta(days=window - 1) < first_day:
                continue  # the window is not fully covered by point-in-time data
            start = last_known - timedelta(days=window - 1)
            rows = history[history["target_day"] >= start]
            rows = rows.dropna(subset=[*PRICE_INPUTS, *WEATHER_INPUTS, "y"])
            forecasts.append(self._fit_window(rows, target))
        if not forecasts:
            raise MissingInput(f"{zone}: no calibration window is covered yet")
        return ZoneForecast(p50=tuple(map(float, np.mean(forecasts, axis=0))))

    def _fit_window(self, rows: pd.DataFrame, target: pd.DataFrame) -> np.ndarray:
        prices = rows["y"].to_numpy()
        median = float(np.median(prices))
        mad = float(np.median(np.abs(prices - median))) * MAD_TO_SIGMA or 1.0

        def transform(values: pd.DataFrame | pd.Series) -> np.ndarray:
            return np.arcsinh((np.asarray(values, dtype=float) - median) / mad)

        def design(frame: pd.DataFrame) -> np.ndarray:
            weekdays = np.eye(7)[frame["weekday"].astype(int).to_numpy()]
            return np.hstack(
                [transform(frame[PRICE_INPUTS]), frame[WEATHER_INPUTS].to_numpy(), weekdays]
            )

        prediction = np.empty(len(HOURS))
        for h in HOURS:
            train = rows[rows["canonical_hour"] == h]
            scaler = StandardScaler().fit(design(train))
            x_train = scaler.transform(design(train))
            y_train = transform(train["y"])
            criterion = LassoLarsIC(criterion="aic", noise_variance=float(np.var(y_train)))
            alpha = criterion.fit(x_train, y_train).alpha_
            lasso = Lasso(alpha=alpha, max_iter=self.config["max_iter"]).fit(x_train, y_train)
            x_target = scaler.transform(design(target[target["canonical_hour"] == h]))
            prediction[h] = median + mad * np.sinh(lasso.predict(x_target)[0])
        return prediction
