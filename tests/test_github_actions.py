"""The server-side on-time check: GitHub's job completion time against gate closure."""

import json
import subprocess
from datetime import UTC, date, datetime

import pytest

from spf.pipeline import score
from spf.sources import github_actions

from .conftest import Offline, load_fixture
from .test_forecast_pipeline import dry_run

RUN = "https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/47054850085"
JOBS = "github/jobs_47054850085_attempt1.json"  # real response, recorded 2026-12-03
TARGET = date(2026, 12, 2)  # gate closure 2026-12-01 11:00 UTC


def test_the_api_path_follows_the_linked_attempt() -> None:
    assert github_actions.jobs_endpoint(f"{RUN}/attempts/2") == (
        "repos/EmilDavidzzon/sweden-power-forecast/actions/runs/47054850085/attempts/2/jobs"
    )
    # without an attempt every attempt's jobs are read, and the latest completion counts
    assert github_actions.jobs_endpoint(RUN).endswith("/runs/47054850085/jobs?filter=all")
    with pytest.raises(ValueError, match="not a GitHub Actions run URL"):
        github_actions.jobs_endpoint("https://example.com/actions/runs/1")


def test_completion_time_of_the_forecast_job_in_a_real_response() -> None:
    body = load_fixture(JOBS)
    assert [job["name"] for job in body["jobs"]] == ["forecast", "site"]
    assert github_actions.job_completed_at(body) == datetime(2026, 12, 3, 7, 5, 49, tzinfo=UTC)
    body["jobs"][0]["completed_at"] = None  # still running
    assert github_actions.job_completed_at(body) is None
    with pytest.raises(ValueError, match="no job named"):
        github_actions.job_completed_at(body, "deploy")


def fake_gh(completed_at: str | None = None, fail: bool = False):
    """``gh api`` answering with the recorded jobs, the forecast job's time replaced."""
    calls: list[list[str]] = []

    def run(args: list[str]) -> str:
        calls.append(args)
        if fail:
            raise subprocess.CalledProcessError(1, ["gh", *args])
        body = load_fixture(JOBS)
        body["jobs"][0]["completed_at"] = completed_at  # synthetic time for the test day
        return json.dumps(body)

    run.calls = calls
    return run


def forecast_in_actions(data_root, tmp_path, monkeypatch):
    """A dry-run forecast whose files link attempt 1 of a GitHub Actions run."""
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "EmilDavidzzon/sweden-power-forecast")
    monkeypatch.setenv("GITHUB_RUN_ID", "47054850085")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    out = tmp_path / "out"
    dry_run(data_root, out, TARGET, monkeypatch)
    naive = json.loads((out / "forecasts" / str(TARGET) / "naive_d7.json").read_text())
    assert naive["github_run_url"] == f"{RUN}/attempts/1"
    return out


def score_with(gh, data_root, out):
    return score.run_score(
        Offline(), datetime(2026, 12, 5, tzinfo=UTC), TARGET, True, data_root, out, gh=gh
    )


@pytest.mark.usefixtures("small_gbm")
def test_a_forecast_job_that_completed_before_gate_closure_counts(
    data_root, tmp_path, monkeypatch
) -> None:
    out = forecast_in_actions(data_root, tmp_path, monkeypatch)
    gh = fake_gh("2026-12-01T08:52:10Z")
    run = score_with(gh, data_root, out)
    assert run.scored == [TARGET]
    assert gh.calls == [
        [
            "api",
            "repos/EmilDavidzzon/sweden-power-forecast/actions/runs/47054850085/attempts/1/jobs",
        ]
    ]  # one call for all the models of a run
    naive = json.loads((out / "scores" / "daily" / f"{TARGET}.json").read_text())["models"][
        "naive_d7"
    ]
    assert naive["scored"] and naive["job_completed_at_utc"] == "2026-12-01T08:52:10Z"


@pytest.mark.usefixtures("small_gbm")
def test_a_forecast_job_that_completed_after_gate_closure_is_late(
    data_root, tmp_path, monkeypatch
) -> None:
    out = forecast_in_actions(data_root, tmp_path, monkeypatch)
    run = score_with(fake_gh("2026-12-01T11:00:00Z"), data_root, out)  # exactly at gate closure
    assert run.scored == [TARGET]
    models = json.loads((out / "scores" / "daily" / f"{TARGET}.json").read_text())["models"]
    naive = models["naive_d7"]
    assert naive["on_time"] is True  # the runner's clock said on time
    assert not naive["scored"]
    assert naive["reason"] == (
        "late by GitHub's record (forecast job completed 2026-12-01T11:00:00Z, after gate closure)"
    )
    assert models["claude_v1"]["job_completed_at_utc"] is None  # not ok: no need to ask


@pytest.mark.usefixtures("small_gbm")
def test_the_day_waits_when_github_cannot_be_asked(data_root, tmp_path, monkeypatch) -> None:
    out = forecast_in_actions(data_root, tmp_path, monkeypatch)
    for gh in (fake_gh(fail=True), fake_gh(completed_at=None)):
        run = score_with(gh, data_root, out)
        assert run.scored == [] and run.waiting == [TARGET]
        assert "GitHub job times unavailable" in run.notes[-1]
        assert not (out / "scores" / "daily" / f"{TARGET}.json").exists()


def test_a_live_forecast_without_an_actions_run_is_not_official() -> None:
    document = {
        "model_id": "naive_d7",
        "target_date": "2026-12-02",
        "status": "ok",
        "on_time": True,
        "github_run_url": None,
        "zones": {},
    }
    result = score.score_forecast(document, {}, None, effective=True)
    assert result["reason"] == "no GitHub Actions run to confirm the time"
    assert score.score_forecast(document, {}, None, True, require_job_time=False)["scored"]
