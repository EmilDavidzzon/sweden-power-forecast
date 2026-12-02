"""Human-readable outputs: the README leaderboard and monthly reports."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from spf.eval import metrics

LEADERBOARD_START = "<!-- LEADERBOARD:START -->"
LEADERBOARD_END = "<!-- LEADERBOARD:END -->"


def _fmt(value: Any, digits: int = 2, percent: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.0f}%" if percent else f"{value:.{digits}f}"


def official_rows(scores_dir: Path) -> pd.DataFrame:
    """One row per officially scored (model, zone, day), with every daily metric."""
    rows = []
    for path in sorted((scores_dir / "daily").glob("*.json")):
        score = json.loads(path.read_text(encoding="utf-8"))
        day = date.fromisoformat(score["target_date"])
        for model_id, result in score["models"].items():
            if not result["scored"]:
                continue
            for zone, values in result["zones"].items():
                rows.append({"model_id": model_id, "zone": zone, "target_day": day, **values})
    columns = ["model_id", "zone", "target_day", *metrics.METRICS]
    return pd.DataFrame(rows, columns=columns)


def leaderboard_markdown(summary: dict[str, Any]) -> str:
    """All-zone leaderboard since launch, sorted by MAE, with n next to every model."""
    if not summary.get("n_days"):
        return "No scored days yet."
    rows = [r for r in summary["since_launch"] if r["zone"] == "all"]
    rows.sort(key=lambda r: r["mae"])
    lines = [
        f"Interim results, {summary['first_scored_day']} to {summary['last_scored_day']}, all four zones. "
        "Lower is better; rMAE < 1 beats `naive_d7`.",
        "",
        "| Model | MAE (EUR/MWh) | rMAE | 80% coverage | Cheapest-3h regret | n days |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['model_id']}` | {_fmt(r['mae'])} | {_fmt(r['rmae'])} | "
            f"{_fmt(r['coverage'], percent=True)} | {_fmt(r['cheapest_window_regret'])} | {r['n']} |"
        )
    return "\n".join(lines)


def replace_section(path: Path, start: str, end: str, text: str) -> bool:
    """Replace the text between two marker lines; False if the markers are absent."""
    content = path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(start) + ".*?" + re.escape(end), re.S)
    if not pattern.search(content):
        return False
    path.write_text(pattern.sub(lambda _: f"{start}\n{text}\n{end}", content), encoding="utf-8")
    return True


def update_readme(readme: Path, table: str) -> bool:
    """Replace the leaderboard between its markers; False if the markers are absent."""
    return replace_section(readme, LEADERBOARD_START, LEADERBOARD_END, table)


def monthly_report(month: str, scores_dir: Path) -> str:
    """Metrics per model and zone for one month, plus every exclusion (SPEC.md 13)."""
    rows = official_rows(scores_dir)
    rows = rows[rows["target_day"].map(lambda d: f"{d:%Y-%m}" == month)]
    summary = metrics.summarize(rows)
    lines = [
        f"# Monthly report {month}",
        "",
        "Interim, descriptive only. Live forecasts issued before gate closure; see PREREGISTRATION.md.",
        "",
        "| Model | Zone | MAE | RMSE | rMAE | Pinball | Coverage | Regret | n |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in summary.sort_values(["zone", "mae"]).to_dict("records"):
        lines.append(
            f"| `{r['model_id']}` | {r['zone']} | {_fmt(r['mae'])} | {_fmt(r['rmse'])} | {_fmt(r['rmae'])} | "
            f"{_fmt(r['pinball'])} | {_fmt(r['coverage'], percent=True)} | "
            f"{_fmt(r['cheapest_window_regret'])} | {r['n']} |"
        )
    lines += ["", "## Exclusions", ""]
    exclusions = []
    for path in sorted((scores_dir / "daily").glob(f"{month}-*.json")):
        score = json.loads(path.read_text(encoding="utf-8"))
        for model_id, result in score["models"].items():
            if not result["scored"]:
                exclusions.append(f"- {score['target_date']} `{model_id}`: {result['reason']}")
    lines += exclusions or ["None."]
    return "\n".join(lines) + "\n"
