"""``ensemble_v1``: the mean of two members' P50 (SPEC.md 6.4)."""

from __future__ import annotations

import numpy as np

from spf.config import zones
from spf.models.base import MissingInput, ZoneForecast


def combine(
    members: dict[str, dict[str, ZoneForecast] | None], member_ids: list[str]
) -> dict[str, ZoneForecast]:
    """Hour-by-hour mean of the members' P50.

    Raises ``MissingInput`` if any member has no forecast: the ensemble is then
    missing too, rather than silently degrading to fewer members.
    """
    missing = [model_id for model_id in member_ids if not members.get(model_id)]
    if missing:
        raise MissingInput(f"ensemble members missing: {', '.join(missing)}")
    return {
        zone: ZoneForecast(
            p50=tuple(map(float, np.mean([members[m][zone].p50 for m in member_ids], axis=0)))
        )
        for zone in zones()
    }
