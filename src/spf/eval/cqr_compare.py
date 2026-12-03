"""Conformal calibration of the GBM intervals in the backtest.

The evidence for the STOP 3 decision on ``spf.models.conformal`` (2026-12-03:
adopted for both GBMs with option A):

1. **Steady state.** On backtest days whose 56-day window is full: coverage,
   width and pinball loss of the uncalibrated and the calibrated intervals,
   per zone and month, and how often the adjustment ``q`` is negative (the
   interval narrowed).
2. **Warm-up after launch.** The two ways to start, side by side:

   - A: the window holds live forecasts only, so nothing is adjusted until
     ``min_days`` (28) of them exist;
   - B: the window starts with the 56 pre-launch days regenerated with the
     live recipe, so adjustments start on launch day. Not adopted: it would
     feed backtest output into live forecasts (hard rule 6).

   Launches are simulated every 28 days. For each, B's seed is the backtest's
   own forecasts of the 56 days before it, the same recipe and inputs a
   pre-launch seed would have used. B's window after launch is therefore the
   steady-state window, and only A needs its own calibration. A and B differ
   only in the first 56 days, reported as days 1-28 (A not yet adjusting) and
   days 29-56 (A on a partial window).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from spf.data.coverage import markdown_table
from spf.eval import metrics
from spf.models import conformal

GBM_MODELS = ("gbm_v1", "gbm_adaptive_v1")
SETTINGS = conformal.ConformalSettings()
LAUNCH_EVERY_DAYS = 28
WARMUP_DAYS = SETTINGS.window_days  # A and B agree from day 57 after launch
PHASES = {"days 1-28": (0, 27), "days 29-56": (28, 55)}  # offsets from launch


def zone_days(frame: pd.DataFrame, low: str, high: str) -> pd.DataFrame:
    """Coverage, width and pinball per (zone, day) of the interval [``low``, ``high``]."""
    rows = []
    for (zone, day), group in frame.dropna(subset=["y"]).groupby(["zone", "target_day"]):
        y = group["y"].to_numpy()
        rows.append(
            {
                "zone": zone,
                "target_day": day,
                "coverage": metrics.coverage(y, group[low], group[high]),
                "width": metrics.interval_width(group[low], group[high]),
                "pinball": metrics.mean_pinball(y, group[low], group["p50"], group[high]),
                "q": group["q"].iloc[0] if "q" in group else np.nan,
            }
        )
    return pd.DataFrame(rows, columns=["zone", "target_day", "coverage", "width", "pinball", "q"])


def _aggregate(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Mean per group plus an all-zone row; q < 0 is the share of adjusted zone-days."""
    pooled = pd.concat([frame, frame.assign(zone="all")], ignore_index=True)
    return (
        pooled.groupby([*keys, "zone"])
        .agg(
            n=("target_day", "size"),
            coverage=("coverage", "mean"),
            width=("width", "mean"),
            pinball=("pinball", "mean"),
            q_negative=(
                "q",
                lambda q: float((q.dropna() < 0).mean()) if q.notna().any() else np.nan,
            ),
        )
        .reset_index()
    )


def _variants(frame: pd.DataFrame) -> pd.DataFrame:
    """Daily scores of the uncalibrated and the calibrated interval, labelled."""
    raw = zone_days(frame.drop(columns="q"), "p10", "p90").assign(variant="uncalibrated")
    calibrated = zone_days(frame, "p10_cal", "p90_cal").assign(variant="calibrated")
    return pd.concat([raw, calibrated], ignore_index=True)


def simulated_launches(first_day: date, last_day: date) -> list[date]:
    """Every 28 days, from the first day with a full seed to the last full warm-up."""
    launches = []
    launch = first_day + timedelta(days=SETTINGS.window_days)
    while launch + timedelta(days=WARMUP_DAYS - 1) <= last_day:
        launches.append(launch)
        launch += timedelta(days=LAUNCH_EVERY_DAYS)
    return launches


def compare_model(rows: pd.DataFrame) -> dict[str, Any]:
    """Steady-state and warm-up comparison for one model's backtest forecasts."""
    rows = rows[
        [
            "zone",
            "target_day",
            "hour",
            "p10",
            "p50",
            "p90",
            "y",
            "issue_time_utc",
            "y_available_at_utc",
        ]
    ]
    first_day, last_day = rows["target_day"].min(), rows["target_day"].max()
    steady = conformal.calibrate(rows, SETTINGS)

    full = steady[steady["calibration_days"] >= SETTINGS.window_days]
    full_days = _variants(full)
    full_days["month"] = full_days["target_day"].map(lambda d: f"{d:%Y-%m}")
    overall = _aggregate(full_days, ["variant"])
    by_month = _aggregate(full_days, ["month", "variant"])

    warmup = []
    launches = simulated_launches(first_day, last_day)
    for launch in launches:
        last = launch + timedelta(days=WARMUP_DAYS - 1)
        days = steady[(steady["target_day"] >= launch) & (steady["target_day"] <= last)]
        option_a = conformal.calibrate(
            rows[(rows["target_day"] >= launch) & (rows["target_day"] <= last)], SETTINGS
        )
        scored = pd.concat(
            [
                zone_days(days.drop(columns="q"), "p10", "p90").assign(variant="uncalibrated"),
                zone_days(option_a, "p10_cal", "p90_cal").assign(variant="A: 28-day minimum"),
                zone_days(days, "p10_cal", "p90_cal").assign(variant="B: 56-day seed"),
            ],
            ignore_index=True,
        )
        offset = scored["target_day"].map(lambda d, start=launch: (d - start).days)
        for phase, (lo, hi) in PHASES.items():
            warmup.append(scored[(offset >= lo) & (offset <= hi)].assign(phase=phase))
    warmup_days = pd.concat(warmup, ignore_index=True) if warmup else pd.DataFrame()
    return {
        "first_day": first_day,
        "last_day": last_day,
        "steady_state": overall,
        "steady_state_by_month": by_month,
        "launches": launches,
        "warmup": _aggregate(warmup_days, ["phase", "variant"]) if warmup else pd.DataFrame(),
    }


