"""The audit: its own recomputation agrees with the pipeline, and it notices tampering."""

import gzip
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from spf import cli, health
from spf.audit import behaviour, checks, replay, report
from spf.data import features
from spf.eval import metrics

from .test_forecast_pipeline import dry_run

TARGET = date(2026, 12, 2)


@pytest.mark.usefixtures("small_gbm")
def test_replay_reproduces_a_day_and_notices_a_changed_number(data_root, monkeypatch) -> None:
    dry_run(data_root, data_root, TARGET, monkeypatch)
    prices, weather = features.load_inputs(data_root)
    first = TARGET - timedelta(days=40)  # the history dry_run trains on
    table = features.build_table(first, TARGET - timedelta(days=1), prices, weather)
    result = replay.replay_day(TARGET, prices, weather, table, data_root)
    # LEAR, and so the ensemble, needs more history than the fixtures hold
    assert set(result["models"]) == {"naive_d7", "naive_sd", "gbm_v1", "gbm_adaptive_v1"}
    for model_id in result["models"]:
        outcome = result["models"][model_id]
        assert outcome["identical"] and outcome["max_input_diff"] == 0, model_id
    path = data_root / "forecasts" / str(TARGET) / "naive_sd.json"
    document = json.loads(path.read_text())
    document["zones"]["SE3"][5]["p50"] += 0.001
    path.write_text(json.dumps(document))
    changed = replay.replay_day(TARGET, prices, weather, table, data_root)["models"]["naive_sd"]
    assert not changed["identical"] and changed["max_abs_diff"] == pytest.approx(0.001)


def test_weather_from_the_second_of_issue_counts_if_the_file_used_it() -> None:
    second = datetime(2026, 12, 11, 8, 50, 45, tzinfo=UTC)
    document = {"issued_at_utc": "2026-12-11T08:50:45Z", "inputs": {"weather_source": "missing"}}
    assert checks.issue_moment(document) == second  # it arrived too late for this run
    document["inputs"]["weather_source"] = "forecast_api"
    assert second + timedelta(seconds=0.4) <= checks.issue_moment(document)
    assert checks.issue_moment(document) < second + timedelta(seconds=1)


def test_prices_that_came_days_late_are_not_given_to_the_run_before_them(tmp_path) -> None:
    day = date(2027, 3, 3)
    path = tmp_path / "data/raw/elprisetjustnu/2027/2027-03-03_SE3.json.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(b'{"fetched_at_utc": "2027-03-04T10:05:00+00:00"}'))
    morning = datetime(2027, 3, 3, 8, 50, tzinfo=UTC)
    assert checks.late_prices(tmp_path, date(2027, 3, 4), morning) == [("SE3", day)]
    # a run fetches what is missing in its first minutes
    assert not checks.published_late(tmp_path, "SE3", day, datetime(2027, 3, 4, 10, tzinfo=UTC))


def replayed(**model) -> dict:
    return {"identical": False, "max_abs_diff": 1.5, "same_rounding": True, **model}


X86, NO_AVX512, ARM = [[replay.AVX512_ON, replay.AVX512_OFF], [replay.AVX512_OFF], [replay.NOT_X86]]


@pytest.mark.parametrize(
    ("model", "available", "expected"),
    [
        (replayed(identical=True), ARM, replay.EXACT),
        (replayed(), X86, replay.MISMATCH),
        (replayed(), NO_AVX512, replay.MISMATCH),  # same rounding, other numbers
        (replayed(same_rounding=False), NO_AVX512, replay.NOT_TESTABLE),  # the live run had AVX-512
        (replayed(same_rounding=False), X86, replay.MISMATCH),  # neither setting explains it
        (replayed(same_rounding=None), NO_AVX512, replay.NOT_TESTABLE),  # a day without weather
        (replayed(same_rounding=None), X86, replay.MISMATCH),  # both settings were tried
        (replayed(), ARM, replay.NOT_TESTABLE),
        ({"identical": False, "error": "failed: x"}, ARM, replay.MISMATCH),
    ],
)
def test_a_replayed_forecast_is_judged_by_what_this_processor_can_show(
    model, available, expected
) -> None:
    assert replay.outcome(model, available) == expected


def test_only_a_mismatch_fails_the_replay() -> None:
    def check(outcome: str):
        model = {"max_abs_diff": 1.5, "outcome": outcome}
        return report.replay_check([{"target_date": "2026-12-05", "models": {"gbm_v1": model}}])

    assert check(replay.EXACT).ok
    note = check(replay.NOT_TESTABLE)
    assert not note.ok and not note.integrity
    failed = check(replay.MISMATCH)
    assert not failed.ok and failed.integrity and "2026-12-05 gbm_v1 (1.5)" in failed.detail


def test_the_input_snapshot_shows_the_live_runs_rounding() -> None:
    wind = pd.Series([3.7, 26.0, 11.3])
    snapshot = pd.DataFrame({"wind": wind, "wind3": wind.clip(upper=25.0) ** 3})
    assert replay.same_rounding(snapshot) is True
    snapshot.loc[2, "wind3"] = np.nextafter(snapshot["wind3"][2], np.inf)  # the last binary digit
    assert replay.same_rounding(snapshot) is False
    assert replay.same_rounding(snapshot.assign(wind=np.nan, wind3=np.nan)) is None


