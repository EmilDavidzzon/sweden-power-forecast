"""The pre-registered hypotheses H1 to H7, evaluated exactly as registered.

PREREGISTRATION.md fixes the pairs, zones and directions below. Tests are the
multivariate L1 Diebold-Mariano test on daily MAE differences (``dm_test``),
with Holm's correction across H1 to H5. H6 is an interval coverage with a
registered range, H7 is exploratory; neither is part of the family.

``evaluate`` refuses to run before day 90, when the first tests are allowed.
That lock has no override: tests of this module use made-up scores for enough
days. Every result carries the standard statistic and the Newey-West (HAC)
version, so a reader can see whether they agree. H6 also carries the bootstrap
interval of amendment 8, which decides nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from scipy.stats import norm

from spf.eval import dm_test, supplements
from spf.eval.phase import (
    FINAL_DAY,
    INTERIM_DAY,
    PRIMARY_COMMON_DAYS,
    PRIMARY_ENDPOINT,
    Phase,
    common_days,
    current,
)

ALPHA = 0.05
# Decides "supported"; the other is shown next to it. SPEC.md Section 8: the standard
# statistic is reported, HAC is the robustness check.
MAIN_STATISTIC, ROBUSTNESS_STATISTIC = "p_value", "p_value_hac"
LABELS = {
    Phase.INTERIM: "Interim look at delivery days 1 to 90, not updated. No conclusion is drawn from it.",
    Phase.PRIMARY: "Primary analysis: the only one that draws conclusions on H1 to H5.",
    Phase.FINAL: "Final analysis of delivery days 1 to 365. It is reported next to the conclusions "
    "of the primary analysis and does not replace them.",
}
H6_RANGE = (0.75, 0.85)
H6_MODEL, H6_ZONE, H6_LAST_DAY = "gbm_v1", "SE3", 180


class TooEarly(Exception):
    """Significance tests on live data are not allowed yet."""


@dataclass(frozen=True)
class Comparison:
    """A registered MAE comparison: is A more accurate than B, or do they differ at all?"""

    id: str
    model_a: str
    model_b: str
    zone: str
    two_sided: bool
    confirmatory: bool
    statement: str


COMPARISONS = (
    Comparison("H1", "gbm_v1", "naive_sd", "SE3", False, True, "gbm_v1 has a lower MAE than naive_sd in SE3"),
    Comparison("H2", "gbm_v1", "naive_sd", "SE4", False, True, "gbm_v1 has a lower MAE than naive_sd in SE4"),
    Comparison("H3", "lear_v1", "naive_sd", "SE3", False, True, "lear_v1 has a lower MAE than naive_sd in SE3"),
    Comparison("H4", "gbm_v1", "lear_v1", "SE3", True, True, "gbm_v1 and lear_v1 differ in MAE in SE3"),
    # registered as "claude_v1 has a higher MAE than gbm_v1": the same as gbm_v1 being lower
    Comparison("H5", "gbm_v1", "claude_v1", "SE3", False, True, "claude_v1 has a higher MAE than gbm_v1 in SE3"),
    # registered without a zone; SE3 is the zone of the primary endpoint
    Comparison("H7", "gbm_adaptive_v1", "gbm_v1", "SE3", True, False, "gbm_adaptive_v1 and gbm_v1 differ in MAE in SE3"),
)  # fmt: skip


def p_value(statistic: float, two_sided: bool) -> float:
    """Normal p-value. One-sided: A more accurate than B, a negative statistic."""
    return float(2 * norm.sf(abs(statistic)) if two_sided else norm.cdf(statistic))


def cutoff(rows: pd.DataFrame, launch: date, checkpoint: Phase) -> date:
    """The last delivery day a checkpoint's analysis uses; later days never enter it."""
    if checkpoint is Phase.PRIMARY:
        return common_days(rows, *PRIMARY_ENDPOINT)[PRIMARY_COMMON_DAYS - 1]
    last_day = INTERIM_DAY if checkpoint is Phase.INTERIM else FINAL_DAY
    return launch + timedelta(days=last_day - 1)


def compare(rows: pd.DataFrame, comparison: Comparison) -> dict[str, Any]:
    """One registered comparison on its pair's common days, without Holm's correction."""
    in_zone = rows[rows["zone"] == comparison.zone]
    maes = in_zone.pivot(index="target_day", columns="model_id", values="mae")
    maes = maes.reindex(columns=[comparison.model_a, comparison.model_b]).dropna().astype(float)
    record = {
        "id": comparison.id,
        "statement": comparison.statement,
        "model_a": comparison.model_a,
        "model_b": comparison.model_b,
        "zone": comparison.zone,
        "two_sided": comparison.two_sided,
        "confirmatory": comparison.confirmatory,
        "n": len(maes),
    }
    if len(maes) < dm_test.MIN_COMMON_DAYS:
        return record | {"note": "too few common days"}
    a, b = maes[comparison.model_a], maes[comparison.model_b]
    result = dm_test.dm_test((a - b).to_numpy())
    return record | {
        "mae_a": float(a.mean()),
        "mae_b": float(b.mean()),
        "mean_differential": result.mean_differential,
        "statistic": result.statistic,
        "p_value": p_value(result.statistic, comparison.two_sided),
        "statistic_hac": result.statistic_hac,
        "p_value_hac": p_value(result.statistic_hac, comparison.two_sided),
        "hac_lag": result.hac_lag,
    }


