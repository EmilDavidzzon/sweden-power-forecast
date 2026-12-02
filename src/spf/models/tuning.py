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
from spf.data.coverage import markdown_table
from spf.eval.metrics import pinball_loss
from spf.models.gbm import QUANTILES, fit_predict

TUNING_END = date(2025, 6, 30)
VALIDATION_MONTHS = (date(2025, 3, 1), date(2025, 4, 1), date(2025, 5, 1), date(2025, 6, 1))
# Two rounds, then no further searches (decided 2026-12-02). Round 1's best settings
# sat at its lowest trees and learning rate, so round 2 extends the grid that way.
ROUNDS: dict[int, dict[str, list[Any]]] = {
    1: {
        "n_estimators": [300, 600],
        "learning_rate": [0.03, 0.06],
        "num_leaves": [15, 31, 63],
        "min_child_samples": [20, 60],
    },
    2: {
        "n_estimators": [100, 200, 300],
        "learning_rate": [0.01, 0.02, 0.03],
        "num_leaves": [15, 31],
        "min_child_samples": [20, 60],
    },
}
FINAL_ROUND = 2
PARAMS = list(ROUNDS[1])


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


def choose(results: pd.DataFrame, tolerance: float = 0.01) -> dict[str, Any]:
    """One setting for every zone and quantile.

    Every setting within ``tolerance`` (1%) of the best mean pinball loss counts
    as equally good; among those, the simplest wins: fewest leaves, then fewest
    trees, then the lower loss.
    """
    best = results["mean_pinball"].min()
    near = results[results["mean_pinball"] <= best * (1 + tolerance)]
    index = near.sort_values(["num_leaves", "n_estimators", "mean_pinball"]).index[0]
    return {column: results.at[index, column].item() for column in results.columns}  # keeps ints


def tune(
    table: pd.DataFrame, base_config: dict[str, Any], grid: dict[str, list[Any]]
) -> pd.DataFrame:
    """Score every grid point; returns one row per configuration, best first."""
    results = []
    names = list(grid)
    for values in itertools.product(*(grid[name] for name in names)):
        params = dict(base_config["params"]) | dict(zip(names, values, strict=True))
        score = cross_validate(table, base_config | {"params": params})
        results.append({**dict(zip(names, values, strict=True)), "mean_pinball": score})
    return pd.DataFrame(results).sort_values("mean_pinball").reset_index(drop=True)


CARD_START = "<!-- TUNING:START -->"
CARD_END = "<!-- TUNING:END -->"


def combine(rounds: dict[int, pd.DataFrame]) -> pd.DataFrame:
    """All settings scored in any round (a setting repeated across rounds counts once)."""
    return pd.concat(rounds.values(), ignore_index=True).drop_duplicates(PARAMS, keep="first")


def card_section(
    rounds: dict[int, pd.DataFrame], chosen: dict[str, Any], first: date, run_at: str
) -> str:
    """The model card's tuning section: the rule, the choice and every round's full table."""
    best = combine(rounds)["mean_pinball"].min()
    params = ", ".join(f"`{k}={chosen[k]}`" for k in PARAMS)
    months = ", ".join(f"{m:%Y-%m}" for m in VALIDATION_MONTHS)
    lines = [
        f"Target days {first} to {TUNING_END} only; expanding-window cross-validation over",
        f"{months}. One setting for all zones and quantiles, scored by mean pinball loss over",
        "P10, P50, P90 and the four zones. Rule: every setting within 1% of the best (over all",
        "rounds) counts as equally good, and the simplest of those wins (fewest leaves, then",
        "fewest trees). Round 2 extended the grid toward fewer trees and a lower learning rate,",
        "because round 1's best settings sat at its lowest corner. Settings that appear in both",
        f"rounds scored the same (deterministic training). Round {FINAL_ROUND} was the last round.",
        "",
        f"Chosen: {params} (mean pinball {chosen['mean_pinball']:.4f}; best {best:.4f}). Last run {run_at}.",
    ]
    for number, results in sorted(rounds.items()):
        table = results.sort_values("mean_pinball").assign(
            vs_best=lambda r: (r["mean_pinball"] / best - 1).map(lambda x: f"+{x:.1%}"),
            chosen=lambda r: [
                "yes" if all(row[k] == chosen[k] for k in PARAMS) else "" for _, row in r.iterrows()
            ],
        )
        lines += ["", f"Round {number}:", "", markdown_table(table, floatfmt=".4f")]
    return "\n".join(lines)
