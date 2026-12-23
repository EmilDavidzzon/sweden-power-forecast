"""The phase of the experiment: what may be shown and claimed today (PREREGISTRATION.md).

One function decides it for the scoring job, the dashboard and the report:

- ``start`` (days 1 to 29): descriptive tables, too early to compare models;
- ``descriptive`` (days 30 to 89): the first descriptive look, still no tests;
- ``interim`` (from day 90): H1 to H7 on days 1 to 90, labelled interim, no
  conclusions, not updated;
- ``primary`` (from the 180th common day of the primary endpoint): the
  registered analysis, the only one that draws conclusions;
- ``final`` (from day 365): the tests once more on days 1 to 365, next to the
  primary analysis, which they do not replace.

Day N counts delivery days from the first official one, whether or not they
were scored. Nothing in the project may compute a significance test on live
data unless ``tests_allowed`` says so.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

import pandas as pd

from spf.models import registry

DESCRIPTIVE_DAY = 30
INTERIM_DAY = 90
PRIMARY_COMMON_DAYS = 180
FINAL_DAY = 365
PRIMARY_ENDPOINT = ("gbm_v1", "naive_sd", "SE3")  # the models and zone whose common days count


class Phase(StrEnum):
    START = "start"
    DESCRIPTIVE = "descriptive"
    INTERIM = "interim"
    PRIMARY = "primary"
    FINAL = "final"

    @property
    def tests_allowed(self) -> bool:
        """Whether significance tests on live data may be computed at all."""
        return self in (Phase.INTERIM, Phase.PRIMARY, Phase.FINAL)

    @property
    def checkpoints(self) -> list[Phase]:
        """The analyses of H1 to H7 shown in this phase (amendment 6)."""
        if self is Phase.FINAL:
            return [Phase.PRIMARY, Phase.FINAL]
        return [self] if self.tests_allowed else []


def launch_day() -> date | None:
    """The first official delivery day (day 1), or None before launch."""
    return min(
        (e.effective_from for e in registry.load_registry() if e.effective_from), default=None
    )


def day_number(day: date, launch: date) -> int:
    """Day 1 is the first official delivery day."""
    return (day - launch).days + 1


def phase_of(day: int, common_days: int) -> Phase:
    """The phase at delivery day number ``day`` with ``common_days`` primary-endpoint days."""
    if common_days >= PRIMARY_COMMON_DAYS:
        return Phase.FINAL if day >= FINAL_DAY else Phase.PRIMARY
    if day >= INTERIM_DAY:
        return Phase.INTERIM
    return Phase.DESCRIPTIVE if day >= DESCRIPTIVE_DAY else Phase.START


def common_days(rows: pd.DataFrame, model_a: str, model_b: str, zone: str) -> list[date]:
    """Delivery days on which both models were officially scored in ``zone``, oldest first."""
    in_zone = rows[rows["zone"] == zone]
    days = [set(in_zone.loc[in_zone["model_id"] == m, "target_day"]) for m in (model_a, model_b)]
    return sorted(days[0] & days[1])


def current(rows: pd.DataFrame, launch: date) -> tuple[Phase, int]:
    """The phase and day number at the last scored day in ``rows`` (``reports.official_rows``)."""
    day = day_number(rows["target_day"].max(), launch)
    return phase_of(day, len(common_days(rows, *PRIMARY_ENDPOINT))), day


def describe(phase: Phase, day: int) -> str:
    """One or two plain sentences on how to read the results now."""
    text = {
        Phase.START: "Too early to compare models: the first descriptive look is at day 30, "
        "and nothing is tested before day 90.",
        Phase.DESCRIPTIVE: "First descriptive look: averages only, no significance tests "
        "before day 90.",
        Phase.INTERIM: "Interim: the tests cover delivery days 1 to 90 and are not updated, and "
        "no conclusions are drawn before the primary analysis after 180 common days.",
        Phase.PRIMARY: "The primary analysis covers the first 180 common days. "
        "Averages here also include any later days.",
        Phase.FINAL: "The final analysis covers the first 365 delivery days. It does not replace "
        "the conclusions of the primary analysis. "
        "Averages here also include any later days.",
    }[phase]
    return f"Results through delivery day {day}. {text}"
