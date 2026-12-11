"""Pipeline health (SPEC.md 7.5): problems open or update a GitHub issue; health closes it.

Checks, for tomorrow's delivery day T (D is today in Stockholm):

- after the last forecast attempts (08:48 and 08:50 UTC on D, checked from 09:15 UTC):
  every live model has a forecast file, and at least one is on time;
- at the last scoring run (21:14 UTC on D): T's prices have been published.

The deadlines are points in time on D, not clock times: a delayed run after midnight in
Stockholm but before midnight UTC already looks at the next T, whose deadlines lie ahead.

GitHub e-mails the watchers of the repository when the issue opens.
"""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from time import sleep

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data.store import raw_path
from spf.models import registry
from spf.sources import elpris

LABEL = "pipeline-health"
TITLE = "Pipeline health: action needed"
FORECAST_DEADLINE_UTC = time(9, 15)
TRUTH_DEADLINE_UTC = time(21, 13)
GH_ATTEMPTS = 3

log = logging.getLogger(__name__)


def check(now: datetime, root: Path = REPO_ROOT) -> list[str]:
    """Problems with tomorrow's forecasts or truth; empty when healthy or not launched."""
    today = timeutil.local_date(now)
    target = today + timedelta(days=1)
    live = [e for e in registry.load_registry() if e.is_live(target)]
    if not live:
        return []
    problems = []
    if now >= datetime.combine(today, FORECAST_DEADLINE_UTC, UTC):
        folder = root / settings()["paths"]["forecasts"] / target.isoformat()
        missing = [e.model_id for e in live if not (folder / f"{e.model_id}.json").exists()]
        if missing:
            problems.append(f"no forecast file for {target} from: {', '.join(missing)}")
        on_time = [
            path
            for path in folder.glob("*.json")
            if json.loads(path.read_text(encoding="utf-8")).get("on_time")
        ]
        if not on_time:
            problems.append(f"no on-time forecast for {target} after the last forecast attempt")
    if now >= datetime.combine(today, TRUTH_DEADLINE_UTC, UTC):
        for zone in zones():
            if not raw_path(elpris.SOURCE, elpris.raw_key(target, zone), root).exists():
                problems.append(f"prices for {target} {zone} still missing at {now:%H:%M} UTC")
    return problems


Runner = Callable[[list[str]], str]


def _gh(args: list[str], pause_seconds: float = 10) -> str:
    """Run ``gh``, retrying: a GitHub API blip must not fail the score job.

    Raises with gh's own error message if every attempt fails.
    """
    for attempt in range(1, GH_ATTEMPTS + 1):
        result = subprocess.run(["gh", *args], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip()
        error = f"gh {' '.join(args[:2])} failed: {result.stderr.strip()}"
        log.warning("%s (attempt %s of %s)", error, attempt, GH_ATTEMPTS)
        if attempt < GH_ATTEMPTS:
            sleep(pause_seconds * attempt)
    raise RuntimeError(error)


def sync_issue(problems: list[str], now: datetime, gh: Runner = _gh) -> str:
    """Open, update or close the health issue; returns what was done."""
    found = gh(
        [
            "issue",
            "list",
            "--label",
            LABEL,
            "--state",
            "open",
            "--json",
            "number",
            "--jq",
            ".[0].number",
        ]
    )
    body = "\n".join(f"- {p}" for p in problems) + f"\n\nChecked at {now:%Y-%m-%d %H:%M} UTC."
    if problems and not found:
        gh(["label", "create", LABEL, "--color", "B60205", "--force"])
        gh(["issue", "create", "--title", TITLE, "--label", LABEL, "--body", body])
        return "opened"
    if problems:
        gh(["issue", "comment", found, "--body", body])
        return "updated"
    if found:
        gh(["issue", "close", found, "--comment", f"Healthy again at {now:%Y-%m-%d %H:%M} UTC."])
        return "closed"
    return "healthy"
