"""spf crosscheck on recorded responses."""

import json
from datetime import UTC, date, datetime

from spf.data.store import RawResponse, raw_path, save_raw
from spf.eval import crosscheck
from spf.sources import elpris

from .conftest import load_fixture

FETCHED = datetime(2026, 12, 2, 10, tzinfo=UTC)


def test_crosscheck_on_recorded_days(data_root) -> None:
    # e2e data holds ENTSO-E prices (daily for 2 December, monthly for October);
    # add the recorded elprisetjustnu day files for SE3.
    for day in (date(2026, 12, 2), date(2026, 10, 25)):
        body = load_fixture(f"elprisetjustnu/{day}_SE3.json")
        raw = RawResponse(elpris.SOURCE, elpris.url_for(day, "SE3"), FETCHED, 200, body)
        save_raw(raw_path(elpris.SOURCE, elpris.raw_key(day, "SE3"), data_root), raw)
    result = crosscheck.run([date(2026, 12, 2), date(2026, 10, 25)], data_root)
    assert result["zone_days"] == 8
    assert result["zone_days_compared"] == 2  # only SE3 has both sources here
    assert result["periods_compared"] == 96 + 100
    assert result["largest_abs_diff_eur_mwh"] <= 0.01
    assert result["all_within_tolerance"] is False  # six zone-days could not be compared
    md, js = crosscheck.write(result, data_root)
    assert "| 2026-10-25 | SE3 | 100 | 100 | 100 |" in md.read_text()
    assert json.loads(js.read_text())["periods_compared"] == 196


def test_configured_days_cover_the_hard_cases() -> None:
    days = crosscheck.configured_days()
    assert len(days) == 7
    assert {date(2025, 9, 30), date(2025, 10, 1), date(2026, 3, 29), date(2026, 10, 25)} <= set(
        days
    )
