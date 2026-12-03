"""The backtest report (SPEC.md Section 12): ``backtest/report.md`` and ``report.json``.

The backtest forecasts are scored with the live metric functions and the live
Diebold-Mariano code. The report adds the diagnostics wanted before the
recipes freeze: GBM interval coverage and width per zone and month, each LEAR
calibration window on its own, the shift test, and (``spf.eval.cqr_compare``)
the conformal calibration option. Every number is labelled as a backtest
(hard rule 6) and every metric comes with its ``n`` (hard rule 9).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from spf.config import REPO_ROOT
from spf.data.coverage import markdown_table
from spf.eval import cqr_compare, metrics
from spf.pipeline import backtest
from spf.pipeline.score import dm_tests

GBM_MODELS = ("gbm_v1", "gbm_adaptive_v1")
LEAR_MODEL = "lear_v1"
LEAR_INPUTS = 107  # 96 price lags, 4 weather inputs, 7 weekday dummies
ALMOST_NOTHING = 5  # a window keeping fewer inputs than this on average is flagged
STATEMENT = (
    "**This is a backtest, not a result.** It replays the live code path on history before "
    "launch to check the pipeline. It is not part of the live track record, is never scored "
    "officially and must not be quoted as performance (SPEC.md Section 12, hard rule 6)."
)


# --- Scores -------------------------------------------------------------------


def truth_by_day(hourly: pd.DataFrame) -> dict[tuple[str, date], np.ndarray]:
    """Local-hour truth per (zone, delivery day)."""
    return {
        (zone, day): group.sort_values("hour_start_utc")["eur_mwh"].to_numpy()
        for (zone, day), group in hourly.groupby(["zone", "delivery_day"])
    }


def daily_scores(forecasts: pd.DataFrame, hourly: pd.DataFrame) -> pd.DataFrame:
    """Section 8 metrics per (run, model, zone, target day), as in the live score files."""
    truth = truth_by_day(hourly)
    rows = []
    keys = ["run", "model_id", "zone", "target_day"]
    for (run, model_id, zone, day), group in forecasts.groupby(keys, sort=True):
        group = group.sort_values("hour")
        if group["y"].isna().any():
            continue  # no confirmed truth for this zone-day
        has_interval = group["p10"].notna().all()
        scores = metrics.score_day(
            truth=group["y"].to_numpy(),
            p50=group["p50"].to_numpy(),
            p10=group["p10"].to_numpy() if has_interval else None,
            p90=group["p90"].to_numpy() if has_interval else None,
            previous_truth=truth.get((zone, day - timedelta(days=1))),
        )
        rows.append({"run": run, "model_id": model_id, "zone": zone, "target_day": day, **scores})
    return pd.DataFrame(rows, columns=[*keys, *metrics.METRICS])


def _month(day: date) -> str:
    return f"{day:%Y-%m}"


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(frame.replace({np.nan: None}).to_json(orient="records", date_format="iso"))


def _num(value: Any, digits: int = 2) -> str:
    return "-" if value is None or pd.isna(value) else f"{value:.{digits}f}"


def _pct(value: Any) -> str:
    return "-" if value is None or pd.isna(value) else f"{value * 100:.0f}%"


# --- Diagnostics ----------------------------------------------------------------


def gbm_intervals(daily: pd.DataFrame) -> pd.DataFrame:
    """80% coverage and mean width per GBM model, zone and month, plus an overall row."""
    rows = daily[daily["model_id"].isin(GBM_MODELS)].copy()
    rows["month"] = rows["target_day"].map(_month)
    overall = rows.assign(month="overall")
    grouped = pd.concat([rows, overall]).groupby(["model_id", "month", "zone"])
    return grouped.agg(
        coverage=("coverage", "mean"), width=("interval_width", "mean"), n=("target_day", "size")
    ).reset_index()


def lear_windows(windows: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Each calibration window on its own next to lear_v1's combined forecast, same days.

    One row per zone and window (and an all-zone row per window): days on which
    the window was fitted, mean training days, mean inputs kept by the lasso,
    the window's own MAE and lear_v1's MAE on those days.
    """
    window_daily = (
        windows.dropna(subset=["y"])
        .assign(abs_error=lambda f: (f["y"] - f["p50"]).abs())
        .groupby(["zone", "window_days", "target_day"])
        .agg(
            mae=("abs_error", "mean"),
            selected=("selected_inputs", "first"),
            training=("training_days", "first"),
        )
        .reset_index()
    )
    combined = daily[daily["model_id"] == LEAR_MODEL].set_index(["zone", "target_day"])["mae"]
    window_daily["lear_mae"] = [
        combined.get((zone, day), np.nan)
        for zone, day in zip(window_daily["zone"], window_daily["target_day"], strict=True)
    ]
    window_daily = window_daily.dropna(subset=["lear_mae"])
    pooled = window_daily.assign(zone="all")
    out = (
        pd.concat([window_daily, pooled])
        .groupby(["zone", "window_days"])
        .agg(
            n=("target_day", "size"),
            training_days=("training", "mean"),
            selected_inputs=("selected", "mean"),
            window_mae=("mae", "mean"),
            lear_v1_mae=("lear_mae", "mean"),
        )
        .reset_index()
    )
    out["flag_almost_nothing"] = out["selected_inputs"] < ALMOST_NOTHING
    return out


