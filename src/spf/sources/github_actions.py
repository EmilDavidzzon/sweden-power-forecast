"""Job and run times from the GitHub Actions API: the server-side on-time check.

Every forecast file links the Actions run attempt that wrote it
(``.../actions/runs/{run_id}/attempts/{n}``). The score job asks GitHub when
that attempt's ``forecast`` job completed; the forecast counts as on time only
if GitHub's own timestamp is before gate closure. ``completed_at`` comes after
the push, so the check is conservative.

Checked live on 2026-12-03 (``GET /repos/{repo}/actions/runs/{run_id}/attempts/1/jobs``,
saved in ``tests/fixtures/github/``): ``{"total_count": n, "jobs": [...]}``,
each job with ``name``, ``status``, ``conclusion``, ``started_at`` and
``completed_at`` (ISO 8601 in UTC, ``Z``). A forecast run has the jobs
``forecast`` and ``site``.

The audit also asks when GitHub's own schedule started runs (``scheduled_starts``).
Checked live on 2026-12-25 (``GET /repos/{repo}/actions/workflows/{file}/runs``):
``{"total_count": n, "workflow_runs": [...]}``, each run with ``event`` and
``created_at``, the time GitHub started it. A search returns at most 1,000 runs.

Calls go through the ``gh`` command line tool, which authenticates with
``GH_TOKEN`` (the workflow's token with ``actions: read``) and never prints it.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import date, datetime

Runner = Callable[[list[str]], str]

FORECAST_JOB = "forecast"
RUN_URL = re.compile(
    r"^https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/actions/runs/(?P<run_id>\d+)"
    r"(?:/attempts/(?P<attempt>\d+))?$"
)


def gh(args: list[str]) -> str:
    """Run ``gh`` and return its output."""
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def jobs_endpoint(run_url: str) -> str:
    """The API path listing the jobs of the run attempt a forecast file links.

    A URL without an attempt lists every attempt's jobs (``filter=all``), and
    the latest completion among them is used: conservative.
    """
    match = RUN_URL.match(run_url)
    if match is None:
        raise ValueError(f"not a GitHub Actions run URL: {run_url}")
    base = f"repos/{match['repo']}/actions/runs/{match['run_id']}"
    if match["attempt"]:
        return f"{base}/attempts/{match['attempt']}/jobs"
    return f"{base}/jobs?filter=all"


def job_completed_at(body: dict, job_name: str = FORECAST_JOB) -> datetime | None:
    """When the named job completed (the latest, if it ran more than once); None if not yet."""
    jobs = [job for job in body["jobs"] if job["name"] == job_name]
    if not jobs:
        raise ValueError(f"no job named {job_name!r} in the run")
    if any(job["completed_at"] is None for job in jobs):
        return None
    return max(datetime.fromisoformat(job["completed_at"]) for job in jobs)


def forecast_job_completed_at(run_url: str, runner: Runner = gh) -> datetime | None:
    """GitHub's completion time of the forecast job that a forecast file links."""
    return job_completed_at(json.loads(runner(["api", jobs_endpoint(run_url)])))


def scheduled_starts(workflow: str, first: date, last: date, runner: Runner = gh) -> list[datetime]:
    """When GitHub's schedule started ``workflow``, from ``first`` through ``last`` (UTC days).

    ``gh`` fills in the repository. A run started again by hand keeps its first time.
    """
    query = f"event=schedule&created={first}..{last}&per_page=100"
    endpoint = f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs?{query}"
    listed = runner(["api", "--paginate", endpoint, "--jq", ".workflow_runs[].created_at"])
    return [datetime.fromisoformat(line) for line in listed.split()]
