"""Two supplementary analyses from the amendments of 2026-12-23. Neither decides anything.

- ``sensitivity`` (amendment 4): the MAE comparisons of H1 to H5 again without
  the two days whose forecasts were issued too early. Averages only: no test
  statistic, no p-value, at any time.
- ``coverage_interval`` (amendment 8): a 95% bootstrap interval for H6's
  coverage that draws whole delivery days, because the hours of one day are not
  independent. It ignores dependence between days. H6 is still judged only by
  the coverage itself.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd

DEGRADED_DAYS = (date(2026, 12, 11), date(2026, 12, 12))  # METHODOLOGY.md, section 11
BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 20261223
BOOTSTRAP_LEVELS = (0.025, 0.975)


def _paired_mean(maes: pd.DataFrame) -> dict[str, Any]:
    """Both models' MAE over their common days; None without any."""
    if maes.empty:
        return {"n": 0, "mae_a": None, "mae_b": None}
    return {"n": len(maes), "mae_a": float(maes["a"].mean()), "mae_b": float(maes["b"].mean())}


def sensitivity(rows: pd.DataFrame, comparisons) -> list[dict[str, Any]]:
    """Each confirmatory comparison's MAEs with every official day and without the degraded days.

    ``rows`` are official daily scores, already limited to the days of the
    analysis. The left-out days are not replaced. ``same_order`` says whether
    the model with the lower MAE is the same in both.
    """
    out = []
    for c in comparisons:
        if not c.confirmatory:
            continue
        in_zone = rows[rows["zone"] == c.zone]
        maes = in_zone.pivot(index="target_day", columns="model_id", values="mae")
        maes = maes.reindex(columns=[c.model_a, c.model_b]).dropna().astype(float)
        maes.columns = ["a", "b"]
        every, without = _paired_mean(maes), _paired_mean(maes[~maes.index.isin(DEGRADED_DAYS)])
        same_order = None
        if every["n"] and without["n"]:
            signs = [np.sign(m["mae_a"] - m["mae_b"]) for m in (every, without)]
            same_order = bool(signs[0] == signs[1])
        out.append(
            {
                "id": c.id,
                "model_a": c.model_a,
                "model_b": c.model_b,
                "zone": c.zone,
                "all_days": every,
                "without_degraded_days": without,
                "same_order": same_order,
            }
        )
    return out


def coverage_interval(daily_coverage: np.ndarray) -> list[float] | None:
    """Percentile bootstrap interval for the mean of the daily coverages; None below two days."""
    values = np.asarray(daily_coverage, dtype=float)
    if len(values) < 2:
        return None
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = rng.integers(0, len(values), size=(BOOTSTRAP_DRAWS, len(values)))
    low, high = np.quantile(values[draws].mean(axis=1), BOOTSTRAP_LEVELS)
    return [float(low), float(high)]
