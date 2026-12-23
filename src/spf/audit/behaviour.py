"""How the models behave: bias, quantile calibration and where the errors are (descriptive).

The same tables for the backtest and for the live days, always labelled, never
pooled. They describe; they test nothing and change nothing. Weaknesses found
here are candidates for a new version (docs/backlog.md).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from spf.config import REPO_ROOT, settings
from spf.data import features
from spf.pipeline.backtest import MAIN, backtest_dir

LIVE, BACKTEST = "live", "backtest"
MODELS = (
    "gbm_v1",
    "gbm_adaptive_v1",
    "claude_v1",
    "lear_v1",
    "ensemble_v1",
    "naive_sd",
    "naive_d7",
)


def live_hours(root: Path = REPO_ROOT) -> pd.DataFrame:
    """One row per officially scored model, zone and hour, with the forecast and the truth ``y``."""
    paths = settings()["paths"]
    rows = []
    for path in sorted((root / paths["scores"] / "daily").glob("*.json")):
        score = json.loads(path.read_text(encoding="utf-8"))
        for model_id, result in score["models"].items():
            if not result["scored"]:
                continue
            file = root / paths["forecasts"] / path.stem / f"{model_id}.json"
            for zone, hours in json.loads(file.read_text(encoding="utf-8"))["zones"].items():
                for forecast, truth in zip(hours, score["truth"][zone]["hours"], strict=True):
                    rows.append(
                        {
                            "model_id": model_id,
                            "zone": zone,
                            "target_day": date.fromisoformat(path.stem),
                            "hour": int(forecast["hour_local"][:2]),
                            **{q: forecast[q] for q in ("p10", "p50", "p90")},
                            "y": truth["eur_mwh"],
                        }
                    )
    return _with_errors(pd.DataFrame(rows).astype(dict.fromkeys(("p10", "p90"), float)))


def backtest_hours(root: Path = REPO_ROOT) -> pd.DataFrame:
    """The same columns for the main backtest run (raw, uncalibrated intervals)."""
    rows = pd.read_parquet(backtest_dir(root) / "forecasts.parquet")
    rows = rows[(rows["run"] == MAIN) & rows["y"].notna() & rows["p50"].notna()].copy()
    rows["target_day"] = pd.to_datetime(rows["target_day"]).dt.date
    rows["hour"] = rows["hour_start_utc"].dt.tz_convert("Europe/Stockholm").dt.hour  # as live
    return _with_errors(rows)


def _with_errors(rows: pd.DataFrame) -> pd.DataFrame:
    """Errors are forecast minus actual: a negative mean error is a forecast that is too low."""
    has_interval = rows["p10"].notna()
    return rows.assign(
        error=rows["p50"] - rows["y"],
        abs_error=(rows["p50"] - rows["y"]).abs(),
        above_p50=(rows["y"] > rows["p50"]).astype(float),
        below_p10=(rows["y"] < rows["p10"]).astype(float).where(has_interval),
        above_p90=(rows["y"] > rows["p90"]).astype(float).where(has_interval),
    )


def summary(rows: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Bias, MAE and the share of hours above or below each quantile, with the number of days."""
    table = rows.groupby(by, observed=True).agg(
        days=("target_day", "nunique"),
        mean_error=("error", "mean"),
        mae=("abs_error", "mean"),
        above_p50=("above_p50", "mean"),
        below_p10=("below_p10", "mean"),
        above_p90=("above_p90", "mean"),
    )
    return table.reset_index()


def negative_bias_months(rows: pd.DataFrame) -> pd.DataFrame:
    """Per model and zone: in how many calendar months the mean error was negative."""
    month = rows["target_day"].map(lambda d: f"{d:%Y-%m}").rename("month")
    monthly = rows.groupby(["model_id", "zone", month])["error"].mean().reset_index()
    out = monthly.groupby(["model_id", "zone"])["error"].agg(
        negative=lambda e: int((e < 0).sum()), months="count", worst="min"
    )
    return out.reset_index()


def with_conditions(rows: pd.DataFrame, wind: pd.DataFrame) -> pd.DataFrame:
    """Add price level, weekend and wind quartile; quartiles are per zone within ``rows``."""
    daily = rows[["zone", "target_day"]].drop_duplicates().merge(wind, how="left")
    daily["wind_quartile"] = daily.groupby("zone")["wind"].transform(_quartile)
    out = rows.merge(daily, on=["zone", "target_day"])
    hours = out.drop_duplicates(["zone", "target_day", "hour"]).copy()
    hours["price_quartile"] = hours.groupby("zone")["y"].transform(_quartile)
    keys = ["zone", "target_day", "hour"]
    out = out.merge(hours[[*keys, "price_quartile"]], on=keys)
    weekend = out["target_day"].map(lambda d: d.weekday() >= 5)
    return out.assign(day_type=np.where(weekend, "weekend", "weekday"))


def _quartile(values: pd.Series) -> pd.Series:
    return pd.qcut(values.rank(method="first"), 4, labels=[1, 2, 3, 4]).astype(float)


def daily_wind(first: date, last: date, root: Path = REPO_ROOT) -> pd.DataFrame:
    """The forecast daily mean wind index per zone and day, as the models saw it."""
    prices, weather = features.load_inputs(root)
    table = features.build_table(first, last, prices, weather)
    wind = table.groupby(["zone", "target_day"])["wind_daily_mean"].first()
    return wind.rename("wind").reset_index()


def worst_days(rows: pd.DataFrame, model_id: str, n: int = 10) -> pd.DataFrame:
    """The zone-days with the largest MAE, with the actual price next to the days before."""
    daily = rows[rows["model_id"] == model_id].groupby(["zone", "target_day"])
    table = daily.agg(
        mae=("abs_error", "mean"), mean_error=("error", "mean"), actual=("y", "mean")
    ).reset_index()
    ordered = table.sort_values(["zone", "target_day"])
    table["day_before"] = ordered.groupby("zone")["actual"].shift(1)
    return table.nlargest(n, "mae").reset_index(drop=True)


def zone_order(rows: pd.DataFrame) -> pd.DataFrame:
    """How often SE1 is dearer than SE4: hour by hour, forecast against outcome."""
    keys = ["model_id", "target_day", "hour"]
    p50, y = (rows.groupby([*keys, "zone"])[c].mean().unstack("zone") for c in ("p50", "y"))
    table = pd.DataFrame(
        {"forecast": p50["SE1"] > p50["SE4"], "actual": y["SE1"] > y["SE4"]}
    ).dropna()
    table["right"] = table["forecast"] == table["actual"]
    return table.groupby("model_id").mean().reset_index()