def shift_test(daily: pd.DataFrame) -> pd.DataFrame:
    """MAE with live-timed weather vs weather one day older, on the same zone-days."""
    base = daily[daily["run"] == backtest.MAIN]
    shifted = daily[daily["run"] == backtest.SHIFT]
    paired = base.merge(
        shifted, on=["model_id", "zone", "target_day"], suffixes=("_live", "_shifted")
    )
    pooled = paired.assign(zone="all")
    out = (
        pd.concat([paired, pooled])
        .groupby(["model_id", "zone"])
        .agg(
            n=("target_day", "size"),
            mae_live=("mae_live", "mean"),
            mae_shifted=("mae_shifted", "mean"),
        )
        .reset_index()
    )
    out["change"] = out["mae_shifted"] / out["mae_live"] - 1
    return out


# --- Report -------------------------------------------------------------------


def build(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Score the stored backtest and return the report as JSON-ready data plus markdown."""
    folder = backtest.backtest_dir(root)
    forecasts = pd.read_parquet(folder / backtest.FORECASTS_FILE)
    forecasts["target_day"] = pd.to_datetime(forecasts["target_day"]).dt.date
    statuses = pd.read_csv(folder / backtest.STATUS_FILE)
    runs = json.loads((folder / backtest.RUNS_FILE).read_text(encoding="utf-8"))
    hourly = backtest.load_hourly(root)
    daily = daily_scores(forecasts, hourly)
    main = daily[daily["run"] == backtest.MAIN].drop(columns="run")

    summary = metrics.summarize(main)
    months = sorted({_month(d) for d in main["target_day"]})
    by_month = {
        month: metrics.summarize(main[main["target_day"].map(_month) == month]) for month in months
    }
    tests = dm_tests(main)
    intervals = gbm_intervals(main)
    lear_path = folder / backtest.LEAR_FILE
    lear = pd.DataFrame()
    if lear_path.exists():
        windows = pd.read_parquet(lear_path)
        windows["target_day"] = pd.to_datetime(windows["target_day"]).dt.date
        lear = lear_windows(windows, main)
    shift = shift_test(daily)
    cqr = cqr_compare.compare(forecasts)
    status_counts = (
        statuses.groupby(["run", "model_id", "status"]).size().rename("days").reset_index()
    )
    weather_counts = (
        statuses.drop_duplicates(["run", "target_day"])
        .groupby(["run", "weather_source"])
        .size()
        .rename("days")
        .reset_index()
    )
    data = {
        "label": "backtest (not a result; SPEC.md Section 12)",
        "generated_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "runs": runs,
        "statuses": _records(status_counts),
        "weather_sources": _records(weather_counts),
        "summary": _records(summary),
        "by_month": {month: _records(frame) for month, frame in by_month.items()},
        "dm_tests": tests,
        "gbm_intervals": _records(intervals),
        "lear_windows": _records(lear),
        "shift_test": _records(shift),
        "cqr": cqr_compare.to_json(cqr),
    }
    data["markdown"] = to_markdown(
        data, summary, by_month, intervals, lear, shift, cqr_compare.markdown(cqr)
    )
    return data


def _run_line(run: dict[str, Any]) -> str:
    weather = "weather one day older" if run["weather_lag_days"] else "live weather timing"
    return (
        f"`{run['label']}`: {run['start']} to {run['end']}, {run['days']} days, {weather}, "
        f"{run['seconds'] / 60:.1f} minutes on {run['workers']} worker process(es)"
    )


def to_markdown(
    data: dict[str, Any],
    summary: pd.DataFrame,
    by_month: dict[str, pd.DataFrame],
    intervals: pd.DataFrame,
    lear: pd.DataFrame,
    shift: pd.DataFrame,
    cqr_lines: list[str],
) -> str:
    runs = data["runs"]
    main = next((r for r in runs if r["label"] == backtest.MAIN), runs[0])
    lines = [
        "# Backtest report",
        "",
        STATEMENT,
        "",
        f"Generated {data['generated_at_utc']} by `uv run spf backtest` at code commit "
        f"`{main.get('code_commit')}`.",
        "",
        "## Setup",
        "",
        "- Simulated issue time 08:00 UTC on the day before delivery; every input is "
        "point-in-time and the availability assertions are on.",
        "- Refit: daily, exactly as live (`spf.pipeline.forecast.run_model`).",
        *(
            [
                f"- Deviation from SPEC.md Section 13: the runs took "
                f"{minutes:.0f} minutes in all, more than the guide of about 60 minutes after "
                "which SPEC asks for a weekly refit. The daily refit was kept because it is "
                "exactly the live code path (approved at STOP 3, 2026-12-03)."
            ]
            if (minutes := sum(r["seconds"] for r in runs) / 60) > 60
            else []
        ),
        "- Not backtested: `claude_v1` (hard rule 7) and `external_unagi` (no history).",
        *(f"- Run {_run_line(run)}." for run in runs),
        "",
        "Weather source per target day:",
        "",
        markdown_table(pd.DataFrame(data["weather_sources"])),
        "",
        "Model status per target day (`missing_source` means an input was missing; "
        "`failed` would be a bug):",
        "",
        markdown_table(pd.DataFrame(data["statuses"])),
        "",
        "## Accuracy by model and zone",
        "",
        "EUR/MWh, mean over days. rMAE divides by `naive_d7`'s MAE on the same days "
        "(Lago et al. 2021). Pinball, coverage and width only for models with intervals.",
        "",
    ]
    table = pd.DataFrame(
        {
            "Model": summary["model_id"].map(lambda m: f"`{m}`"),
            "Zone": summary["zone"],
            "n": summary["n"],
            "MAE": summary["mae"].map(_num),
            "RMSE": summary["rmse"].map(_num),
            "rMAE (n)": [
                f"{_num(r, 3)} ({n})"
                for r, n in zip(summary["rmae"], summary["n_rmae"], strict=True)
            ],
            "Daily-mean error": summary["daily_mean_error"].map(_num),
            "Pinball": summary["pinball"].map(_num),
            "80% coverage": summary["coverage"].map(_pct),
            "Width": summary["interval_width"].map(_num),
            "Cheapest-3h regret": summary["cheapest_window_regret"].map(_num),
            "Cheapest-3h hit": summary["cheapest_window_hit"].map(_pct),
            "Direction": summary["direction_correct"].map(_pct),
        }
    ).sort_values(["Zone", "MAE"])
    lines += [markdown_table(table), "", "## By month (all four zones)", "", "MAE (n days).", ""]
    month_rows = []
    for month, frame in by_month.items():
        all_zones = frame[frame["zone"] == "all"].set_index("model_id")
        month_rows.append(
            {"Month": month}
            | {
                f"`{m}`": f"{_num(all_zones.loc[m, 'mae'])} ({all_zones.loc[m, 'n']})"
                for m in all_zones.index
            }
        )
    lines += [markdown_table(pd.DataFrame(month_rows).fillna("-")), ""]

    lines += [
        "## Diebold-Mariano tests",
        "",
        "One-sided multivariate L1 test (Lago et al. 2021): a negative mean differential and a "
        "small p-value say the model beat the reference. No correction for multiple tests: the "
        "pre-registered family applies to the live experiment only.",
        "",
    ]
    tests = pd.DataFrame(data["dm_tests"])
    if tests.empty:
        lines += ["Fewer than 30 common days: no tests.", ""]
    else:
        tests = tests.sort_values(["zone", "versus", "model_id"])
        lines += [
            markdown_table(
                pd.DataFrame(
                    {
                        "Model": tests["model_id"].map(lambda m: f"`{m}`"),
                        "Versus": tests["versus"].map(lambda m: f"`{m}`"),
                        "Zone": tests["zone"],
                        "n": tests["n"],
                        "Mean differential": tests["mean_differential"].map(_num),
                        "DM": tests["statistic"].map(_num),
                        "p": tests["p_value"].map(lambda p: _num(p, 4)),
                        "p (HAC)": tests["p_value_hac"].map(lambda p: _num(p, 4)),
                    }
                )
            ),
            "",
        ]

    lines += [
        "## GBM intervals: coverage and width",
        "",
        "Share of hours inside [P10, P90] (target 80%) / mean width in EUR/MWh, uncalibrated.",
        "",
    ]
    for model_id in GBM_MODELS:
        rows = intervals[intervals["model_id"] == model_id]
        if rows.empty:
            continue
        cells = []
        for month, group in rows.groupby("month", sort=True):
            by_zone = group.set_index("zone")
            cells.append(
                {"Month": month, "n days": int(by_zone["n"].max())}
                | {
                    zone: f"{_pct(by_zone.loc[zone, 'coverage'])} / {_num(by_zone.loc[zone, 'width'], 1)}"
                    for zone in by_zone.index
                }
            )
        lines += [f"`{model_id}`:", "", markdown_table(pd.DataFrame(cells)), ""]

    lines += [
        "## LEAR calibration windows",
        "",
        f"Each window's own forecast next to `lear_v1` (the mean over windows) on the same days. "
        f"Inputs kept: mean number of non-zero lasso coefficients per hour, of {LEAR_INPUTS}. "
        f"Windows keeping fewer than {ALMOST_NOTHING} are flagged.",
        "",
    ]
    if lear.empty:
        lines += ["No LEAR forecasts in this backtest.", ""]
    else:
        lines += [
            markdown_table(
                pd.DataFrame(
                    {
                        "Zone": lear["zone"],
                        "Window (days)": lear["window_days"],
                        "n days": lear["n"],
                        "Training days": lear["training_days"].map(lambda v: _num(v, 0)),
                        "Inputs kept": lear["selected_inputs"].map(lambda v: _num(v, 1)),
                        "Window MAE": lear["window_mae"].map(_num),
                        "lear_v1 MAE": lear["lear_v1_mae"].map(_num),
                        "Flag": lear["flag_almost_nothing"].map(
                            lambda f: "almost nothing" if f else ""
                        ),
                    }
                )
            ),
            "",
        ]

    lines += [
        "## Shift test",
        "",
        "The last weeks of the period again, with every weather input (training rows "
        "included) taken from the newest forecast public one day before the issue time. "
        "A small loss is expected; a large one would mean the backtest depends on weather "
        "timing that live runs might not get. Models without weather inputs should not change.",
        "",
    ]
    if shift.empty:
        lines += ["No shift test in this backtest.", ""]
    else:
        lines += [
            markdown_table(
                pd.DataFrame(
                    {
                        "Model": shift["model_id"].map(lambda m: f"`{m}`"),
                        "Zone": shift["zone"],
                        "n": shift["n"],
                        "MAE, live timing": shift["mae_live"].map(_num),
                        "MAE, weather one day older": shift["mae_shifted"].map(_num),
                        "Change": shift["change"].map(lambda c: f"{c * 100:+.1f}%"),
                    }
                ).sort_values(["Zone", "Model"])
            ),
            "",
        ]

    lines += cqr_lines
    lines += [
        "## Before trusting these numbers",
        "",
        "- Compare the rMAE values with the Nord Pool results in Lago et al. (2021). A backtest "
        "that beats them is an alarm to investigate before launch, not a success.",
        "- Any `failed` status above is a bug to fix before launch.",
        "- The shift test should cost accuracy, not improve it.",
    ]
    return "\n".join(lines) + "\n"


def write(data: dict[str, Any], root: Path = REPO_ROOT) -> tuple[Path, Path]:
    folder = backtest.backtest_dir(root)
    md, js = folder / "report.md", folder / "report.json"
    md.write_text(data["markdown"], encoding="utf-8")
    payload = {key: value for key, value in data.items() if key != "markdown"}
    js.write_text(json.dumps(payload, indent=1, default=str) + "\n", encoding="utf-8")
    return md, js