@pytest.mark.parametrize(
    ("rounding", "expected"),
    [(True, [replay.AVX512_ON]), (False, [replay.AVX512_OFF]), (None, X86)],
)
def test_a_day_is_replayed_with_the_setting_its_inputs_show(
    data_root, monkeypatch, rounding, expected
) -> None:
    folder = data_root / "forecasts" / str(TARGET)
    folder.mkdir(parents=True)
    document = {"model_id": "gbm_v1", "status": "ok", "inputs": {"input_snapshot": "x.parquet"}}
    (folder / "gbm_v1.json").write_text(json.dumps(document))
    pd.DataFrame({"wind": [1.0]}).to_parquet(folder / "x.parquet")
    monkeypatch.setattr(replay, "same_rounding", lambda snapshot: rounding)
    assert replay.settings_for(TARGET, X86, data_root) == expected


def test_a_subprocess_can_run_without_avx512(monkeypatch) -> None:
    monkeypatch.setenv("NPY_DISABLE_CPU_FEATURES", "")
    command = [sys.executable, "-c", "from spf import processor; print(processor.uses_avx512())"]
    with replay._environment(replay.AVX512_OFF):
        without = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    assert without.strip() == "False"
    assert os.environ["NPY_DISABLE_CPU_FEATURES"] == ""


@pytest.mark.parametrize("n_hours", [23, 24, 25])
def test_independent_metrics_agree_with_the_pipeline(n_hours) -> None:
    rng = np.random.default_rng(n_hours)
    for _ in range(50):
        truth = rng.normal(50, 30, n_hours).round(2)
        p50 = truth + rng.normal(0, 10, n_hours).round(0)
        p10, p90 = p50 - 8, p50 + 8
        previous = rng.normal(50, 30, 24)
        hours = [{"p10": a, "p50": b, "p90": c} for a, b, c in zip(p10, p50, p90, strict=True)]
        ours = checks.day_metrics(truth, hours, previous)
        theirs = metrics.score_day(truth, p50, p10, p90, previous)
        for name in metrics.METRICS:
            assert ours[name] == pytest.approx(float(theirs[name])), name


def test_the_earliest_of_two_equal_blocks_wins() -> None:
    """2026-12-11, claude_v1, SE1: rounding noise in the 16th digit picked the later block."""
    p50 = [33.0, 32.0, 31.0, 31.0, 32.0, 36.0, 43.0]
    assert metrics.cheapest_window(p50) == 1
    truth = np.array([70.0, 68.0, 67.0, 65.0, 63.0, 72.0, 80.0])
    hours = [{"p10": None, "p50": p, "p90": None} for p in p50]
    regret, hit = metrics.cheapest_window_regret(truth, p50)
    ours = checks.day_metrics(truth, hours, None)
    assert ours["cheapest_window_regret"] == pytest.approx(regret) and not hit


def test_the_test_code_agrees_with_statsmodels() -> None:
    assert checks.dm_code().ok


def test_a_key_is_found_but_never_repeated(tmp_path, monkeypatch) -> None:
    key = "sk-ant-" + "a1" * 20
    (tmp_path / "notes.txt").write_text(f"key = {key}")
    listed = type("Listed", (), {"stdout": "notes.txt\0"})
    monkeypatch.setattr(checks.subprocess, "run", lambda *args, **kwargs: listed)
    found = checks.secrets(tmp_path)
    assert not found.ok and "notes.txt" in found.detail and key not in found.detail


def test_bias_and_calibration_shares_by_hand() -> None:
    rows = pd.DataFrame(
        {
            "model_id": "gbm_v1",
            "zone": "SE1",
            "target_day": [TARGET] * 4,
            "hour": range(4),
            "p10": 10.0,
            "p50": 20.0,
            "p90": 30.0,
            "y": [5.0, 25.0, 35.0, 45.0],
        }
    )
    table = behaviour.summary(behaviour._with_errors(rows), ["model_id", "zone"]).iloc[0]
    assert table["mean_error"] == -7.5  # too low
    assert table["mae"] == 15.0 and table["above_p50"] == 0.75
    assert table["below_p10"] == 0.25 and table["above_p90"] == 0.5 and table["days"] == 1


def test_the_report_names_failures_and_notes() -> None:
    items = [
        checks.Check("scores", "Daily metrics", False, "2026-12-05: 0.1"),
        checks.Check("data", "Planned weather run used", False, "2026-12-11", integrity=False),
    ]
    text = report.markdown(date(2027, 1, 4), items, {})
    assert "**1 integrity check(s) failed.**" in text
    assert "| FAILED | 2026-12-05: 0.1 |" in text and "| note | 2026-12-11 |" in text


def test_an_audit_that_did_not_finish_can_open_its_issue(monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(
        health, "sync_issue", lambda problems, now, title: opened.append((problems, title))
    )
    monkeypatch.setattr(report, "run", lambda *a, **k: pytest.fail("the audit must not start"))
    assert cli.main(["audit", "--problem", "stopped"]) == 0
    assert opened == [(["stopped"], report.ISSUE_TITLE)]
