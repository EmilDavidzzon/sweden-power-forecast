"""One-off tuning of the GBM hyperparameters (SPEC.md Section 6.2).

Only target days up to 2025-06-30 are used, so the backtest window (from
2025-07-01) never influences the hyperparameters. Expanding-window time-series
cross-validation: for each of the last four months of that period, train on
every earlier day and predict the month. The score is the mean pinball loss
over P10, P50, P90 and the four zones. The winner is frozen in
``config/models/gbm_v1.yaml`` and ``gbm_adaptive_v1.yaml``.
"""

from __future__ import annotations

import itertools
from datetime import date
from typing import Any

import pandas as pd

from spf.config import zones
from spf.eval.metrics import pinball_loss
from spf.models.gbm import QUANTILES, fit_predict

TUNING_END = date(2025, 6, 30)
VALIDATION_MONTHS = (date(2025, 3, 1), date(2025, 4, 1), date(2025, 5, 1), date(2025, 6, 1))
GRID: dict[str, list[Any]] = {
    "n_estimators": [300, 600],
    "learning_rate": [0.03, 0.06],
    "num_leaves": [15, 31, 63],
    "min_child_samples": [20, 60],
}


def _month_end(first: date) -> date:
    following = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return date.fromordinal(following.toordinal() - 1)


def cross_validate(table: pd.DataFrame, config: dict[str, Any]) -> float:
    """Mean pinball loss of one configuration over the validation months."""
    table = table[table["y"].notna() & (table["target_day"] <= TUNING_END)]
    losses = []
    for first in VALIDATION_MONTHS:
        last = _month_end(first)
        for zone in zones():
            rows = table[table["zone"] == zone]
            train = rows[rows["target_day"] < first]
            valid = rows[(rows["target_day"] >= first) & (rows["target_day"] <= last)]
            predictions = fit_predict(config, train, valid)
            for alpha in QUANTILES:
                losses.append(pinball_loss(valid["y"].to_numpy(), predictions[alpha], alpha))
    return float(sum(losses) / len(losses))


def tune(table: pd.DataFrame, base_config: dict[str, Any]) -> pd.DataFrame:
    """Score every grid point; returns one row per configuration, best first."""
    results = []
    names = list(GRID)
    for values in itertools.product(*(GRID[name] for name in names)):
        params = dict(base_config["params"]) | dict(zip(names, values, strict=True))
        score = cross_validate(table, base_config | {"params": params})
        results.append({**dict(zip(names, values, strict=True)), "mean_pinball": score})
    return pd.DataFrame(results).sort_values("mean_pinball").reset_index(drop=True)
