"""The STOP 2 report: ``spf stop2`` (SPEC.md Section 16, after build step 3).

Assembles everything STOP 2 asks for, so the report is ready once the data is:

1. coverage of prices and weather with every gap (``spf.data.coverage``), and
   whether ``data/raw/`` is committed;
2. the probe timings from the temporary ``probe.yml`` runs on GitHub: when the
   ECMWF 00 UTC run was first complete on Open-Meteo's Single Runs API, and
   when the next day's prices first appeared on elprisetjustnu.se. The probe
   runs every 10 minutes, so each time is the first observation, at most about
   10 minutes after the event (later if GitHub delays the run);
3. the latest manual ``forecast.yml`` run on GitHub: dry run or not, its
   commit, whether that commit contained ``data/raw/``, and every model's status.

GitHub is read with the ``gh`` CLI; tests pass a fake runner.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT
from spf.data import coverage, processed
from spf.data.coverage import markdown_table

Runner = Callable[[list[str]], str]

FREE_MODELS = ("naive_d7", "naive_sd", "lear_v1", "gbm_v1", "gbm_adaptive_v1", "ensemble_v1")
FIRST_FORECAST_ATTEMPT_UTC = time(6, 41)
PROBE_LINE = re.compile(
    r"PROBE now=(?P<at>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) ecmwf_00z_run=(?P<run>\d{4}-\d\d-\d\d) "
    r"hours=(?P<hours>\d+)/(?P<needed>\d+) elpris_next_day=(?P<day>\d{4}/\d\d-\d\d) "
    r"http=(?P<http>\d{3})"
)
FORECAST_LINE = re.compile(
    r"spf: forecast (?P<target>\d{4}-\d\d-\d\d): (?P<ok>\d+)/(?P<total>\d+) models ok, "
    r"on_time=(?P<on_time>True|False), (?P<statuses>\{.*\})"
)
ENV_LINE = re.compile(r"^\S+\t[^\t]+\t\S+\s+(?P<name>DRY_RUN|MODELS|TARGET_DATE): ?(?P<value>.*)$")


def _gh(args: list[str]) -> str:
    return subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=True, cwd=REPO_ROOT
    ).stdout


def _git(args: list[str], root: Path) -> str | None:
    result = subprocess.run(["git", *args], capture_output=True, text=True, cwd=root)
    return result.stdout if result.returncode == 0 else None


# --- Probe ----------------------------------------------------------------------


@dataclass(frozen=True)
class ProbeObservation:
    """One PROBE line of one probe.yml run."""

    at: datetime
    event: str  # schedule or workflow_dispatch
    run_day: date  # the ECMWF 00 UTC run that was asked for
    complete: bool  # all forecast hours present
    price_day: date  # the delivery day whose prices were asked for
    published: bool  # HTTP 200


def parse_probe_log(log: str, event: str) -> list[ProbeObservation]:
    out = []
    for match in PROBE_LINE.finditer(log):
        out.append(
            ProbeObservation(
                at=datetime.strptime(match["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC),
                event=event,
                run_day=date.fromisoformat(match["run"]),
                complete=match["hours"] == match["needed"],
                price_day=datetime.strptime(match["day"], "%Y/%m-%d").date(),
                published=match["http"] == "200",
            )
        )
    return out


def probe_observations(gh: Runner = _gh, limit: int = 500) -> list[ProbeObservation]:
    """Every PROBE line of every probe.yml run still on GitHub, oldest first."""
    runs = json.loads(
        gh(
            [
                "run",
                "list",
                "--workflow",
                "probe.yml",
                "--limit",
                str(limit),
                "--json",
                "databaseId,event,status",
            ]
        )
    )
    observations = []
    for run in runs:
        if run.get("status") != "completed":
            continue
        log = gh(["run", "view", str(run["databaseId"]), "--log"])
        observations += parse_probe_log(log, run["event"])
    return sorted(observations, key=lambda o: o.at)


def _hhmm(moment: datetime | None) -> str:
    return f"{moment:%H:%M}" if moment else "-"


def _first_and_last_before(rows: list[ProbeObservation], hit: Callable[[ProbeObservation], bool]):
    first = next((o.at for o in rows if hit(o)), None)
    before = [o.at for o in rows if not hit(o) and (first is None or o.at < first)]
    return first, (max(before) if before else None)


def _in_time(first: datetime | None, last_missing: datetime | None, deadline: datetime) -> str:
    """Was it there by the deadline? Unknown when no probe ran between the deadline and ``first``."""
    if first is None:
        return "-"
    if first <= deadline:
        return "yes"
    return "no" if last_missing is not None and last_missing >= deadline else "unknown"


def weather_timings(observations: list[ProbeObservation]) -> pd.DataFrame:
    """Per 00 UTC run: probes that day, last seen incomplete, first seen complete (UTC)."""
    rows = []
    for run_day in sorted({o.run_day for o in observations}):
        same = [o for o in observations if o.run_day == run_day]
        first, last_missing = _first_and_last_before(same, lambda o: o.complete)
        rows.append(
            {
                "00 UTC run of": run_day.isoformat(),
                "Probes (scheduled)": f"{len(same)} ({sum(o.event == 'schedule' for o in same)})",
                "Last seen incomplete": _hhmm(last_missing),
                "First seen complete": _hhmm(first),
                "Before the 06:41 attempt": _in_time(
                    first,
                    last_missing,
                    datetime.combine(run_day, FIRST_FORECAST_ATTEMPT_UTC, UTC),
                ),
            }
        )
    return pd.DataFrame(rows)


def price_timings(observations: list[ProbeObservation]) -> pd.DataFrame:
    """Per delivery day: last 404 and first 200 (UTC), against the 14:00 Stockholm rule."""
    rows = []
    for day in sorted({o.price_day for o in observations}):
        same = [o for o in observations if o.price_day == day]
        first, last_missing = _first_and_last_before(same, lambda o: o.published)
        rule = timeutil.results_available_utc(day)
        rows.append(
            {
                "Delivery day": day.isoformat(),
                "Probes (scheduled)": f"{len(same)} ({sum(o.event == 'schedule' for o in same)})",
                "Last 404": _hhmm(last_missing),
                "First 200": _hhmm(first),
                "Counted as public from": f"{rule:%H:%M}",
                "Out by then": _in_time(first, last_missing, rule),
            }
        )
    return pd.DataFrame(rows)


# --- GitHub dry run -----------------------------------------------------------------


def parse_forecast_log(log: str) -> dict[str, Any]:
    """The inputs and the per-model statuses a forecast.yml run logged."""
    env = {}
    for line in log.splitlines():
        match = ENV_LINE.match(line)
        if match and match["name"] not in env:
            env[match["name"]] = match["value"].strip()
    result: dict[str, Any] = {
        "dry_run": env.get("DRY_RUN") == "true",
        "models_requested": [m for m in env.get("MODELS", "").split(",") if m],
        "target_day": None,
        "on_time": None,
        "statuses": {},
    }
    match = FORECAST_LINE.search(log)
    if match:
        result |= {
            "target_day": match["target"],
            "on_time": match["on_time"] == "True",
            "statuses": ast.literal_eval(match["statuses"]),  # a dict of plain strings
        }
    return result


def latest_manual_forecast(gh: Runner = _gh, root: Path = REPO_ROOT) -> dict[str, Any] | None:
    """The newest workflow_dispatch run of forecast.yml, parsed."""
    runs = json.loads(
        gh(
            [
                "run",
                "list",
                "--workflow",
                "forecast.yml",
                "--event",
                "workflow_dispatch",
                "--limit",
                "1",
                "--json",
                "databaseId,createdAt,headSha,conclusion,url",
            ]
        )
    )
    if not runs:
        return None
    run = runs[0]
    parsed = parse_forecast_log(gh(["run", "view", str(run["databaseId"]), "--log"]))
    files = _git(["ls-tree", "-r", "--name-only", run["headSha"], "--", "data/raw"], root)
    return {
        **run,
        **parsed,
        "raw_files_at_commit": None if files is None else len(files.split()),
        "missing_free_models": [m for m in FREE_MODELS if m not in parsed["statuses"]],
    }


# --- Report -------------------------------------------------------------------------


def raw_status(root: Path = REPO_ROOT) -> dict[str, int | None]:
    """Raw files on disk and how many of them git tracks."""
    raw = root / "data" / "raw"
    on_disk = sum(1 for p in raw.rglob("*.json.gz")) if raw.exists() else 0
    tracked = _git(["ls-files", "--", "data/raw"], root)
    return {"on_disk": on_disk, "tracked": None if tracked is None else len(tracked.split())}


def report(
    start: date,
    end: date,
    root: Path = REPO_ROOT,
    gh: Runner = _gh,
    now: datetime | None = None,
) -> str:
    """The STOP 2 report as markdown. Rebuilds the processed tables first."""
    now = now or datetime.now(UTC)
    prices = processed.rebuild_prices(root)
    weather = processed.rebuild_weather(root)
    raw = raw_status(root)
    observations = probe_observations(gh)
    run = latest_manual_forecast(gh, root)

    lines = [
        "# STOP 2 report",
        "",
        f"Generated {now:%Y-%m-%d %H:%M} UTC by `uv run spf stop2`.",
        "",
        "## 1. Raw data",
        "",
        f"- `data/raw/`: {raw['on_disk']} files on disk, "
        f"{raw['tracked'] if raw['tracked'] is not None else 'unknown'} committed.",
        "",
        # the coverage report's headings, two levels down
        re.sub(
            r"^#", "###", coverage.coverage_report(prices.checks, weather, start, end), flags=re.M
        ),
        "",
        "## 2. Probe timings (probe.yml, every 10 minutes)",
        "",
    ]
    if not observations:
        lines += ["No probe runs found on GitHub.", ""]
    else:
        scheduled = sum(o.event == "schedule" for o in observations)
        lines += [
            f"{len(observations)} probe runs from {observations[0].at:%Y-%m-%d %H:%M} to "
            f"{observations[-1].at:%Y-%m-%d %H:%M} UTC; {scheduled} were scheduled runs, "
            "the rest started by hand. Times are UTC and are the first observation, so the "
            "event happened up to one probe interval earlier.",
            "",
        ]
        if scheduled == 0:
            lines += [
                "**Warning: none of the probe's scheduled runs has fired.** The forecast and "
                "score jobs depend on GitHub's scheduler in the same way.",
                "",
            ]
        lines += [
            "ECMWF IFS 00 UTC run on Open-Meteo's Single Runs API (all 72 hours present):",
            "",
            markdown_table(weather_timings(observations)),
            "",
            "Next-day prices on elprisetjustnu.se (SE3), against the availability rule "
            "(14:00 Stockholm on the day before delivery):",
            "",
            markdown_table(price_timings(observations)),
            "",
        ]
    lines += ["## 3. Forecast dry run on GitHub", ""]
    if run is None:
        lines += ["No manual forecast.yml run found.", ""]
    else:
        statuses = pd.DataFrame(
            [{"Model": f"`{m}`", "Status": s} for m, s in run["statuses"].items()]
        )
        raw_at_commit = run["raw_files_at_commit"]
        lines += [
            f"- Run: [{run['createdAt']}]({run['url']}), conclusion **{run['conclusion']}**, "
            f"{'dry run' if run['dry_run'] else 'NOT a dry run'}.",
            f"- Commit `{run['headSha'][:7]}`, which contains "
            f"{raw_at_commit if raw_at_commit is not None else 'an unknown number of (commit not fetched)'} "
            "raw data files.",
            f"- Target day {run['target_day']}, on time: {run['on_time']}.",
            f"- Models requested: {', '.join(run['models_requested']) or 'all active'}.",
        ]
        if run["missing_free_models"]:
            lines.append(
                f"- **Not in this run:** {', '.join(run['missing_free_models'])}. "
                "STOP 2 needs a run with all six free models."
            )
        lines += ["", markdown_table(statuses) if not statuses.empty else "No statuses logged.", ""]
    return "\n".join(lines) + "\n"
