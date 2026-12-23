"""Everything the report is made from, loaded once.

``ReportData`` keeps two roots apart. ``root`` holds the live record (scores,
forecasts, logs, ledger): the repository, or a directory with simulated data.
What never moves (the backtest, the configuration, the price history before
launch) always comes from the repository. Live and backtest numbers are kept
in separate attributes and never pooled (hard rule 6).
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from spf.audit import behaviour
from spf.config import REPO_ROOT, settings
from spf.data import processed
from spf.eval import hypotheses, phase, reports, supplements
from spf.eval.phase import Phase
from spf.pipeline.calibration import ConformalSettings
from spf.pipeline.score import LOOKBACK_DAYS, build_summary

REPORT_DIR = REPO_ROOT / "report"
SNAPSHOT_DIR = REPORT_DIR / "snapshots"
# Chapters 2 and 5 describe a fixed period, so that their sentences stay true.
DESCRIPTIVE_START, DESCRIPTIVE_END = date(2024, 1, 1), date(2026, 12, 4)


def report_settings() -> dict[str, Any]:
    """``report/settings.yaml``: title, author and the draft label."""
    return yaml.safe_load((REPORT_DIR / "settings.yaml").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class ReportData:
    """The live record in ``root``, and the fixed parts of the repository."""

    root: Path = REPO_ROOT
    simulated: bool = False

    def _path(self, name: str) -> Path:
        return self.root / settings()["paths"][name]

    # --- the live record ---------------------------------------------------

    @cached_property
    def rows(self) -> pd.DataFrame:
        """One row per officially scored model, zone and day."""
        return reports.official_rows(self._path("scores"))

    @cached_property
    def hours(self) -> pd.DataFrame:
        """One row per officially scored model, zone and hour."""
        return behaviour.live_hours(self.root)

    @cached_property
    def summary(self) -> dict[str, Any]:
        """The averages and, from day 90, the tests, built by the scoring job's own function."""
        today = self.last_day - timedelta(days=1) if len(self.rows) else self.launch
        return build_summary(self._path("scores"), self._path("forecasts"), today)

    @property
    def first_open_day(self) -> date:
        """The first delivery day that the scoring job may still score late."""
        return self.last_day - timedelta(days=1 + LOOKBACK_DAYS)

    @cached_property
    def waiting_days(self) -> list[date]:
        """The days a checkpoint waits for, because they may still be scored."""
        days = {d for t in self.summary.get("tests", []) for d in t.get("waiting_for", [])}
        return sorted(date.fromisoformat(d) for d in days)

    @cached_property
    def primary_day(self) -> date:
        """The earliest last day of the primary analysis: each day lost for good moves it by one."""
        common = set(phase.common_days(self.rows, *phase.PRIMARY_ENDPOINT))
        settled = (self.first_open_day - self.launch).days
        days = (self.launch + timedelta(days=i) for i in range(settled))
        lost = sum(d not in common for d in days)
        return self.launch + timedelta(days=phase.PRIMARY_COMMON_DAYS - 1 + lost)

    @property
    def launch(self) -> date:
        launch = phase.launch_day()
        if launch is None:
            raise ValueError("the experiment has not been launched")
        return launch

    @property
    def last_day(self) -> date:
        return self.rows["target_day"].max()

    @property
    def day(self) -> int:
        """The delivery-day number of the last scored day."""
        return phase.day_number(self.last_day, self.launch)

    @property
    def phase(self) -> Phase:
        """The phase of the record; one step back while a checkpoint waits for a late score."""
        now = phase.current(self.rows, self.launch)[0]
        return list(Phase)[list(Phase).index(now) - 1] if self.waiting_days else now

    @property
    def n_days(self) -> int:
        return int(self.rows["target_day"].nunique())

    @cached_property
    def averages(self) -> pd.DataFrame:
        """Averages since launch per model and zone, with a row ``all`` per model."""
        return pd.DataFrame(self.summary["since_launch"]).set_index(["model_id", "zone"])

    @cached_property
    def tests(self) -> dict[str, dict[str, Any]]:
        """Test results per checkpoint. A committed snapshot wins over a new computation."""
        computed = {t["checkpoint"]: t for t in self.summary.get("tests", [])}
        out = {}
        for c in self.phase.checkpoints:
            frozen = None if self.simulated else frozen_tests(c)
            out[str(c)] = (
                frozen
                or computed.get(str(c))
                or hypotheses.evaluate(self.rows, self.launch, self.calibrated_days, c)
            )
        return out

    @cached_property
    def sensitivity(self) -> list[dict[str, Any]]:
        """Amendment 4, on the days of the interim or primary analysis; before day 90 on all days."""
        rows = self.rows
        if self.phase.checkpoints:
            last = hypotheses.cutoff(rows, self.launch, self.phase.checkpoints[0])
            rows = rows[rows["target_day"] <= last]
        return supplements.sensitivity(rows, hypotheses.COMPARISONS)

    @cached_property
    def calibrated_days(self) -> set[date]:
        return hypotheses.calibrated_days(self._path("forecasts"))

    @property
    def calibration_sample(self) -> tuple[bool, set[date]]:
        """The GBMs' days for the quantile calibration figure, and whether they are calibrated.

        Days before and after calibration are never blended: the warm-up is
        shown until there are as many calibrated days as calibration needs.
        """
        scored = set(self.rows["target_day"])
        calibrated = self.calibrated_days & scored
        if len(calibrated) >= self.conformal.min_days:
            return True, calibrated
        return False, scored - calibrated

    @cached_property
    def forecasts(self) -> pd.DataFrame:
        """One row per forecast file: status, time, weather and trigger."""
        out = []
        for path in sorted(self._path("forecasts").glob("*/*.json")):
            d = json.loads(path.read_text(encoding="utf-8"))
            out.append(
                {
                    "target_day": date.fromisoformat(d["target_date"]),
                    "model_id": d["model_id"],
                    "status": d["status"],
                    "on_time": d["on_time"],
                    "source": (d.get("trigger") or {}).get("source"),
                }
            )
        return pd.DataFrame(out)

    @cached_property
    def claude_calls(self) -> pd.DataFrame:
        """One row per live Claude forecast: attempts, tokens, cost and seconds."""
        out = []
        for path in sorted((self._path("logs") / "claude").glob("*.json")):
            d = json.loads(path.read_text(encoding="utf-8"))
            attempts = d["attempts"]
            out.append(
                {
                    "target_day": date.fromisoformat(d["target_date"]),
                    "attempts": len(attempts),
                    "input_tokens": sum(a["input_tokens"] for a in attempts),
                    "output_tokens": sum(a["output_tokens"] for a in attempts),
                    "cost_usd": d["cost_usd"],
                    "seconds": sum(a["latency_seconds"] for a in attempts),
                }
            )
        return pd.DataFrame(out)

    @cached_property
    def ledger_rows(self) -> int:
        lines = self._path("ledger").read_text(encoding="utf-8").splitlines()
        return len(lines) - 1

    # --- fixed parts -------------------------------------------------------

    @cached_property
    def backtest(self) -> dict[str, Any]:
        """``backtest/report.json``: a sanity check from before launch, never a live result."""
        path = REPO_ROOT / settings()["paths"]["backtest"] / "report.json"
        return json.loads(path.read_text(encoding="utf-8"))

    @cached_property
    def backtest_averages(self) -> pd.DataFrame:
        return pd.DataFrame(self.backtest["summary"]).set_index(["model_id", "zone"])

    @cached_property
    def backtest_hours(self) -> pd.DataFrame:
        return behaviour.backtest_hours(REPO_ROOT)

    @cached_property
    def backtest_daily(self) -> pd.DataFrame:
        """The backtest's MAE per model, zone and day."""
        keys = ["model_id", "zone", "target_day"]
        return self.backtest_hours.groupby(keys)["abs_error"].mean().rename("mae").reset_index()

    @cached_property
    def prices(self) -> pd.DataFrame:
        """Hourly prices of the fixed period that chapters 2 and 5 describe."""
        hourly = processed.rebuild_prices(REPO_ROOT).hourly
        days = hourly["delivery_day"]
        return hourly[(days >= DESCRIPTIVE_START) & (days <= DESCRIPTIVE_END)].copy()

    @cached_property
    def conformal(self) -> ConformalSettings:
        config = yaml.safe_load((REPO_ROOT / "config/models/gbm_v1.yaml").read_text("utf-8"))
        return ConformalSettings.from_config(config["conformal"])


