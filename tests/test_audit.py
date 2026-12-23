"""The audit: its own recomputation agrees with the pipeline, and it notices tampering."""

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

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


def result(machine: str, identical: bool) -> dict:
    model = {"identical": identical, "max_abs_diff": 0.0 if identical else 1.5}
    return {"target_date": "2026-12-05", "machine": machine, "models": {"gbm_v1": model}}


def test_only_the_live_kind_of_machine_can_fail_the_replay() -> None:
    assert report.replay_check([result("Linux x86_64", True)]).ok
    failed = report.replay_check([result("Linux x86_64", False)])
    assert not failed.ok and failed.integrity and "2026-12-05 gbm_v1 (1.5)" in failed.detail
    elsewhere = report.replay_check([result("Darwin arm64", False)])
    assert not elsewhere.ok and not elsewhere.integrity and "repeat it there" in elsewhere.detail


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
