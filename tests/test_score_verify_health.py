"""Scoring end to end, integrity checks and health logic."""

import json
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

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
    assert summary["n_days"] == 1 and summary["phase"] == "start"
    assert "hypotheses" not in summary and "descriptive_tests" not in summary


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


def fake_gh(calls, issues):
    def gh(args):
        calls.append(args)
        return json.dumps(issues) if args[:2] == ["issue", "list"] else ""

    return gh


def test_issue_is_opened_updated_and_closed() -> None:
    calls = []
    now = datetime(2027, 1, 10, 9, 30, tzinfo=UTC)
    ours = [{"number": 12, "title": health.TITLE}]
    assert health.sync_issue(["x"], now, fake_gh(calls, [])) == "opened"
    assert ["issue", "create"] in [c[:2] for c in calls]
    assert health.sync_issue(["x"], now, fake_gh(calls, ours)) == "updated"
    assert health.sync_issue([], now, fake_gh(calls, ours)) == "closed"
    assert health.sync_issue([], now, fake_gh(calls, [])) == "healthy"


def test_a_healthy_pipeline_leaves_other_issues_open() -> None:
    calls = []
    now = datetime(2027, 1, 10, 9, 30, tzinfo=UTC)
    audit = [{"number": 7, "title": "Audit: a check failed"}]
    assert health.sync_issue([], now, fake_gh(calls, audit)) == "healthy"
    assert [c[:2] for c in calls] == [["issue", "list"]]
    assert health.sync_issue([], now, fake_gh(calls, audit), "Audit: a check failed") == "closed"


def test_reminders_open_once_from_their_date() -> None:
    calls = []
    early, due = (datetime(2027, m, 1, 12, 30, tzinfo=UTC) for m in (7, 11))
    assert health.sync_reminders(early, fake_gh(calls, [])) == [] and calls == []
    titles = health.sync_reminders(due, fake_gh(calls, []))
    assert len(titles) == 2 and any("token" in t for t in titles)
    known = [{"title": t} for t in titles]
    assert health.sync_reminders(due, fake_gh(calls, known)) == []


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


LAUNCH = date(2026, 12, 5)
NO_FORECASTS = Path("no-forecasts")  # only read for H6's calibrated days


def simulated_scores(scores_dir, n_days):
    rng = np.random.default_rng(0)
    naive = 20 + rng.normal(size=n_days)
    maes = {
        "naive_sd": naive,
        "naive_d7": naive + 1,
        "gbm_v1": naive - 3 + rng.normal(size=n_days),
        "lear_v1": naive - 2 + rng.normal(size=n_days),
        "gbm_adaptive_v1": naive - 3 + rng.normal(size=n_days),
        "claude_v1": naive + rng.normal(size=n_days),
    }
    write_scores(scores_dir, [LAUNCH + timedelta(days=i) for i in range(n_days)], maes)
    return maes


def summary_after(scores_dir, n_days):
    """The summary on the afternoon when delivery day ``n_days`` is scored."""
    return score.build_summary(scores_dir, NO_FORECASTS, LAUNCH + timedelta(days=n_days - 2))


@pytest.mark.parametrize(
    ("n_days", "phase"), [(29, "start"), (30, "descriptive"), (89, "descriptive")]
)
def test_nothing_shows_a_test_before_day_90(tmp_path, monkeypatch, n_days, phase) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("a test statistic was computed too early")

    monkeypatch.setattr(dm_test, "dm_test", forbidden)
    simulated_scores(tmp_path, n_days)
    summary = summary_after(tmp_path, n_days)
    assert summary["phase"] == phase and summary["day_number"] == n_days
    month = reports.monthly_report("2026-12", tmp_path, NO_FORECASTS)
    everything = json.dumps(summary) + reports.leaderboard_markdown(summary)
    everything += reports.status_markdown(summary) + month
    for word in ("p_value", "p-value", "statistic", "Diebold", "hypotheses"):
        assert word not in everything
    expected = "Too early to compare models" if phase == "start" else "First descriptive look"
    assert expected in reports.status_markdown(summary)


def test_tests_appear_from_day_90_labelled(tmp_path) -> None:
    maes = simulated_scores(tmp_path, 90)
    summary = summary_after(tmp_path, 90)
    assert summary["phase"] == "interim" and "no conclusions" in summary["phase_note"]
    (interim,) = summary["tests"]
    assert interim["checkpoint"] == "interim" and "No conclusion" in interim["label"]
    assert summary["descriptive_tests_note"].startswith("Descriptive only")
    found = [
        t
        for t in interim["descriptive_tests"]
        if t["model_id"] == "gbm_v1" and t["versus"] == "naive_sd" and t["zone"] == "SE3"
    ]
    expected = dm_test.dm_test(maes["gbm_v1"] - maes["naive_sd"])
    assert len(found) == 1 and found[0]["statistic"] == pytest.approx(expected.statistic)


@pytest.mark.parametrize("later", [91, 179])
def test_the_interim_tests_do_not_change_after_day_90(tmp_path, later) -> None:
    maes = simulated_scores(tmp_path, 90)
    at_90 = summary_after(tmp_path, 90)
    extreme = {model: np.full(later - 90, 500.0 * i) for i, model in enumerate(maes)}
    write_scores(tmp_path, [LAUNCH + timedelta(days=i) for i in range(90, later)], extreme)
    after = summary_after(tmp_path, later)
    assert after["n_days"] == later and after["since_launch"] != at_90["since_launch"]
    assert after["tests"] == at_90["tests"]  # H1 to H7 and the descriptive tests


