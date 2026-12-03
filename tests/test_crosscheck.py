"""spf crosscheck: recorded elprisetjustnu.se days against synthetic ENTSO-E responses."""

import json
from datetime import UTC, date, datetime

from spf.config import REPO_ROOT
from spf.data.store import RawResponse, raw_path, save_raw
from spf.eval import crosscheck
from spf.sources import entsoe

from .conftest import FIXTURES

FETCHED = datetime(2026, 12, 2, 10, tzinfo=UTC)
# The report may hold counts, flags and differences, never a price (DATA_SOURCES.md).
REPORT_KEYS = {
    "generated_at_utc",
    "days",
    "zones",
    "tolerance_eur_mwh",
    "zone_days",
    "zone_days_compared",
    "periods_compared",
    "largest_abs_diff_eur_mwh",
    "all_within_tolerance",
    "rows",
}
ROW_KEYS = {
    "day",
    "zone",
    "expected_periods",
    "entsoe_periods",
    "elprisetjustnu_periods",
    "same_periods",
    "max_abs_diff_eur_mwh",
}


def put_synthetic_entsoe(root, day: date, zone: str) -> None:
    xml = (FIXTURES / "entsoe" / f"synthetic_A44_{day}_{zone}.xml").read_text(encoding="utf-8")
    raw = RawResponse(entsoe.SOURCE, entsoe.API_URL, FETCHED, 200, xml)
    save_raw(raw_path(entsoe.SOURCE, f"{day:%Y}/{day}_{zone}", root), raw)


def test_crosscheck_reports_counts_and_differences_only(data_root) -> None:
    days = [date(2026, 12, 2), date(2026, 10, 25)]
    for day in days:  # the end-to-end data holds elprisetjustnu.se for every zone
        put_synthetic_entsoe(data_root, day, "SE3")
    result = crosscheck.run(days, data_root)
    assert result["zone_days"] == 8
    assert result["zone_days_compared"] == 2  # only SE3 has both sources here
    assert result["periods_compared"] == 96 + 100
    assert result["largest_abs_diff_eur_mwh"] > 0.01  # made-up ENTSO-E prices
    assert result["all_within_tolerance"] is False
    md, js = crosscheck.write(result, data_root)
    assert "| 2026-10-25 | SE3 | 100 | 100 | 100 |" in md.read_text()
    written = json.loads(js.read_text())
    assert set(written) == REPORT_KEYS
    assert all(set(row) == ROW_KEYS for row in written["rows"])


def test_committed_report_holds_no_prices() -> None:
    written = json.loads((REPO_ROOT / "reports" / "crosscheck.json").read_text())
    assert set(written) == REPORT_KEYS
    assert all(set(row) == ROW_KEYS for row in written["rows"])


def test_configured_days_cover_the_hard_cases() -> None:
    days = crosscheck.configured_days()
    assert len(days) == 7
    assert {date(2025, 9, 30), date(2025, 10, 1), date(2026, 3, 29), date(2026, 10, 25)} <= set(
        days
    )
