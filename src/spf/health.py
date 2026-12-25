"""Pipeline health (SPEC.md 7.5): problems open or update a GitHub issue; health closes it.

Checks, for tomorrow's delivery day T (D is today in Stockholm):

- after the last forecast attempts (08:48 and 08:50 UTC on D, checked from 09:15 UTC):
  every live model has a forecast with status ``ok`` that was issued on time. The last
  attempt also writes a file for a model that failed, so a file alone proves nothing;
- at the last scoring run (21:14 UTC on D): T's prices have been published.

Before 09:15 UTC the day before is still the newest one that can be judged. GitHub often
starts the evening's scoring run after midnight, and it must not close the issue about a
morning that failed.

Reminders with a date (``reminders`` in settings.yaml) get an issue of their own.

GitHub e-mails the watchers of the repository when an issue opens and for every comment, so
an open issue gets a comment only when its problems have changed.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from time import sleep
from typing import Any

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data.store import raw_path
from spf.models import registry
from spf.sources import elpris

LABEL = "pipeline-health"
TITLE = "Pipeline health: action needed"
REMINDER_LABEL = "reminder"
FORECAST_DEADLINE_UTC = time(9, 15)
TRUTH_DEADLINE_UTC = time(21, 13)
GH_ATTEMPTS = 3
MAX_ERROR_LENGTH = 200  # characters of a model's error text shown in the issue
CHECKED = "\n\nChecked at "  # follows the list of problems in everything posted here
RUN_LINK = re.compile(r"/actions/runs/\d+")

log = logging.getLogger(__name__)


def counts(document: dict[str, Any]) -> bool:
    """Whether a forecast file counts: status ``ok`` and issued before gate closure."""
    return document.get("status") == "ok" and document.get("on_time") is True


def check(now: datetime, root: Path = REPO_ROOT) -> list[str]:
    """Problems with tomorrow's forecasts or truth; empty when healthy or not launched."""
    today = timeutil.local_date(now)
    if now < datetime.combine(today, FORECAST_DEADLINE_UTC, UTC):
        today -= timedelta(days=1)
    target = today + timedelta(days=1)
    live = [e.model_id for e in registry.load_registry() if e.is_live(target)]
    if not live:
        return []
    problems = forecast_problems(target, live, root)
    folder = root / settings()["paths"]["forecasts"] / target.isoformat()
    # The scoring job fetches prices only for days with forecasts, so a missed day has none.
    if folder.is_dir() and now >= datetime.combine(today, TRUTH_DEADLINE_UTC, UTC):
        problems += [
            f"prices for {target} {zone} still missing after {TRUTH_DEADLINE_UTC:%H:%M} UTC"
            for zone in zones()
            if not raw_path(elpris.SOURCE, elpris.raw_key(target, zone), root).exists()
        ]
    return problems


def forecast_problems(target: date, live: list[str], root: Path) -> list[str]:
    """Every live model without a forecast that counts for ``target``, and why."""
    folder = root / settings()["paths"]["forecasts"] / target.isoformat()
    files = {m: _read_forecast(folder / f"{m}.json") for m in live}
    problems = []
    if not any(document and counts(document) for document in files.values()):
        problems.append(f"no on-time forecast for {target} from any model: a missed day")
    missing = [model_id for model_id, document in files.items() if document is None]
    if missing:
        problems.append(f"no forecast file for {target} from: {', '.join(missing)}")
    for model_id, document in files.items():
        if document is None or counts(document):
            continue
        if document.get("status") == "ok":
            problems.append(
                f"{model_id}: late forecast for {target}, issued after gate closure "
                f"({_quote(document.get('issued_at_utc'))}), so it is not scored"
            )
        else:
            problems.append(
                f"{model_id}: no forecast for {target}, status {_quote(document.get('status'))}, "
                f"error {_quote(document.get('error') or 'none given')}"
            )
    return problems


def _read_forecast(path: Path) -> dict[str, Any] | None:
    """A forecast file; None if there is none. A broken file is a problem, not a crash."""
    if not path.exists():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "unreadable file", "error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(document, dict):
        return {"status": "unreadable file", "error": "not a JSON object"}
    return document