def test_a_checkpoint_waits_for_a_day_that_may_still_be_scored(tmp_path) -> None:
    simulated_scores(tmp_path, 91)
    late = tmp_path / "daily" / f"{LAUNCH + timedelta(days=87)}.json"  # day 88
    stored = late.read_text()
    late.unlink()
    assert summary_after(tmp_path, 91)["tests"] == [
        {"checkpoint": "interim", "waiting_for": ["2027-03-02"]}
    ]
    given_up = summary_after(tmp_path, 97)["tests"][0]  # past the week in which it is retried
    assert given_up["hypotheses"][0]["n"] == 89
    late.write_text(stored)
    assert summary_after(tmp_path, 91)["tests"][0]["hypotheses"][0]["n"] == 90


def test_the_final_analysis_stands_next_to_the_primary_one(tmp_path) -> None:
    simulated_scores(tmp_path, 366)
    rows = reports.official_rows(tmp_path)
    at_200 = rows[rows["target_day"] < LAUNCH + timedelta(days=200)]
    today = LAUNCH + timedelta(days=198)
    primary_before = score.checkpoint_tests(at_200, LAUNCH, tmp_path, NO_FORECASTS, today)
    summary = summary_after(tmp_path, 366)
    primary, final = summary["tests"]
    assert [primary] == primary_before and primary["last_day"] == "2027-06-02"
    assert final["last_day"] == "2027-12-04" and final["hypotheses"][0]["n"] == 365
    assert "does not replace" in final["label"] and "does not replace" in summary["phase_note"]
    assert "supported" in primary["hypotheses"][0]
    assert not any("supported" in h or "robust" in h for h in final["hypotheses"])
    assert {t["n"] for t in primary["descriptive_tests"]} == {180}
    assert {t["n"] for t in final["descriptive_tests"]} == {365}


def test_an_unchanged_summary_is_not_rewritten(tmp_path) -> None:
    simulated_scores(tmp_path, 3)
    path = tmp_path / "summary.json"
    assert score.write_summary(path, score.build_summary(tmp_path, NO_FORECASTS, LAUNCH))
    before = path.read_bytes()
    later = score.build_summary(tmp_path, NO_FORECASTS, LAUNCH) | {
        "generated_at_utc": "2030-01-01T00:00:00Z"
    }
    assert not score.write_summary(path, later) and path.read_bytes() == before
    simulated_scores(tmp_path, 4)
    assert score.write_summary(path, score.build_summary(tmp_path, NO_FORECASTS, LAUNCH))


def test_monthly_report_lists_everything_that_does_not_count(tmp_path) -> None:
    scores, forecasts = tmp_path / "scores", tmp_path / "forecasts"
    simulated_scores(scores, 27)  # 5 to 31 December
    (scores / "daily" / "2026-12-20.json").unlink()  # forecast, never scored
    (scores / "daily" / "2026-12-21.json").unlink()  # nothing at all
    path = scores / "daily" / "2026-12-22.json"
    document = json.loads(path.read_text())
    document["models"]["claude_v1"] |= {"scored": False, "reason": "status failed"}
    path.write_text(json.dumps(document))
    for day, model_id, source, run in (
        ("2026-12-20", "gbm_v1", "single_run", "2026-12-19T00:00Z"),
        ("2026-12-12", "gbm_v1", "missing", None),
        ("2026-12-12", "naive_d7", "missing", None),
        ("2026-12-11", "lear_v1", "single_run", "2026-12-09T00:00Z"),
    ):
        inputs = {"weather_source": source, "weather_run_init_utc": run}
        folder = forecasts / day
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"model_id": model_id, "status": "ok", "inputs": inputs})
        (folder / f"{model_id}.json").write_text(text)
    report = reports.monthly_report("2026-12", scores, forecasts)
    assert "(25 of 27)" in report
    assert "- 2026-12-20, every model: never scored" in report
    assert "- 2026-12-21, every model: no forecasts were made" in report
    assert "- 2026-12-22 `claude_v1`: status failed" in report
    assert "- 2026-12-06 `ensemble_v1`: no forecast file" in report
    assert "- 2026-12-12, `gbm_v1`: no weather at all" in report
    assert "- 2026-12-11, `lear_v1`: an older ECMWF run, run of 2026-12-09T00:00Z" in report
    assert "nan" not in report  # these made-up scores have no intervals


def test_monthly_report_waits_for_days_that_may_still_be_scored(tmp_path) -> None:
    simulated_scores(tmp_path, 26)  # 31 December is not scored yet
    assert score._unsettled(
        reports.delivery_days("2026-12", LAUNCH), tmp_path, date(2027, 1, 1)
    ) == [date(2026, 12, 31)]
    # after the lookback no run will score it any more: the report is written without it
    assert (
        score._unsettled(reports.delivery_days("2026-12", LAUNCH), tmp_path, date(2027, 1, 8)) == []
    )


def test_readme_leaderboard(tmp_path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        f"# Title\n\n{reports.STATUS_START}\nold\n{reports.STATUS_END}\n\n"
        f"{reports.LEADERBOARD_START}\nold\n{reports.LEADERBOARD_END}\n\nEnd\n"
    )
    summary = {
        "n_days": 3,
        "first_scored_day": "2027-01-01",
        "last_scored_day": "2027-01-03",
        "phase_note": "Day 30 of the experiment.",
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
    assert reports.update_readme(readme, summary)
    text = readme.read_text()
    assert "old" not in text and "| `gbm_v1` | 10.00 | 0.80 | 79% | 2.50 | 3 |" in text
    assert "**Status:** Day 30 of the experiment. Last scored delivery day: 2027-01-03." in text
    assert text.endswith("End\n")
    plain = tmp_path / "plain.md"
    plain.write_text("no markers")
    assert not reports.update_readme(plain, summary)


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
