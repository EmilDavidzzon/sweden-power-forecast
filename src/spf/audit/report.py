"""``spf audit``: run the checks, optionally the replay, and write the result.

Output: ``reports/audit/YYYY-MM-DD.md`` and ``.json``. The exit code is 1 if an
integrity check fails, that is, if the record itself may be wrong.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from spf.audit import behaviour, replay
from spf.audit.checks import Check, run_checks
from spf.config import REPO_ROOT, settings
from spf.data import processed

ISSUE_TITLE = "Audit: an integrity check failed"
LIVE_MACHINE = "Linux x86_64"  # what GitHub's runners are, and so what made the forecasts


def replay_check(results: list[dict[str, Any]]) -> Check:
    """The replay as one check; only the live runs' own kind of machine can fail it.

    LightGBM trains on features whose last binary digit depends on the
    processor, so another kind of machine can legitimately get other trees.
    """
    machine = results[0]["machine"]
    problems = [
        f"{r['target_date']} {model_id} ({m.get('error') or format(m['max_abs_diff'], '.3g')})"
        for r in results
        for model_id, m in r["models"].items()
        if not m["identical"]
    ]
    n = sum(len(r["models"]) for r in results)
    name = f"Replay of {len(results)} delivery days on {machine}"
    if not problems:
        return Check("forecasts", name, True, f"{n} forecasts identical to the last digit")
    detail = f"{len(problems)} of {n} forecasts differ: {'; '.join(problems[:5])}"
    detail += "; ..." if len(problems) > 5 else ""
    if machine != LIVE_MACHINE:
        detail += f". The live forecasts were made on {LIVE_MACHINE}: repeat it there"
    return Check("forecasts", name, False, detail, integrity=machine == LIVE_MACHINE)


def tables(root: Path) -> dict[str, pd.DataFrame]:
    """Descriptive tables of the models' behaviour, live and backtest apart."""
    live, backtest = behaviour.live_hours(root), behaviour.backtest_hours(root)
    by = ["model_id", "zone"]
    return {
        "Live: bias and quantile calibration": behaviour.summary(live, by),
        "Live: gbm_v1's ten worst zone-days": behaviour.worst_days(live, "gbm_v1"),
        "Backtest: bias and quantile calibration (raw intervals)": behaviour.summary(backtest, by),
        "Backtest: months with a negative mean error": behaviour.negative_bias_months(backtest),
    }


def markdown_table(table: pd.DataFrame) -> str:
    shares = {"above_p50", "below_p10", "above_p90"}

    def text(column: str, value: Any) -> str:
        if isinstance(value, float):
            if pd.isna(value):
                return "-"
            return f"{value:.0%}" if column in shares else f"{value:.1f}"
        return str(value)

    header = "| " + " | ".join(table.columns) + " |\n|" + "---|" * len(table.columns)
    rows = [
        "| " + " | ".join(text(c, v) for c, v in zip(table.columns, row, strict=True)) + " |"
        for row in table.itertuples(index=False)
    ]
    return "\n".join([header, *rows])


def markdown(day: date, checks: list[Check], frames: dict[str, pd.DataFrame]) -> str:
    failed = [c for c in checks if not c.ok and c.integrity]
    verdict = (
        f"**{len(failed)} integrity check(s) failed.**"
        if failed
        else "**Every integrity check passed.**"
    )
    lines = [
        f"# Audit {day}",
        "",
        f"{verdict} Made by `spf audit`; see [METHODOLOGY.md](../../METHODOLOGY.md) for the rules. "
        "A note is something to know about, not an error in the record.",
        "",
        "| Area | Check | Result | Detail |",
        "|---|---|---|---|",
    ]
    for c in checks:
        result = "ok" if c.ok else "FAILED" if c.integrity else "note"
        lines.append(f"| {c.area} | {c.name} | {result} | {c.detail.replace('|', '/')} |")
    lines += [
        "",
        "Errors below are forecast minus actual in EUR/MWh, so a negative mean error is a forecast "
        "that is too low. A calibrated model has 50% of prices above P50 and 10% beyond each end "
        "of its interval. Descriptive only.",
    ]
    for title, frame in frames.items():
        lines += ["", f"## {title}", "", markdown_table(frame)]
    return "\n".join(lines) + "\n"


def run(
    day: date, replay_days: int | None = None, root: Path = REPO_ROOT, out: Path | None = None
) -> list[Check]:
    """Run the audit and write its report; ``replay_days`` 0 replays every delivery day."""
    processed.rebuild_prices(root)
    processed.rebuild_weather(root)
    checks = run_checks(root)
    results = []
    if replay_days is not None:
        results = list(replay.replay(replay.forecast_days(root)[-replay_days:], root))
        checks.append(replay_check(results))
    frames = tables(root)
    folder = out or root / Path(settings()["paths"]["reports"]).parent / "audit"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{day}.md").write_text(markdown(day, checks, frames), encoding="utf-8")
    document = {
        "date": day.isoformat(),
        "checks": [asdict(c) for c in checks],
        "replay": results,
        "tables": {k: json.loads(f.to_json(orient="records")) for k, f in frames.items()},
    }
    (folder / f"{day}.json").write_text(
        json.dumps(document, indent=1, default=str) + "\n", encoding="utf-8"
    )
    return checks
