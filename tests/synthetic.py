"""A small simulated market for model tests (not real data).

Each zone's price is a persistent daily level plus an hourly shape, pushed down
by wind and up by cold. The feature columns match ``spf.data.features``.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import zones
from spf.data.features import nominal_issue_time

HOURS = np.arange(24)
SHAPE = 12 * np.sin(2 * np.pi * (HOURS - 6) / 24)


def simulated_table(
    start: date, n_days: int, seed: int = 0, wind_effect: float = -2.0
) -> pd.DataFrame:
    """Feature rows for ``n_days`` target days from ``start``; truth always known."""
    rng = np.random.default_rng(seed)
    total = n_days + 7  # warm-up days for the T-7 lag
    days = [start - timedelta(days=7) + timedelta(days=i) for i in range(total)]
    temp = 5 + 3 * rng.standard_normal((total, 24))
    wind = np.abs(8 + 3 * rng.standard_normal((total, 24)))
    prices = {}
    for z, zone in enumerate(zones()):
        level = np.zeros(total)
        level[0] = 50
        for i in range(1, total):
            level[i] = 50 + 0.8 * (level[i - 1] - 50) + 4 * rng.standard_normal()
        prices[zone] = (
            level[:, None]
            + SHAPE
            + 5 * z
            - 1.5 * temp
            + wind_effect * wind
            + rng.standard_normal((total, 24))
        )

    rows = []
    for i in range(7, total):
        day = days[i]
        for zone in zones():
            p = prices[zone]
            for h in HOURS:
                row = {
                    "zone": zone,
                    "target_day": day,
                    "canonical_hour": int(h),
                    "issue_time_utc": pd.Timestamp(nominal_issue_time(day)),
                    "weather_source": "single_run",
                    "weather_run_init_utc": pd.Timestamp(day - timedelta(days=1), tz="UTC"),
                    "weekday": day.weekday(),
                    "month": day.month,
                    "doy_sin": 0.0,
                    "doy_cos": 1.0,
                    "is_holiday": 0.0,
                    "is_bridge_day": 0.0,
                    "is_day_before_holiday": 0.0,
                    "temp": temp[i, h],
                    "wind": wind[i, h],
                    "wind3": min(wind[i, h], 25) ** 3,
                    "solar_SE3": 0.0,
                    "solar_SE4": 0.0,
                    "wind_hamburg": wind[i, h],
                    "wind_esbjerg": wind[i, h],
                    "temp_daily_mean": temp[i].mean(),
                    "wind_daily_mean": wind[i].mean(),
                    "y": p[i, h],
                    "y_available_at_utc": pd.Timestamp(timeutil.results_available_utc(day)),
                }
                for k in (1, 2, 3, 7):
                    row |= {f"p{k}_h{j}": p[i - k, j] for j in HOURS}
                for k in (1, 2, 7):
                    row[f"price_d{k}"] = p[i - k, h]
                for k in (1, 7):
                    row |= {
                        f"d{k}_mean": p[i - k].mean(),
                        f"d{k}_min": p[i - k].min(),
                        f"d{k}_max": p[i - k].max(),
                        f"d{k}_std": p[i - k].std(),
                    }
                row |= {f"mean_d1_{other}": prices[other][i - 1].mean() for other in zones()}
                rows.append(row)
    return pd.DataFrame(rows)