def add_holm(records: list[dict[str, Any]]) -> None:
    """Holm-adjusted p-values across the registered family H1 to H5, for each statistic.

    The family always has five members: one that cannot be tested counts as
    p = 1, so a missing model never makes the correction milder.
    """
    family = [r for r in records if r["confirmatory"]]
    for name in (MAIN_STATISTIC, ROBUSTNESS_STATISTIC):
        adjusted = dm_test.holm({r["id"]: r.get(name, 1.0) for r in family})
        for r in family:
            if name in r:
                r[f"{name}_holm"] = adjusted[r["id"]]


def _h6_days(rows: pd.DataFrame, launch: date, calibrated_days: set[date]) -> pd.DataFrame:
    last = launch + timedelta(days=H6_LAST_DAY - 1)
    used = rows[(rows["model_id"] == H6_MODEL) & (rows["zone"] == H6_ZONE)]
    return used[used["target_day"].isin(calibrated_days) & (used["target_day"] <= last)]


def coverage(rows: pd.DataFrame, launch: date, calibrated_days: set[date]) -> dict[str, Any]:
    """H6: 80% interval coverage of ``gbm_v1`` in SE3, first calibrated day to day 180.

    A plain average, so it may be shown at any time. The bootstrap interval of
    amendment 8 is added by ``evaluate`` only, behind the lock.
    """
    used = _h6_days(rows, launch, calibrated_days)
    value = float(used["coverage"].astype(float).mean()) if len(used) else None
    return {
        "id": "H6",
        "statement": "gbm_v1's 80% interval covers 75% to 85% of the hours in SE3",
        "confirmatory": False,
        "n": len(used),
        "first_day": used["target_day"].min().isoformat() if len(used) else None,
        "coverage": value,
        "in_range": None if value is None else H6_RANGE[0] <= value <= H6_RANGE[1],
    }


def calibrated_days(forecasts_dir: Path) -> set[date]:
    """Delivery days whose ``gbm_v1`` SE3 interval was conformally adjusted (q is set)."""
    days = set()
    for path in forecasts_dir.glob(f"*/{H6_MODEL}.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        zone = document.get("calibration", {}).get("zones", {}).get(H6_ZONE)
        if zone is not None and zone["q"] is not None:
            days.add(date.fromisoformat(document["target_date"]))
    return days


def evaluate(
    rows: pd.DataFrame, launch: date, calibrated: set[date], checkpoint: Phase | None = None
) -> dict[str, Any]:
    """H1 to H7 at ``checkpoint`` (default: the current phase), on that checkpoint's days only.

    ``rows`` are official daily scores (``reports.official_rows``). Raises
    ``TooEarly`` before day 90, or for a checkpoint that has not been reached.
    """
    now, day = current(rows, launch)
    checkpoint = checkpoint or now
    order = list(Phase)
    if not now.tests_allowed or not checkpoint.tests_allowed:
        raise TooEarly(f"day {day}: no significance tests on live data before day 90")
    if order.index(checkpoint) > order.index(now):
        raise TooEarly(f"day {day}: the {checkpoint} analysis has not been reached")
    last = cutoff(rows, launch, checkpoint)
    used = rows[rows["target_day"] <= last]
    records = [compare(used, c) for c in COMPARISONS]
    add_holm(records)
    if checkpoint is Phase.PRIMARY:  # conclusions are drawn once
        for r in records:
            if r["confirmatory"] and "p_value" in r:
                r["supported"] = r[f"{MAIN_STATISTIC}_holm"] < ALPHA
                robust = r[f"{ROBUSTNESS_STATISTIC}_holm"] < ALPHA
                r["robust"] = robust == r["supported"]
    interval = supplements.coverage_interval(_h6_days(used, launch, calibrated)["coverage"])
    records.append(coverage(used, launch, calibrated) | {"bootstrap_interval": interval})
    records.sort(key=lambda r: r["id"])
    return {
        "checkpoint": str(checkpoint),
        "label": LABELS[checkpoint],
        "last_day": last.isoformat(),
        "alpha": ALPHA,
        "main_statistic": MAIN_STATISTIC,
        "hypotheses": records,
    }
