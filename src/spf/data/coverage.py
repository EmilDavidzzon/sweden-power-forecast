"""Coverage of the processed history: which days and runs exist, and every gap."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd

from spf.config import zones
from spf.data.processed import WEATHER_PREVIOUS_DAY2, WEATHER_SINGLE_RUN
from spf.pipeline.backfill import days_between
from spf.sources import openmeteo


def _months(start: date, end: date) -> list[str]:
    return sorted({f"{day:%Y-%m}" for day in days_between(start, end)})


def price_coverage(checks: pd.DataFrame, start: date, end: date) -> tuple[pd.DataFrame, list[str]]:
    """Valid (used) days per zone and month, plus a list of every gap."""
    used = checks[checks["used"]]
    used_days = {(row.zone, row.delivery_day): row.source for row in used.itertuples()}
    rows, gaps = [], []
    for month in _months(start, end):
        days = [d for d in days_between(start, end) if f"{d:%Y-%m}" == month]
        row: dict[str, object] = {"month": month, "days": len(days)}
        sources: set[str] = set()
        for zone in zones():
            have = [d for d in days if (zone, d) in used_days]
            sources.update(used_days[(zone, d)] for d in have)
            row[zone] = len(have)
            gaps.extend(f"prices {zone} {d}" for d in days if (zone, d) not in used_days)
        row["source"] = ", ".join(sorted(sources)) or "-"
        rows.append(row)
    return pd.DataFrame(rows), gaps


def weather_coverage(
    weather: pd.DataFrame, start: date, end: date
) -> tuple[pd.DataFrame, list[str]]:
    """Per month: target days whose forecast has a 00 UTC run, a previous-runs fill, or nothing."""
    start = max(start, openmeteo.FIRST_SINGLE_RUN.date())
    runs = set()
    filled = set()
    if not weather.empty:
        single = weather[weather["source"] == WEATHER_SINGLE_RUN]
        runs = {t.date() for t in single["run_init_utc"].unique() if t.hour == 0}
        previous = weather[weather["source"] == WEATHER_PREVIOUS_DAY2]
        filled = {t.date() for t in previous["valid_time_utc"]}
    rows, gaps = [], []
    for month in _months(start, end):
        days = [d for d in days_between(start, end) if f"{d:%Y-%m}" == month]
        have_run = [d for d in days if d in runs]
        fill = [d for d in days if d not in runs and d + timedelta(days=1) in filled]
        missing = [d for d in days if d not in runs and d not in fill]
        rows.append(
            {
                "month": month,
                "days": len(days),
                "00 UTC runs": len(have_run),
                "filled (previous runs)": len(fill),
                "missing": len(missing),
            }
        )
        gaps.extend(f"weather run {d} (target day {d + timedelta(days=1)})" for d in missing)
    return pd.DataFrame(rows), gaps


def markdown_table(frame: pd.DataFrame, floatfmt: str = "") -> str:
    """A GitHub markdown table of a data frame."""
    header = "| " + " | ".join(frame.columns) + " |"
    rule = "|" + "|".join("---" for _ in frame.columns) + "|"

    def cell(value: object) -> str:
        return format(value, floatfmt) if isinstance(value, float) and floatfmt else str(value)

    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([header, rule, *body])


def coverage_report(checks: pd.DataFrame, weather: pd.DataFrame, start: date, end: date) -> str:
    """A markdown report of price and weather coverage with every gap listed."""
    prices, price_gaps = price_coverage(checks, start, end)
    runs, weather_gaps = weather_coverage(weather, start, end)
    failed = checks[~checks["ok"]]
    compared = checks.dropna(subset=["cross_check_max_abs_diff"])
    differences = compared.groupby(["zone", "delivery_day"])["cross_check_max_abs_diff"].max()
    lines = [
        "# Data coverage",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `spf coverage` for {start} to {end}.",
        "",
        "## Prices (valid days used, per zone)",
        "",
        markdown_table(prices),
        "",
        f"Zone-days that failed validation in some source: {len(failed)}.",
        f"Cross-check against ENTSO-E (local copy, never committed, so 0 on a fresh clone): "
        f"{len(differences)} zone-days compared; largest difference "
        f"{differences.max() if len(differences) else 0:.4f} EUR/MWh.",
        "",
        "## Weather (ECMWF IFS 00 UTC run of day D, used for target day D+1)",
        "",
        markdown_table(runs),
        "",
        "## Gaps",
        "",
        *([f"- {gap}" for gap in price_gaps + weather_gaps] or ["None."]),
        "",
    ]
    if not failed.empty:
        lines += ["## Validation issues", ""]
        lines += [
            f"- {r.zone} {r.delivery_day} {r.source}: {r.issues}" for r in failed.itertuples()
        ]
        lines.append("")
    return "\n".join(lines)
