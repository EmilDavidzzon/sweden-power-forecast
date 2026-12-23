"""Backfill raw history into ``data/raw/``.

- Prices: elprisetjustnu.se, one request per zone and day. ENTSO-E's day-ahead
  prices are not on its list of data open for re-use, so they are never
  backfilled into the committed raw store (see DATA_SOURCES.md).
- Weather: the ECMWF 00 UTC run of every day from Open-Meteo's Single Runs API.
  Days whose run is missing are filled from the Previous Runs API where it has
  ``ecmwf_ifs`` data.

Every request whose raw file already exists is skipped, so a backfill can be
stopped and started again at any time.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from spf.config import REPO_ROOT, locations, settings, zones
from spf.data.store import load_raw, raw_path, save_raw
from spf.sources import elpris, openmeteo
from spf.sources.http import HttpGetter

log = logging.getLogger(__name__)

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)


@dataclass
class Summary:
    """What a backfill did, for the run log."""

    fetched: int = 0
    skipped: int = 0  # raw file already present
    missing: list[str] = field(default_factory=list)  # source had no data
    failed: list[str] = field(default_factory=list)  # request or parse error
    stopped_early: bool = False

    def __str__(self) -> str:
        return (
            f"fetched {self.fetched}, already present {self.skipped}, "
            f"missing {len(self.missing)}, failed {len(self.failed)}"
            + (", stopped early" if self.stopped_early else "")
        )


BUDGET_STATE = REPO_ROOT / ".state" / "openmeteo_calls.json"  # local runtime state, gitignored
OPENMETEO_SOURCES = (
    openmeteo.SOURCE_SINGLE_RUNS,
    openmeteo.SOURCE_PREVIOUS_RUNS,
    openmeteo.SOURCE_FORECAST_API,
)


MAX_NAP_SECONDS = 600


@dataclass
class CallBudget:
    """Keeps Open-Meteo usage under the free-tier limits, across restarts.

    Each location in a request counts as one call. When the next request would
    exceed the minute or hourly (rolling) or daily (UTC) budget, ``acquire`` waits for the
    budget to free up, or returns ``False`` if ``wait`` is off. With a
    ``state_path`` every reservation is saved to disk at once, so a stopped and
    restarted backfill (shutdown, closed session) never forgets today's usage.
    """

    per_minute: int = 500  # Open-Meteo's free tier: 600 per minute
    per_hour: int = 4000
    per_day: int = 9000
    wait: bool = True
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    sleep: Callable[[float], None] = time.sleep
    state_path: Path | None = None
    _spent: list[tuple[datetime, int]] = field(default_factory=list)
    _waiting_until: datetime | None = None

    def __post_init__(self) -> None:
        if self.state_path is not None and self.state_path.exists():
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            self._spent = [(datetime.fromisoformat(t), int(c)) for t, c in saved["calls"]]

    def _save(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(self.state_path.name + ".tmp")
        data = {"calls": [[t.isoformat(), c] for t, c in self._spent]}
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.state_path)

    def used_today(self) -> int:
        today = self.clock().date()
        return sum(c for t, c in self._spent if t.date() == today)

    def acquire(self, calls: int) -> bool:
        """Reserve ``calls`` calls; may block. ``False`` means stop for today."""
        while True:
            now = self.clock()
            self._spent = [(t, c) for t, c in self._spent if now - t < timedelta(days=1)]
            last_hour = [(t, c) for t, c in self._spent if now - t < HOUR]
            last_minute = [(t, c) for t, c in last_hour if now - t < MINUTE]
            today = sum(c for t, c in self._spent if t.date() == now.date())
            if today + calls > self.per_day:
                if not self.wait:
                    return False
                resume = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), UTC)
                resume += timedelta(minutes=5)
            elif sum(c for _, c in last_hour) + calls > self.per_hour:
                resume = min(t for t, _ in last_hour) + HOUR + timedelta(seconds=5)
            elif sum(c for _, c in last_minute) + calls > self.per_minute:
                resume = min(t for t, _ in last_minute) + MINUTE + timedelta(seconds=1)
            else:
                self._spent.append((now, calls))
                self._save()
                return True
            if resume != self._waiting_until:
                log.info(
                    "Open-Meteo budget reached; waiting until %s", f"{resume:%Y-%m-%d %H:%M} UTC"
                )
                self._waiting_until = resume
            # Short naps, re-reading the clock: a sleeping laptop pauses the timer,
            # so one long sleep would wake hours after the budget reset.
            self.sleep(min(max((resume - now).total_seconds(), 1.0), MAX_NAP_SECONDS))


def usage_from_raw(root: Path, now: datetime) -> list[tuple[datetime, int]]:
    """Open-Meteo calls of the last 24 hours, reconstructed from stored raw responses.

    Used when the budget state file is missing, so a lost file never resets the
    count to zero. (Requests that returned no data left no file and are missed;
    the daily budget keeps a margin below the free-tier limit for that.)
    """
    spent = []
    cutoff = now - timedelta(days=1)
    for source in OPENMETEO_SOURCES:
        folder = root / settings()["paths"]["raw"] / source
        for path in folder.rglob("*.json.gz") if folder.exists() else []:
            if datetime.fromtimestamp(path.stat().st_mtime, UTC) < cutoff - HOUR:
                continue
            raw = load_raw(path)
            if raw.fetched_at_utc >= cutoff:
                latitudes = parse_qs(urlsplit(raw.url).query).get("latitude", [""])[0]
                spent.append((raw.fetched_at_utc, len(latitudes.split(","))))
    return sorted(spent)


def persistent_budget(root: Path = REPO_ROOT, state_path: Path = BUDGET_STATE) -> CallBudget:
    """The budget the CLI uses: saved state if present, otherwise rebuilt from raw files."""
    budget = CallBudget(state_path=state_path)
    if not state_path.exists():
        budget._spent = usage_from_raw(root, datetime.now(UTC))
        budget._save()
    return budget


def days_between(start: date, end: date) -> Iterator[date]:
    """Every date from ``start`` to ``end``, both included."""
    for ordinal in range(start.toordinal(), end.toordinal() + 1):
        yield date.fromordinal(ordinal)


# --- Prices -----------------------------------------------------------------


def backfill_prices_elpris(
    client: HttpGetter, start: date, end: date, root: Path = REPO_ROOT
) -> Summary:
    """elprisetjustnu.se day files, one request per zone and day."""
    summary = Summary()
    for day in days_between(max(start, elpris.FIRST_DAY), end):
        for zone in zones():
            path = raw_path(elpris.SOURCE, elpris.raw_key(day, zone), root)
            if path.exists():
                summary.skipped += 1
                continue
            raw = elpris.fetch_day(client, day, zone)
            if raw is None:
                summary.missing.append(f"{day}_{zone}")
                continue
            save_raw(path, raw)
            summary.fetched += 1
    return summary


# --- Weather ----------------------------------------------------------------


def backfill_weather(
    client: HttpGetter, start: date, end: date, budget: CallBudget, root: Path = REPO_ROOT
) -> Summary:
    """The 00 UTC Single Run of every day; Previous Runs where a run is missing.

    Runs that must stay missing are skipped, and nothing is fetched in their place.
    """
    locs = locations()
    summary = Summary()
    first_day = max(start, openmeteo.FIRST_SINGLE_RUN.date())
    try:
        for day in days_between(first_day, end):
            run = datetime.combine(day, datetime.min.time(), UTC)
            path = raw_path(openmeteo.SOURCE_SINGLE_RUNS, openmeteo.single_run_key(run), root)
            if path.exists() or run in openmeteo.never_fetched_runs():
                summary.skipped += 1
                continue
            if not budget.acquire(len(locs)):
                summary.stopped_early = True
                break
            raw = openmeteo.fetch_single_run(client, run, locs)
            if raw is None:
                summary.missing.append(day.isoformat())
                continue
            save_raw(path, raw)
            summary.fetched += 1
            if summary.fetched % 50 == 0:
                log.info("weather backfill: %s single runs fetched (at %s)", summary.fetched, day)
        _fill_missing_runs(client, summary, budget, root)
    except openmeteo.RateLimited as exc:
        log.warning("%s; stopping, run the backfill again later to resume", exc)
        summary.stopped_early = True
    return summary


def _fill_missing_runs(
    client: HttpGetter, summary: Summary, budget: CallBudget, root: Path
) -> None:
    """Fetch _previous_day2 values for the days after each missing run (target days)."""
    locs = locations()
    for missing in summary.missing:
        target = date.fromisoformat(missing) + timedelta(days=1)
        first, last = target - timedelta(days=1), target  # covers the target day in UTC
        if first < openmeteo.FIRST_PREVIOUS_RUNS_DAY:
            continue
        path = raw_path(openmeteo.SOURCE_PREVIOUS_RUNS, f"{first:%Y}/{first}_{last}", root)
        if path.exists() or not budget.acquire(len(locs)):
            continue
        raw = openmeteo.fetch_previous_runs(client, first, last, locs)
        if raw is not None:
            save_raw(path, raw)