def frozen_tests(checkpoint: str) -> dict[str, Any] | None:
    """The committed test results of a checkpoint, once ``spf report snapshot`` has saved them."""
    path = SNAPSHOT_DIR / f"tests-{checkpoint}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def daily_means(hours: pd.DataFrame) -> pd.DataFrame:
    """Bias, misses and width per model and zone: first over the hours of a day, then over days.

    The same order as every score, so that a day with 23 or 25 hours counts as one day.
    """
    columns = ["error", "above_p50", "below_p10", "above_p90", "width"]
    keys = ["model_id", "zone"]
    daily = hours.assign(width=hours["p90"] - hours["p10"]).groupby([*keys, "target_day"])
    by_zone = daily[columns].mean().groupby(keys)
    return by_zone.mean().assign(days=by_zone.size())


def record_until(last_day: date, out: Path, root: Path = REPO_ROOT) -> ReportData:
    """The record as it stood after ``last_day`` was scored, copied into ``out``.

    A checkpoint's snapshot shows that day and nothing later, whenever it is made.
    """
    paths = settings()["paths"]
    for folder in ("scores/daily", f"{paths['logs']}/claude"):
        (out / folder).mkdir(parents=True, exist_ok=True)
        for path in (root / folder).glob("*.json"):
            if path.name[:10] <= last_day.isoformat():
                shutil.copy(path, out / folder / path.name)
    for path in (root / paths["forecasts"]).iterdir():
        if path.is_dir() and path.name <= last_day.isoformat():
            shutil.copytree(path, out / paths["forecasts"] / path.name, dirs_exist_ok=True)
    header, *rows = (root / paths["ledger"]).read_text(encoding="utf-8").splitlines()
    column = header.split(",").index("target_date")
    kept = [row for row in rows if row.split(",")[column] <= last_day.isoformat()]
    (out / paths["ledger"]).parent.mkdir(parents=True, exist_ok=True)
    (out / paths["ledger"]).write_text("\n".join([header, *kept]) + "\n", encoding="utf-8")
    return ReportData(out)
