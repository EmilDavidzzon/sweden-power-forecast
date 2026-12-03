"""The STOP 2 report, against recorded GitHub Actions logs (tests/fixtures/github/)."""

import json
from datetime import UTC, date, datetime

from spf import stop2

from .conftest import FIXTURES

PROBE_LOG = (FIXTURES / "github" / "probe_run.log").read_text(encoding="utf-8")
FORECAST_LOG = (FIXTURES / "github" / "forecast_dry_run.log").read_text(encoding="utf-8")


def probe_line(at: str, run: str, hours: int, day: str, http: int) -> str:
    """A PROBE line in the exact format of the recorded run."""
    return (
        f"probe\tProbe\t{at}.0000000Z PROBE now={at}Z ecmwf_00z_run={run} "
        f"hours={hours}/72 elpris_next_day={day} http={http}"
    )


def test_recorded_probe_line_is_parsed_and_the_echoed_command_is_not() -> None:
    [seen] = stop2.parse_probe_log(PROBE_LOG, "workflow_dispatch")
    assert seen.at == datetime(2026, 12, 2, 9, 51, 34, tzinfo=UTC)
    assert seen.run_day == date(2026, 12, 2) and seen.complete
    assert seen.price_day == date(2026, 12, 3) and not seen.published


def test_timings_take_the_first_observation() -> None:
    log = "\n".join(
        [
            probe_line("2026-12-03T04:00:05", "2026-12-03", 0, "2026/12-04", 404),
            probe_line("2026-12-03T04:10:07", "2026-12-03", 40, "2026/12-04", 404),
            probe_line("2026-12-03T04:20:04", "2026-12-03", 72, "2026/12-04", 404),
            probe_line("2026-12-03T12:00:06", "2026-12-03", 72, "2026/12-04", 404),
            probe_line("2026-12-03T12:10:03", "2026-12-03", 72, "2026/12-04", 200),
            probe_line("2026-12-03T12:20:03", "2026-12-03", 72, "2026/12-04", 200),
        ]
    )
    observations = stop2.parse_probe_log(log, "schedule")
    weather = stop2.weather_timings(observations).iloc[0]
    assert weather["Last seen incomplete"] == "04:10" and weather["First seen complete"] == "04:20"
    assert weather["Before the 06:41 attempt"] == "yes"
    assert weather["Probes (scheduled)"] == "6 (6)"
    prices = stop2.price_timings(observations).iloc[0]
    assert (prices["Last 404"], prices["First 200"]) == ("12:00", "12:10")
    assert prices["Counted as public from"] == "13:00"  # 14:00 Stockholm in winter
    assert prices["Out by then"] == "yes"


def test_unobserved_deadlines_are_unknown_not_missed() -> None:
    late_probe = stop2.parse_probe_log(
        probe_line("2026-12-03T09:51:34", "2026-12-03", 72, "2026/12-04", 404), "workflow_dispatch"
    )
    assert stop2.weather_timings(late_probe).iloc[0]["Before the 06:41 attempt"] == "unknown"
    late_run = stop2.parse_probe_log(
        "\n".join(
            [
                probe_line("2026-12-03T06:50:00", "2026-12-03", 40, "2026/12-04", 404),
                probe_line("2026-12-03T07:00:00", "2026-12-03", 72, "2026/12-04", 404),
            ]
        ),
        "schedule",
    )
    assert stop2.weather_timings(late_run).iloc[0]["Before the 06:41 attempt"] == "no"


def test_recorded_forecast_run_is_parsed() -> None:
    run = stop2.parse_forecast_log(FORECAST_LOG)
    assert run["dry_run"] is True
    assert run["models_requested"] == ["naive_d7", "naive_sd", "gbm_v1"]
    assert (run["target_day"], run["on_time"]) == ("2026-12-03", True)
    assert run["statuses"] == {"naive_d7": "ok", "naive_sd": "ok", "gbm_v1": "missing_source"}


def fake_gh(args: list[str]) -> str:
    if args[:2] == ["run", "list"] and "probe.yml" in args:
        return json.dumps([{"databaseId": 1, "event": "workflow_dispatch", "status": "completed"}])
    if args[:2] == ["run", "list"] and "forecast.yml" in args:
        run = {
            "databaseId": 2,
            "createdAt": "2026-12-02T10:55:09Z",
            "headSha": "0" * 40,
            "conclusion": "success",
            "url": "https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/2",
        }
        return json.dumps([run])
    if args[:2] == ["run", "view"]:
        return PROBE_LOG if args[2] == "1" else FORECAST_LOG
    raise AssertionError(f"unexpected gh call: {args}")


def test_report_has_every_section_and_flags_what_is_missing(data_root) -> None:
    text = stop2.report(
        date(2026, 11, 1),
        date(2026, 12, 2),
        root=data_root,
        gh=fake_gh,
        now=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
    )
    for heading in ("## 1. Raw data", "#### Gaps", "## 2. Probe timings", "## 3. Forecast dry run"):
        assert heading in text
    assert "379 files on disk, unknown committed" in text  # the fixture copy is no git repository
    assert "none of the probe's scheduled runs has fired" in text
    assert "**Not in this run:** lear_v1, gbm_adaptive_v1, ensemble_v1" in text
    assert "| `gbm_v1` | missing_source |" in text
