"""Scoring end to end, integrity checks and health logic."""

import json
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from spf import health, verify
from spf.eval import dm_test, metrics, reports
from spf.models import registry
from spf.pipeline import score

from .conftest import Offline
from .test_forecast_pipeline import dry_run


def forecast_then_score(data_root, tmp_path, target, monkeypatch):
    out = tmp_path / "out"
    dry_run(data_root, out, target, monkeypatch)
    run = score.run_score(
        Offline(),
        datetime(2026, 12, 5, tzinfo=UTC),
        target,
        dry_run=True,
        root=data_root,
        out_root=out,
    )
    return out, run


@pytest.mark.usefixtures("small_gbm")
@pytest.mark.parametrize("target", [date(2026, 12, 2), date(2026, 10, 25)])
def test_scoring_dry_run(data_root, tmp_path, target, monkeypatch) -> None:
    out, run = forecast_then_score(data_root, tmp_path, target, monkeypatch)
    assert run.scored == [target]
    document = json.loads((out / "scores" / "daily" / f"{target}.json").read_text())
    truth = document["truth"]["SE3"]
    assert truth["source"] == "elprisetjustnu"
    assert len(truth["hours"]) == (25 if target.month == 10 else 24)
    naive = document["models"]["naive_d7"]
    assert naive["scored"] and naive["reason"] is None
    forecast = json.loads((out / "forecasts" / str(target) / "naive_d7.json").read_text())
    errors = [
        f["p50"] - t["eur_mwh"]
        for f, t in zip(forecast["zones"]["SE3"], truth["hours"], strict=True)
    ]
    assert naive["zones"]["SE3"]["mae"] == pytest.approx(np.mean(np.abs(errors)))
    claude = document["models"]["claude_v1"]
    assert not claude["scored"] and claude["reason"] == "status skipped_no_key"
    assert verify.schema_problems(out) == []
    summary = json.loads((out / "scores" / "summary.json").read_text())
    assert summary["n_days"] == 1 and summary["interim"] is True
    assert summary["tests"] == []  # fewer than 30 common days


@pytest.mark.usefixtures("small_gbm")
def test_schema_and_snapshot_tampering(data_root, tmp_path, monkeypatch) -> None:
    out, _ = forecast_then_score(data_root, tmp_path, date(2026, 12, 2), monkeypatch)
    path = out / "forecasts" / "2026-12-02" / "naive_d7.json"
    document = json.loads(path.read_text())
    document["status"] = "great"
    path.write_text(json.dumps(document))
    snapshot = out / "forecasts" / "2026-12-02" / "inputs.parquet"
    snapshot.write_bytes(snapshot.read_bytes() + b"\0")
    problems = verify.schema_problems(out)
    assert any("'great' is not one of" in p for p in problems)
    assert sum("input snapshot missing or modified" in p for p in problems) >= 6


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def test_immutability_check(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "forecasts" / "2027-01-01").mkdir(parents=True)
    git(repo.parent, "init", "-q", str(repo))
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "test")
    (repo / "forecasts" / "2027-01-01" / "a.json").write_text("{}")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "forecasts" / "2027-01-01" / "b.json").write_text("{}")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "add only")
    assert verify.immutability_problems(repo, base) == []
    (repo / "forecasts" / "2027-01-01" / "a.json").write_text('{"changed": true}')
    git(repo, "rm", "-q", "forecasts/2027-01-01/b.json")
    git(repo, "commit", "-qam", "edit and delete")
    problems = verify.immutability_problems(repo, base)
    assert any(p.startswith("forecasts/2027-01-01/a.json: M") for p in problems)
    assert len(problems) == 1  # b.json was added and deleted within the range: net nothing


def test_health_quiet_before_launch(tmp_path, monkeypatch) -> None:
    unlaunched = [replace(e, effective_from=None) for e in registry.load_registry()]
    monkeypatch.setattr(registry, "load_registry", lambda *args, **kwargs: unlaunched)
    assert health.check(datetime(2027, 1, 1, 22, tzinfo=UTC), tmp_path) == []


def test_health_problems_after_launch(tmp_path, monkeypatch) -> None:
    live = [
        replace(e, effective_from=date(2027, 1, 1))
        for e in registry.load_registry()
        if e.status == "active"
    ]
    monkeypatch.setattr(health.registry, "load_registry", lambda: live)
    morning = datetime(2027, 1, 10, 9, 30, tzinfo=UTC)
    problems = health.check(morning, tmp_path)
    assert any("no forecast file for 2027-01-11" in p for p in problems)
    assert any("no on-time forecast" in p for p in problems)
    folder = tmp_path / "forecasts" / "2027-01-11"
    folder.mkdir(parents=True)
    for entry in live:
        (folder / f"{entry.model_id}.json").write_text(json.dumps({"on_time": True}))
    assert health.check(morning, tmp_path) == []
    late_evening = datetime(2027, 1, 10, 21, 20, tzinfo=UTC)
    assert any(
        "prices for 2027-01-11 SE1 still missing" in p for p in health.check(late_evening, tmp_path)
    )


