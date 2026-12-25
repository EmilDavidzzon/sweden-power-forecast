"""Human-readable outputs: the README status line and leaderboard, and monthly reports."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from spf.eval import metrics, phase
from spf.models import registry
from spf.pipeline.forecast import uses_weather

STATUS_START = "<!-- STATUS:START -->"
STATUS_END = "<!-- STATUS:END -->"
WEATHER_TEXT = {
    "single_run": "an older ECMWF run",
    "previous_runs_day2": "Previous Runs values (made two days ahead)",
    "forecast_api": "the latest Forecast API run",
    "missing": "no weather at all",
}
LEADERBOARD_START = "<!-- LEADERBOARD:START -->"
LEADERBOARD_END = "<!-- LEADERBOARD:END -->"


def _fmt(value: Any, digits: int = 2, percent: bool = False) -> str:
    if value is None or pd.isna(value):  # no interval, so no coverage or pinball loss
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


def ended_models(day: date) -> list[str]:
    """One sentence for every model whose last delivery day was before ``day``."""
    return [
        f"`{e.model_id}` has ended: {e.last_delivery_day} was its last delivery day, "
        "and its results stay on record."
        for e in registry.load_registry()
        if e.has_ended(day)
    ]


def leaderboard_markdown(summary: dict[str, Any]) -> str:
    """All-zone leaderboard since launch, sorted by MAE, with n next to every model."""
    if not summary.get("n_days"):
        return "No scored days yet."
    rows = [r for r in summary["since_launch"] if r["zone"] == "all"]
    rows.sort(key=lambda r: r["mae"])
    lines = [
        f"Averages over delivery days {summary['first_scored_day']} to {summary['last_scored_day']}, "
        "all four zones. Lower is better; rMAE < 1 beats `naive_d7`.",
        "",
        "| Model | MAE (EUR/MWh) | rMAE | 80% coverage | Cheapest-3h regret | n days |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['model_id']}` | {_fmt(r['mae'])} | {_fmt(r['rmae'])} | "
            f"{_fmt(r['coverage'], percent=True)} | {_fmt(r['cheapest_window_regret'])} | {r['n']} |"
        )
    for text in ended_models(date.fromisoformat(summary["last_scored_day"])):
        lines += ["", text]
    return "\n".join(lines)


def replace_section(path: Path, start: str, end: str, text: str) -> bool:
    """Replace the text between two marker lines; False if the markers are absent."""
    content = path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(start) + ".*?" + re.escape(end), re.S)
    if not pattern.search(content):
        return False
    path.write_text(pattern.sub(lambda _: f"{start}\n{text}\n{end}", content), encoding="utf-8")
    return True


def status_markdown(summary: dict[str, Any]) -> str:
    """The README's status line: day number, phase and how to read the results."""
    if not summary.get("n_days"):
        return "**Status:** no scored days yet."
    return f"**Status:** {summary['phase_note']} Last scored delivery day: {summary['last_scored_day']}."


def update_readme(readme: Path, summary: dict[str, Any]) -> bool:
    """Replace the status line and the leaderboard between their markers; False if any is absent."""
    sections = (
        (STATUS_START, STATUS_END, status_markdown(summary)),
        (LEADERBOARD_START, LEADERBOARD_END, leaderboard_markdown(summary)),
    )
    return all([replace_section(readme, *section) for section in sections])


def delivery_days(month: str, launch: date | None) -> list[date]:
    """The official delivery days of a month (``YYYY-MM``), from launch on."""
    first = date.fromisoformat(f"{month}-01")
    days = [first + timedelta(days=i) for i in range(31)]
    return [d for d in days if d.month == first.month and launch is not None and d >= launch]


def exclusions(month: str, scores_dir: Path, forecasts_dir: Path) -> list[str]:
    """Every model-day of the month that does not count, with the reason."""
    entries = [e for e in registry.load_registry() if e.status != "disabled"]
    days = delivery_days(month, phase.launch_day())
    out = []
    for day in days:
        path = scores_dir / "daily" / f"{day}.json"
        if not path.exists():
            has_forecasts = any((forecasts_dir / str(day)).glob("*.json"))
            reason = "never scored" if has_forecasts else "no forecasts were made"
            out.append(f"- {day}, every model: {reason}")
            continue
        models = json.loads(path.read_text(encoding="utf-8"))["models"]
        for entry in entries:
            if entry.model_id not in models:
                if entry.is_live(day):
                    out.append(f"- {day} `{entry.model_id}`: no forecast file")
            elif not models[entry.model_id]["scored"]:
                out.append(f"- {day} `{entry.model_id}`: {models[entry.model_id]['reason']}")
    return out + [f"- {text}" for text in ended_models(days[-1])] if days else out


def weaker_inputs(month: str, forecasts_dir: Path) -> list[str]:
    """Counted forecasts whose weather was not the planned 00 UTC run of the day before."""
    needs_weather = {e.model_id for e in registry.load_registry() if uses_weather(e)}
    out = []
    for day in delivery_days(month, phase.launch_day()):
        planned = f"{day - timedelta(days=1)}T00:00Z"
        used: dict[str, list[str]] = {}
        for path in sorted((forecasts_dir / str(day)).glob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            run = document["inputs"].get("weather_run_init_utc")
            if document["model_id"] not in needs_weather or document["status"] != "ok":
                continue
            if run != planned:
                text = WEATHER_TEXT[document["inputs"]["weather_source"]]
                text += f", run of {run}" if run else ""
                used.setdefault(text, []).append(f"`{document['model_id']}`")
        out += [f"- {day}, {', '.join(models)}: {text}" for text, models in used.items()]
    return out


def monthly_report(month: str, scores_dir: Path, forecasts_dir: Path) -> str:
    """Metrics per model and zone for one month, plus every exclusion (SPEC.md 13)."""
    rows = official_rows(scores_dir)
    rows = rows[rows["target_day"].map(lambda d: f"{d:%Y-%m}" == month)]
    summary = metrics.summarize(rows)
    days = delivery_days(month, phase.launch_day())
    lines = [
        f"# Monthly report {month}",
        "",
        f"Live forecasts issued before gate closure, averaged over the scored delivery days of the month "
        f"({rows['target_day'].nunique()} of {len(days)}). Prices in EUR/MWh. n is the number of scored days. "
        "Descriptive only: no tests and no conclusions. The analysis plan is in "
        "[PREREGISTRATION.md](../../PREREGISTRATION.md).",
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
    lines += exclusions(month, scores_dir, forecasts_dir) or [
        "None: every model has a scored forecast for every delivery day."
    ]
    lines += ["", "## Forecasts made with weaker inputs", ""]
    weaker = weaker_inputs(month, forecasts_dir)
    lines += (
        [
            "These forecasts count like any other, but their weather was not the planned one "
            "(the 00 UTC run of the day before delivery). See the incidents in "
            "[METHODOLOGY.md](../../METHODOLOGY.md#11-incidents).",
            "",
            *weaker,
        ]
        if weaker
        else ["None."]
    )
    return "\n".join(lines) + "\n"
