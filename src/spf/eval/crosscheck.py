"""Do ENTSO-E and elprisetjustnu.se publish the same day-ahead prices? (``spf crosscheck``)

A reproducible check over a fixed set of delivery days (``crosscheck_days`` in
``config/settings.yaml``): hourly days, the first 15-minute day and both 2026
DST days, all four zones. Both sources are read from the raw store (fetched
first if missing) and compared period by period. The result is written to
``reports/crosscheck.md`` and ``reports/crosscheck.json``.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data.store import load_raw, raw_path, save_raw
from spf.data.validate import CROSS_CHECK_TOLERANCE
from spf.sources import elpris, entsoe
from spf.sources.http import HttpGetter


def configured_days() -> list[date]:
    return [date.fromisoformat(day) for day in settings()["crosscheck_days"]]


def _entsoe_candidates(root: Path, day: date, zone: str) -> list[Path]:
    return [
        raw_path(entsoe.SOURCE, f"{day:%Y}/{day.isoformat()}_{zone}", root),
        raw_path(entsoe.SOURCE, f"{day:%Y}/{day:%Y-%m}_{zone}", root),
    ]


def ensure_raw(client: HttpGetter, root: Path, days: list[date], token: str | None) -> list[str]:
    """Fetch whichever source is missing from the raw store for these days."""
    notes = []
    for day in days:
        for zone in zones():
            path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
            if not path.exists():
                raw = elpris.fetch_day(client, day, zone)
                if raw is not None:
                    save_raw(path, raw)
                else:
                    notes.append(f"elprisetjustnu has no data for {day} {zone}")
            if any(p.exists() for p in _entsoe_candidates(root, day, zone)):
                continue
            if token is None:
                notes.append(f"ENTSO-E {day} {zone} missing and no token set")
                continue
            start = timeutil.local_midnight_utc(day)
            eic = settings()["zones"][zone]["eic"]
            raw = entsoe.fetch_day_ahead(client, token, eic, start, start + timedelta(days=1))
            if raw is not None:
                save_raw(_entsoe_candidates(root, day, zone)[0], raw)
    return notes


def _periods(root: Path, day: date, zone: str) -> tuple[dict | None, dict | None]:
    """{period start: EUR/MWh} from each source for one zone-day, or None if absent."""
    entsoe_prices = None
    for path in _entsoe_candidates(root, day, zone):
        if path.exists():
            entsoe_prices = {
                p.start_utc: p.eur_mwh
                for p in entsoe.parse_day_ahead(load_raw(path).body)
                if timeutil.local_date(p.start_utc) == day
            }
            break
    elpris_path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
    elpris_prices = None
    if elpris_path.exists():
        elpris_prices = {
            p.start_utc: p.eur_mwh for p in elpris.parse_periods(load_raw(elpris_path).body)
        }
    return entsoe_prices, elpris_prices


def run(days: list[date], root: Path = REPO_ROOT) -> dict[str, Any]:
    """Compare the two sources for every zone on ``days``."""
    rows = []
    for day in days:
        for zone in zones():
            ours, theirs = _periods(root, day, zone)
            same_periods = ours is not None and theirs is not None and ours.keys() == theirs.keys()
            difference = (
                max(abs(ours[k] - theirs[k]) for k in ours) if same_periods and ours else None
            )
            rows.append(
                {
                    "day": day.isoformat(),
                    "zone": zone,
                    "expected_periods": timeutil.periods_in_day(day),
                    "entsoe_periods": len(ours) if ours is not None else None,
                    "elprisetjustnu_periods": len(theirs) if theirs is not None else None,
                    "same_periods": same_periods,
                    "max_abs_diff_eur_mwh": round(difference, 6)
                    if difference is not None
                    else None,
                }
            )
    compared = [r for r in rows if r["same_periods"]]
    largest = max((r["max_abs_diff_eur_mwh"] for r in compared), default=None)
    return {
        "generated_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "days": [d.isoformat() for d in days],
        "zones": zones(),
        "tolerance_eur_mwh": CROSS_CHECK_TOLERANCE,
        "zone_days": len(rows),
        "zone_days_compared": len(compared),
        "periods_compared": sum(r["entsoe_periods"] for r in compared),
        "largest_abs_diff_eur_mwh": largest,
        "all_within_tolerance": bool(compared)
        and len(compared) == len(rows)
        and largest <= CROSS_CHECK_TOLERANCE,
        "rows": rows,
    }


def to_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# ENTSO-E vs elprisetjustnu.se cross-check",
        "",
        f"Generated {result['generated_at_utc']} by `uv run spf crosscheck`. Both sources' day-ahead",
        "prices are compared period by period (15 or 60 minutes, EUR/MWh) for a fixed set of",
        "delivery days: hourly days, the first 15-minute day and both 2026 DST days.",
        "",
        f"- Zone-days compared: {result['zone_days_compared']} of {result['zone_days']}",
        f"- Periods compared: {result['periods_compared']}",
        f"- Largest absolute difference: {result['largest_abs_diff_eur_mwh']:.4f} EUR/MWh"
        if result["largest_abs_diff_eur_mwh"] is not None
        else "- Largest absolute difference: n/a",
        f"- Tolerance: {result['tolerance_eur_mwh']} EUR/MWh (both publish two decimals); "
        + (
            "all within tolerance."
            if result["all_within_tolerance"]
            else "NOT all within tolerance."
        ),
        "",
        "| Day | Zone | Expected periods | ENTSO-E | elprisetjustnu | Largest difference |",
        "|---|---|---|---|---|---|",
    ]
    for r in result["rows"]:
        diff = (
            f"{r['max_abs_diff_eur_mwh']:.4f}"
            if r["max_abs_diff_eur_mwh"] is not None
            else "not comparable"
        )
        lines.append(
            f"| {r['day']} | {r['zone']} | {r['expected_periods']} | {r['entsoe_periods'] or '-'} | "
            f"{r['elprisetjustnu_periods'] or '-'} | {diff} |"
        )
    return "\n".join(lines) + "\n"


def write(result: dict[str, Any], root: Path = REPO_ROOT) -> tuple[Path, Path]:
    folder = root / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    md, js = folder / "crosscheck.md", folder / "crosscheck.json"
    md.write_text(to_markdown(result), encoding="utf-8")
    js.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return md, js