def test_health_after_stockholm_midnight_is_not_a_false_alarm(tmp_path, monkeypatch) -> None:
    """A delayed run at 23:38 UTC looks at the next T, whose deadlines have not passed."""
    live = [replace(e, effective_from=date(2027, 1, 1)) for e in registry.load_registry()]
    monkeypatch.setattr(health.registry, "load_registry", lambda: live)
    assert health.check(datetime(2027, 1, 9, 23, 38, tzinfo=UTC), tmp_path) == []
    assert health.check(datetime(2027, 1, 10, 9, 14, tzinfo=UTC), tmp_path) == []
    assert health.check(datetime(2027, 1, 10, 9, 15, tzinfo=UTC), tmp_path) != []


def test_gh_retries_an_api_blip_and_then_shows_its_error(monkeypatch) -> None:
    replies = [subprocess.CompletedProcess([], 1, "", "HTTP 502\n")] * 5
    replies[1] = subprocess.CompletedProcess([], 0, "12\n", "")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: replies.pop(0))
    assert health._gh(["issue", "list"], pause_seconds=0) == "12"
    with pytest.raises(RuntimeError, match="gh issue list failed: HTTP 502"):
        health._gh(["issue", "list"], pause_seconds=0)
    assert replies == []  # 2 calls, then 3


def test_issue_is_opened_updated_and_closed() -> None:
    calls = []

    def fake_gh(state):
        def gh(args):
            calls.append(args[:2])
            return state if args[:2] == ["issue", "list"] else ""

        return gh

    now = datetime(2027, 1, 10, 9, 30, tzinfo=UTC)
    assert health.sync_issue(["x"], now, fake_gh("")) == "opened"
    assert ["issue", "create"] in calls
    assert health.sync_issue(["x"], now, fake_gh("12")) == "updated"
    assert health.sync_issue([], now, fake_gh("12")) == "closed"
    assert health.sync_issue([], now, fake_gh("")) == "healthy"


def write_scores(scores_dir, days, maes):
    for i, day in enumerate(days):
        models = {
            model_id: {
                "status": "ok",
                "on_time": True,
                "scored": True,
                "reason": None,
                "zones": {
                    z: {m: None for m in metrics.METRICS} | {"mae": values[i]}
                    for z in ("SE1", "SE2", "SE3", "SE4")
                },
            }
            for model_id, values in maes.items()
        }
        path = scores_dir / "daily" / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"target_date": str(day), "models": models}))


def test_summary_runs_dm_tests_from_30_common_days(tmp_path) -> None:
    rng = np.random.default_rng(0)
    days = [date(2027, 1, 1) + timedelta(days=i) for i in range(31)]
    naive = 20 + rng.normal(size=31)
    better = naive - 3 + rng.normal(size=31)
    write_scores(tmp_path, days, {"naive_sd": naive, "naive_d7": naive, "gbm_v1": better})
    summary = score.build_summary(tmp_path)
    tests = [
        t
        for t in summary["tests"]
        if t["model_id"] == "gbm_v1" and t["versus"] == "naive_sd" and t["zone"] == "SE3"
    ]
    assert len(tests) == 1
    expected = dm_test.dm_test(better - naive)
    assert tests[0]["statistic"] == pytest.approx(expected.statistic)
    assert tests[0]["p_value"] < 0.001
    write_scores(tmp_path / "short", days[:29], {"naive_sd": naive[:29], "gbm_v1": better[:29]})
    assert score.build_summary(tmp_path / "short")["tests"] == []


def test_readme_leaderboard(tmp_path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        f"# Title\n\n{reports.LEADERBOARD_START}\nold\n{reports.LEADERBOARD_END}\n\nEnd\n"
    )
    summary = {
        "n_days": 3,
        "first_scored_day": "2027-01-01",
        "last_scored_day": "2027-01-03",
        "since_launch": [
            {
                "model_id": "gbm_v1",
                "zone": "all",
                "mae": 10.0,
                "rmae": 0.8,
                "coverage": 0.79,
                "cheapest_window_regret": 2.5,
                "n": 3,
            }
        ],
    }
    assert reports.update_readme(readme, reports.leaderboard_markdown(summary))
    text = readme.read_text()
    assert "old" not in text and "| `gbm_v1` | 10.00 | 0.80 | 79% | 2.50 | 3 |" in text
    assert text.endswith("End\n")
    plain = tmp_path / "plain.md"
    plain.write_text("no markers")
    assert not reports.update_readme(plain, "x")


def test_official_rows_skip_unscored(tmp_path) -> None:
    write_scores(tmp_path, [date(2027, 1, 1)], {"gbm_v1": [5.0]})
    document = json.loads((tmp_path / "daily" / "2027-01-01.json").read_text())
    document["models"]["late_model"] = document["models"]["gbm_v1"] | {
        "scored": False,
        "reason": "late",
    }
    (tmp_path / "daily" / "2027-01-01.json").write_text(json.dumps(document))
    rows = reports.official_rows(tmp_path)
    assert set(rows["model_id"]) == {"gbm_v1"}
    assert isinstance(rows, pd.DataFrame)
