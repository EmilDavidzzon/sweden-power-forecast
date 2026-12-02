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

from dataclasses import dataclass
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


@dataclass(frozen=True)
class WindowFit:
    """One calibration window's forecast for one zone, with what the lasso kept."""

    window_days: int
    p50: np.ndarray  # 24 canonical hours
    selected_inputs: np.ndarray  # non-zero coefficients per hour (of 107)
    training_days: int


class Lear(Model):
    """Lasso-estimated autoregressive model, refit on every forecast."""

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        self.last_fits: dict[str, list[WindowFit]] = {}  # per zone, for backtest diagnostics
        out = {}
        for zone in zones():
            fits = self.fit_windows(data, zone)
            self.last_fits[zone] = fits
            out[zone] = ZoneForecast(p50=tuple(map(float, np.mean([f.p50 for f in fits], axis=0))))
        return out

    def fit_windows(self, data: ModelInput, zone: str) -> list[WindowFit]:
        """Fit every calibration window that is covered by point-in-time data.

        A window is covered if it starts on or after the first point-in-time day
        and at least ``min_window_coverage`` of its days have complete inputs.
        """
        first_day = date.fromisoformat(self.config["first_point_in_time_day"])
        target = data.zone_rows(zone)
        if target[PRICE_INPUTS + WEATHER_INPUTS].isna().any().any():
            raise MissingInput(f"{zone}: LEAR inputs missing for {data.target_day}")
        history = data.zone_history(zone)
        complete = history.dropna(subset=[*PRICE_INPUTS, *WEATHER_INPUTS, "y"])
        last_known = history["target_day"].max() if len(history) else None
        fits = []
        for window in self.config["calibration_windows_days"]:
            if last_known is None:
                break
            start = last_known - timedelta(days=window - 1)
            rows = complete[complete["target_day"] >= start]
            covered = rows["target_day"].nunique() >= self.config["min_window_coverage"] * window
            if start < first_day or not covered:
                continue
            p50, selected = self._fit_window(rows, target)
            fits.append(WindowFit(window, p50, selected, rows["target_day"].nunique()))
        if not fits:
            raise MissingInput(f"{zone}: no calibration window is covered by point-in-time data")
        return fits

    def _fit_window(
        self, rows: pd.DataFrame, target: pd.DataFrame
    ) -> tuple[np.ndarray, np.ndarray]:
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
        selected = np.empty(len(HOURS), dtype=int)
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
            selected[h] = int(np.count_nonzero(lasso.coef_))
        return prediction, selected