def compare(forecasts: pd.DataFrame, run: str = "backtest") -> dict[str, dict[str, Any]]:
    """The comparison for every GBM model in the backtest forecasts."""
    out = {}
    for model_id in GBM_MODELS:
        rows = forecasts[(forecasts["run"] == run) & (forecasts["model_id"] == model_id)]
        if not rows.empty:
            out[model_id] = compare_model(rows)
    return out


# --- Report ---------------------------------------------------------------------


def _pct(value: Any) -> str:
    return "-" if value is None or pd.isna(value) else f"{value * 100:.0f}%"


def _num(value: Any) -> str:
    return "-" if value is None or pd.isna(value) else f"{value:.2f}"


def _side_by_side(frame: pd.DataFrame, keys: list[str], variants: list[str]) -> pd.DataFrame:
    """One row per key, each metric as 'uncalibrated / calibrated ...' in variant order."""
    rows = []
    for key, group in frame.groupby(keys, sort=False):
        by = group.set_index("variant")
        present = [v for v in variants if v in by.index]
        values = key if isinstance(key, tuple) else (key,)
        row = {name.capitalize(): value for name, value in zip(keys, values, strict=True)}
        row["n"] = int(by["n"].max())
        row["Coverage"] = " / ".join(_pct(by.loc[v, "coverage"]) for v in present)
        row["Width"] = " / ".join(_num(by.loc[v, "width"]) for v in present)
        row["Pinball"] = " / ".join(_num(by.loc[v, "pinball"]) for v in present)
        row["q < 0"] = " / ".join(_pct(by.loc[v, "q_negative"]) for v in present[1:])
        rows.append(row)
    return pd.DataFrame(rows)


def markdown(result: dict[str, dict[str, Any]]) -> list[str]:
    """The report section."""
    lines = [
        "## Conformal calibration (CQR): adopted with option A",
        "",
        "Standard two-sided CQR (Romano et al. 2019, `spf.models.conformal`): P10 and P90 move "
        "by the conformal quantile q of the model's own interval misses over the trailing 56 "
        "days, using only truth public at issue time; P50 is unchanged. q < 0 narrows the "
        "interval.",
        "",
        "Decided at STOP 3 (2026-12-03): both GBMs calibrate from launch with option A, live "
        "forecasts only, no adjustment until 28 live days exist. Option B was not adopted because "
        "its seed would feed backtest output into live forecasts (hard rule 6). The tables below "
        "are the evidence for that decision; the backtest's own GBM rows above are uncalibrated.",
        "",
    ]
    if not result:
        return [*lines, "No GBM forecasts in this backtest.", ""]
    steady_variants = ["uncalibrated", "calibrated"]
    warm_variants = ["uncalibrated", "A: 28-day minimum", "B: 56-day seed"]
    for model_id, r in result.items():
        lines += [
            f"### `{model_id}`",
            "",
            "Steady state, days with a full 56-day window: uncalibrated / calibrated. "
            "n counts zone-days; q < 0 is the share of calibrated zone-days whose interval "
            "narrowed.",
            "",
            markdown_table(_side_by_side(r["steady_state"], ["zone"], steady_variants)),
            "",
            "By month, all zones:",
            "",
            markdown_table(
                _side_by_side(
                    r["steady_state_by_month"][r["steady_state_by_month"]["zone"] == "all"],
                    ["month"],
                    steady_variants,
                )
            ),
            "",
        ]
        if r["warmup"].empty:
            lines += ["Too short for a simulated launch with a full warm-up.", ""]
            continue
        launches = r["launches"]
        lines += [
            f"Warm-up after {len(launches)} simulated launches ({launches[0]} to {launches[-1]}, "
            f"every {LAUNCH_EVERY_DAYS} days): uncalibrated / A (28-day minimum, live forecasts "
            "only, adopted) / B (56-day seed, not adopted). In days 1-28 A makes no adjustment "
            "yet. B's seed is the backtest's own forecasts of the 56 days before each launch.",
            "",
            markdown_table(_side_by_side(r["warmup"], ["phase", "zone"], warm_variants)),
            "",
        ]
    return lines


def to_json(result: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
        return frame.replace({np.nan: None}).to_dict("records")

    return {
        model_id: {
            "first_day": r["first_day"].isoformat(),
            "last_day": r["last_day"].isoformat(),
            "simulated_launches": [d.isoformat() for d in r["launches"]],
            "steady_state": records(r["steady_state"]),
            "steady_state_by_month": records(r["steady_state_by_month"]),
            "warmup": records(r["warmup"]),
        }
        for model_id, r in result.items()
    }
