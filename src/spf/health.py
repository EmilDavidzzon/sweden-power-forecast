"""Pipeline health (SPEC.md 7.5): problems open or update a GitHub issue; health closes it.

Checks, for tomorrow's delivery day T:

- after the last forecast attempt (08:47 UTC, checked from 09:15 UTC): every
  live model has a forecast file, and at least one is on time;
- at the last scoring run (21:13 UTC): T's prices have been published.

GitHub e-mails the watchers of the repository when the issue opens.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data.store import raw_path
from spf.models import registry
from spf.sources import elpris, entsoe

LABEL = "pipeline-health"
TITLE = "Pipeline health: action needed"
FORECAST_DEADLINE_UTC = time(9, 15)
TRUTH_DEADLINE_UTC = time(21, 13)


def check(now: datetime, root: Path = REPO_ROOT) -> list[str]:
    """Problems with tomorrow's forecasts or truth; empty when healthy or not launched."""
    target = timeutil.local_date(now) + timedelta(days=1)
    live = [e for e in registry.load_registry() if e.is_live(target)]
    if not live:
        return []
    problems = []
    clock = now.astimezone(UTC).time()
    if clock >= FORECAST_DEADLINE_UTC:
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
    if clock >= TRUTH_DEADLINE_UTC:
        for zone in zones():
            sources = [
                raw_path(elpris.SOURCE, elpris.raw_key(target, zone), root),
                raw_path(entsoe.SOURCE, f"{target:%Y}/{target.isoformat()}_{zone}", root),
            ]
            if not any(path.exists() for path in sources):
                problems.append(f"prices for {target} {zone} still missing at {clock:%H:%M} UTC")
    return problems


Runner = Callable[[list[str]], str]


def _gh(args: list[str]) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout.strip()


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
