"""Would GitHub's own schedule have made the morning forecast without the Cloudflare Worker?

The Worker (ops/dispatch-worker/) starts the forecasts. GitHub's hourly schedule of
forecast.yml is the backup, and it starts runs hours late. It helps on a morning only if
one of its runs starts between ``schedule.earliest_issue_utc`` (06:30 UTC) and gate
closure. This counts those mornings from GitHub's own list of runs. A run that found every
forecast already made counts too: it shows that the backup was there.

A backup that misses mornings is no error in the record, so it never fails the audit, but
it opens an issue of its own.
"""

from __future__ import annotations

import subprocess
from datetime import date, timedelta

from spf import timeutil
from spf.audit.checks import Check
from spf.pipeline.forecast import earliest_issue_utc
from spf.sources import github_actions

NAME = "Backup for the morning forecast"
ISSUE_TITLE = "Backup: GitHub's schedule misses the morning forecast"
FIRST_MORNING = date(2026, 12, 27)  # the first whole day with the hourly schedule
MORNINGS = 31  # the audit is monthly
MOST_MISSED = 0.2  # one late morning is no alarm, a week without a run is
GUIDE = (
    "https://github.com/EmilDavidzzon/sweden-power-forecast/blob/main/"
    "ops/dispatch-worker/README.md#if-githubs-schedule-misses-mornings"
)


def check(day: date, runner: github_actions.Runner = github_actions.gh) -> Check:
    """The last ``MORNINGS`` mornings before ``day``; not ok if too many had no run in time."""
    first = max(FIRST_MORNING, day - timedelta(days=MORNINGS))
    mornings = [first + timedelta(days=i) for i in range((day - first).days)]
    if not mornings:
        return Check("operations", NAME, True, f"counted from {FIRST_MORNING}", integrity=False)
    try:
        starts = github_actions.scheduled_starts("forecast.yml", first, mornings[-1], runner)
    except (subprocess.CalledProcessError, OSError) as exc:
        problem = f"GitHub could not be asked when its runs started ({type(exc).__name__})"
        return Check("operations", NAME, False, problem, integrity=False)

    def in_time(morning: date) -> bool:
        target = morning + timedelta(days=1)
        closure = timeutil.gate_closure_utc(target)
        return any(earliest_issue_utc(target) <= start < closure for start in starts)

    missed = [morning for morning in mornings if not in_time(morning)]
    detail = (
        f"GitHub's schedule started a run between 06:30 UTC and gate closure on "
        f"{len(mornings) - len(missed)} of {len(mornings)} mornings, {first} to {mornings[-1]}"
    )
    if missed:
        detail += f"; not on {', '.join(map(str, missed))}"
    ok = len(missed) <= MOST_MISSED * len(mornings)
    return Check("operations", NAME, ok, detail, integrity=False)


def problems(checks: list[Check]) -> list[str]:
    """The text of the backup's own issue; empty if the backup works."""
    return [
        f"{c.detail}. No forecast is lost while the Cloudflare Worker runs. What to do: {GUIDE}"
        for c in checks
        if c.name == NAME and not c.ok
    ]