def _quote(value: Any) -> str:
    """``value`` as short inline code on one line: error texts end up in a public issue."""
    text = "".join(c if c.isprintable() else " " for c in str(value)).replace("`", "'")
    text = " ".join(text.split())
    if len(text) > MAX_ERROR_LENGTH:
        text = text[: MAX_ERROR_LENGTH - 3] + "..."
    return f"`{text}`"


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


def sync_issue(problems: list[str], now: datetime, gh: Runner = _gh, title: str = TITLE) -> str:
    """Open, update or close the issue called ``title``; returns what was done.

    Issues are told apart by title: a healthy pipeline must not close an issue
    that the audit or a failed report build opened under the same label.

    If GitHub cannot be reached, a healthy check ends as "unknown" and the next run tries
    again. With problems it raises: a failed job is then the only alarm left.
    """
    try:
        return _sync_issue(problems, now, gh, title)
    except RuntimeError as exc:
        if problems:
            raise
        log.warning("the issue %r could not be checked: %s", title, exc)
        return "unknown"


def _sync_issue(problems: list[str], now: datetime, gh: Runner, title: str) -> str:
    listed = gh(["issue", "list", "--label", LABEL, "--state", "open", "--json", "number,title"])
    found = next(
        (str(i["number"]) for i in json.loads(listed or "[]") if i["title"] == title), None
    )
    if not problems:
        if not found:
            return "healthy"
        gh(["issue", "close", found, "--comment", f"Healthy again at {now:%Y-%m-%d %H:%M} UTC."])
        return "closed"
    listing = "\n".join(f"- {p}" for p in problems)
    body = (
        f"{listing}{CHECKED}{now:%Y-%m-%d %H:%M} UTC. "
        "Leave this issue open: it closes itself when the check passes."
    )
    if not found:
        gh(["label", "create", LABEL, "--color", "B60205", "--force"])
        gh(["issue", "create", "--title", title, "--label", LABEL, "--body", body])
        return "opened"
    if _last_posted(found, gh) == _comparable(listing):
        return "unchanged"
    gh(["issue", "comment", found, "--body", body])
    return "updated"


def _last_posted(number: str, gh: Runner) -> str | None:
    """The problems last posted on an issue; None if unknown, which leads to a new comment."""
    try:
        issue = json.loads(gh(["issue", "view", number, "--json", "body,comments"]) or "{}")
    except (RuntimeError, ValueError) as exc:
        log.warning("issue %s could not be read: %s", number, exc)
        return None
    texts = [issue.get("body", ""), *(c["body"] for c in issue.get("comments", []))]
    ours = [text for text in texts if CHECKED in text]
    return _comparable(ours[-1].split(CHECKED)[0]) if ours else None


def _comparable(listing: str) -> str:
    """A list of problems without links to runs, which differ for one and the same failure."""
    return RUN_LINK.sub("", listing).strip()


def sync_reminders(now: datetime, gh: Runner = _gh) -> list[str]:
    """Open an issue for every reminder in settings.yaml whose date has come; returns new titles.

    Each reminder opens once: closing its issue means it has been dealt with. If GitHub does
    not say which ones exist, nothing is opened and the next run tries again.
    """
    due = [r for r in settings()["reminders"] if r["from"] <= timeutil.local_date(now)]
    if not due:
        return []
    try:
        listed = gh(
            ["issue", "list", "--label", REMINDER_LABEL, "--state", "all", "--json", "title"]
        )
    except RuntimeError as exc:
        log.warning("the reminders could not be checked: %s", exc)
        return []
    known = {issue["title"] for issue in json.loads(listed or "[]")}
    new = [r for r in due if r["title"] not in known]
    if new:
        gh(["label", "create", REMINDER_LABEL, "--color", "FBCA04", "--force"])
    for r in new:
        gh(
            [
                "issue",
                "create",
                "--title",
                r["title"],
                "--label",
                REMINDER_LABEL,
                "--body",
                r["body"],
            ]
        )
    return [r["title"] for r in new]
