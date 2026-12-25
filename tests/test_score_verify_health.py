"""Scoring end to end, integrity checks and health logic."""

import json
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from spf import health, verify
from spf.config import settings
from spf.data.store import raw_path
from spf.eval import dm_test, metrics, reports
from spf.eval import phase as eval_phase
from spf.models import registry
from spf.pipeline import score
from spf.sources import elpris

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


CREDIT_ERROR = (
    "BadRequestError: Error code: 400 - {'type': 'error', 'error': {'type': "
    "'invalid_request_error', 'message': 'Your credit balance is too low to access the "
    "Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.'}, "
    "'request_id': 'req_1'}"
)
MODELS = [
    "naive_d7",
    "naive_sd",
    "lear_v1",
    "gbm_v1",
    "gbm_adaptive_v1",
    "claude_v1",
    "ensemble_v1",
]
D = date(2027, 1, 10)  # the forecasts are made on this day, for the 11th


def at(clock: str, day: date = D) -> datetime:
    return datetime.combine(day, time.fromisoformat(clock), UTC)


@pytest.fixture
def live_models(monkeypatch) -> list[SimpleNamespace]:
    """Seven live models; the stub's last delivery day can be set to end one."""
    models = [SimpleNamespace(model_id=m, last_day=date.max) for m in MODELS]
    for model in models:
        model.is_live = lambda day, m=model: date(2027, 1, 1) <= day <= m.last_day
    monkeypatch.setattr(health.registry, "load_registry", lambda: models)
    return models


def write_forecasts(root: Path, day: date = D, **not_ok: dict | None) -> Path:
    """Files for the forecasts made on ``day``: all fine except ``not_ok``; None writes no file."""
    target = day + timedelta(days=1)
    folder = root / "forecasts" / str(target)
    folder.mkdir(parents=True, exist_ok=True)
    for model_id in MODELS:
        document = {"status": "ok", "on_time": True, "issued_at_utc": f"{day}T06:50:00Z"}
        change = not_ok.get(model_id, {})
        if change is not None:
            (folder / f"{model_id}.json").write_text(json.dumps(document | change))
    for zone in ("SE1", "SE2", "SE3", "SE4"):  # the prices have arrived
        path = raw_path(elpris.SOURCE, elpris.raw_key(target, zone), root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return folder


FAILED = {"status": "failed", "error": CREDIT_ERROR}


@pytest.mark.usefixtures("live_models")
def test_health_is_quiet_when_every_model_is_ok_and_on_time(tmp_path) -> None:
    write_forecasts(tmp_path)
    for clock in ("09:15", "12:30", "21:35"):
        assert health.check(at(clock), tmp_path) == []


@pytest.mark.usefixtures("live_models")
def test_health_names_the_model_that_failed_with_status_and_error(tmp_path) -> None:
    """The last attempt writes a file with on_time true for a failed model too."""
    write_forecasts(tmp_path, claude_v1=FAILED)
    (problem,) = health.check(at("12:30"), tmp_path)
    assert problem.startswith("claude_v1: no forecast for 2027-01-11, status `failed`, error `")
    assert "credit balance is too low" in problem


@pytest.mark.usefixtures("small_gbm")
def test_health_reads_the_files_that_the_forecast_job_writes(
    data_root, tmp_path, monkeypatch
) -> None:
    dry_run(data_root, tmp_path, date(2026, 12, 2), monkeypatch)  # without a key for Claude
    entries = [
        replace(e, effective_from=date(2026, 12, 1) if e.status == "active" else None)
        for e in registry.load_registry()
    ]
    monkeypatch.setattr(health.registry, "load_registry", lambda: entries)
    problems = health.check(at("12:30", date(2026, 12, 1)), tmp_path)
    start = "no forecast for 2026-12-02, status"
    assert sorted(problems) == [
        f"claude_v1: {start} `skipped_no_key`, error `ANTHROPIC_API_KEY is not set`",
        f"ensemble_v1: {start} `missing_source`, error `ensemble members missing: lear_v1`",
        f"lear_v1: {start} `missing_source`, error `SE1: no calibration window is covered by "
        "point-in-time data`",  # the fixtures hold too little history for LEAR
    ]


@pytest.mark.usefixtures("live_models")
def test_health_when_every_model_failed_there_is_no_on_time_forecast(tmp_path) -> None:
    write_forecasts(tmp_path, **{m: FAILED for m in MODELS})
    first, *each = health.check(at("12:30"), tmp_path)
    assert first.startswith("no on-time forecast for 2027-01-11")
    assert [p.split(":")[0] for p in each] == MODELS


@pytest.mark.usefixtures("live_models")
def test_health_tells_missing_late_and_skipped_apart(tmp_path) -> None:
    write_forecasts(
        tmp_path,
        lear_v1=None,
        gbm_v1={"on_time": False, "issued_at_utc": "2027-01-10T11:02:00Z"},
        claude_v1={"status": "skipped_no_key"},
    )
    assert health.check(at("12:30"), tmp_path) == [
        "no forecast file for 2027-01-11 from: lear_v1",
        "gbm_v1: late forecast for 2027-01-11, issued after gate closure "
        "(`2027-01-10T11:02:00Z`), so it is not scored",
        "claude_v1: no forecast for 2027-01-11, status `skipped_no_key`, error `none given`",
    ]


@pytest.mark.usefixtures("live_models")
def test_health_without_any_file(tmp_path) -> None:
    problems = health.check(at("12:30"), tmp_path)
    assert problems == [
        "no on-time forecast for 2027-01-11 from any model: a missed day",
        f"no forecast file for 2027-01-11 from: {', '.join(MODELS)}",
    ]
    # the scoring job fetches no prices for a missed day, so their absence says nothing
    assert health.check(at("21:35"), tmp_path) == problems


@pytest.mark.usefixtures("live_models")
def test_health_late_forecasts_do_not_count_as_on_time(tmp_path) -> None:
    write_forecasts(tmp_path, **{m: {"on_time": False} for m in MODELS})
    problems = health.check(at("12:30"), tmp_path)
    assert problems[0].startswith("no on-time forecast") and len(problems) == 1 + len(MODELS)


def test_health_expects_nothing_from_a_model_after_its_last_day(tmp_path, live_models) -> None:
    write_forecasts(tmp_path, claude_v1=None)
    claude = live_models[MODELS.index("claude_v1")]
    claude.last_day = D + timedelta(days=1)  # its last forecast is for the 11th
    assert health.check(at("12:30"), tmp_path) == [
        "no forecast file for 2027-01-11 from: claude_v1"
    ]
    claude.last_day = D
    assert health.check(at("12:30"), tmp_path) == []


@pytest.mark.usefixtures("live_models")
@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff\xfe", b"null"])
def test_health_survives_an_unreadable_file(tmp_path, content) -> None:
    folder = write_forecasts(tmp_path)
    (folder / "gbm_v1.json").write_bytes(content)
    (problem,) = health.check(at("12:30"), tmp_path)
    assert problem.startswith("gbm_v1: ") and "unreadable file" in problem


@pytest.mark.usefixtures("live_models")
def test_health_error_texts_are_short_harmless_and_on_one_line(tmp_path) -> None:
    error = (
        "Boom\r\n\n# Big\u2028`code` @someone <img src=x>\x00\ud800 #1\nissue: opened " + "x" * 9999
    )
    write_forecasts(tmp_path, claude_v1={"status": "failed", "error": error})
    (problem,) = health.check(at("12:30"), tmp_path)
    assert problem.isprintable() and len(problem) < 300
    # everything that came from the error stands inside one code span, which shows it as it is
    before, inside, after = problem.split("error ")[1].split("`")
    assert before == after == "" and "'code' @someone <img src=x> #1 issue: opened xxx" in inside
    problem.encode()


@pytest.mark.usefixtures("live_models")
def test_health_missing_prices_read_the_same_at_every_run(tmp_path) -> None:
    write_forecasts(tmp_path)
    raw_path(elpris.SOURCE, elpris.raw_key(date(2027, 1, 11), "SE1"), tmp_path).unlink()
    assert health.check(at("21:12"), tmp_path) == []
    missing = health.check(at("21:14"), tmp_path)
    assert missing == ["prices for 2027-01-11 SE1 still missing after 21:13 UTC"]
    assert health.check(at("22:26"), tmp_path) == missing


@pytest.mark.usefixtures("live_models")
def test_health_after_midnight_still_judges_the_morning_before(tmp_path) -> None:
    """GitHub often starts the evening's run after midnight in Stockholm (23:00 UTC in winter)."""
    write_forecasts(tmp_path, claude_v1=FAILED)
    evening = health.check(at("21:35"), tmp_path)
    assert len(evening) == 1
    tomorrow = D + timedelta(days=1)
    for night in (at("23:38"), at("01:17", tomorrow), at("09:14", tomorrow)):
        assert health.check(night, tmp_path) == evening  # nothing new, and no false alarm
    assert "for 2027-01-12" in health.check(at("09:15", tomorrow), tmp_path)[0]


class FakeGitHub:
    """Stands in for ``gh``: one repository's issues, and an e-mail for everything posted."""

    def __init__(self) -> None:
        self.issues: list[dict] = []
        self.emails: list[str] = []
        self.down: set[str] = set()  # commands that fail, such as "issue view"

    def __call__(self, args: list[str]) -> str:
        command = " ".join(args[:2])
        if command in self.down:
            raise RuntimeError(f"gh {command} failed: HTTP 502")
        options = dict(pairwise(args))
        if command == "issue list":
            open_only = options["--state"] == "open"
            return json.dumps([i for i in self.issues if i["open"] or not open_only])
        if command == "issue create":
            issue = {"number": len(self.issues) + 1, "title": options["--title"], "open": True}
            self.issues.append(issue | {"body": options["--body"], "comments": []})
            self.emails.append(options["--body"])
        elif command.startswith("issue "):
            issue = self.issues[int(args[2]) - 1]
            if command == "issue view":
                return json.dumps(issue)
            text = options["--comment" if command == "issue close" else "--body"]
            issue["comments"].append({"body": text})
            issue["open"] = command != "issue close"
            self.emails.append(text)
        return ""


# a day's eight score runs, and the ones that GitHub started after midnight
RUNS = ["12:30", "12:35", "14:18", "14:35", "17:35", "17:44", "21:14", "21:35", "23:38"]


@pytest.mark.usefixtures("live_models")
def test_one_failure_is_one_email_however_many_runs_see_it(tmp_path) -> None:
    write_forecasts(tmp_path, claude_v1=FAILED)
    gh = FakeGitHub()
    done = [health.sync_issue(health.check(at(c), tmp_path), at(c), gh) for c in RUNS]
    assert done == ["opened"] + ["unchanged"] * 8 and len(gh.emails) == 1
    # the next day it fails again: that is news, once
    tomorrow = D + timedelta(days=1)
    write_forecasts(tmp_path, tomorrow, claude_v1=FAILED)
    moments = [at("01:17", tomorrow)] + [at(c, tomorrow) for c in RUNS]
    done = [health.sync_issue(health.check(m, tmp_path), m, gh) for m in moments]
    assert done == ["unchanged", "updated"] + ["unchanged"] * 8 and len(gh.emails) == 2
    # the day after everything works
    later = D + timedelta(days=2)
    write_forecasts(tmp_path, later)
    done = [health.sync_issue(health.check(at(c, later), tmp_path), at(c, later), gh) for c in RUNS]
    assert done == ["closed"] + ["healthy"] * 8 and len(gh.emails) == 3
    assert len(gh.issues) == 1


@pytest.mark.usefixtures("live_models")
def test_a_new_problem_on_an_open_issue_is_an_email(tmp_path) -> None:
    write_forecasts(tmp_path, claude_v1=FAILED)
    prices = raw_path(elpris.SOURCE, elpris.raw_key(date(2027, 1, 11), "SE4"), tmp_path)
    prices.unlink()
    gh = FakeGitHub()
    done = [health.sync_issue(health.check(at(c), tmp_path), at(c), gh) for c in RUNS]
    assert done == ["opened"] + ["unchanged"] * 5 + ["updated"] + ["unchanged"] * 2
    assert "claude_v1" in gh.emails[-1] and "SE4 still missing" in gh.emails[-1]


def test_only_what_the_health_check_posted_is_compared() -> None:
    gh = FakeGitHub()
    assert health.sync_issue(["x"], at("12:30"), gh) == "opened"
    gh.issues[0]["comments"].append({"body": "I have added credit.\n\n> Checked at 12:30"})
    assert health.sync_issue(["x"], at("14:18"), gh) == "unchanged"
    assert health.sync_issue(["y"], at("14:35"), gh) == "updated"
    assert health.sync_issue(["y"], at("17:35"), gh) == "unchanged"
    assert health.sync_issue(["x"], at("17:44"), gh) == "updated"  # back again: also a change


def test_a_link_to_another_run_is_not_a_new_problem() -> None:
    """The report build's problem holds the link to its run, and it runs after every score run."""
    gh = FakeGitHub()
    text = "The report was not built. Run: https://github.com/o/r/actions/runs/{}"
    done = [health.sync_issue([text.format(n)], at("12:40"), gh, "Report") for n in (51, 52, 530)]
    assert done == ["opened", "unchanged", "unchanged"] and "runs/51" in gh.emails[0]


def test_an_issue_that_cannot_be_read_gets_a_comment() -> None:
    gh = FakeGitHub()
    health.sync_issue(["x"], at("12:30"), gh)
    gh.down = {"issue view"}
    assert health.sync_issue(["x"], at("14:18"), gh) == "updated"


@pytest.mark.parametrize("command", ["issue list", "issue close"])
def test_github_being_down_fails_the_job_only_when_there_is_something_to_say(command) -> None:
    gh = FakeGitHub()
    health.sync_issue(["x"], at("12:30"), gh)
    gh.down = {command}
    assert health.sync_issue([], at("14:18"), gh) == "unknown"
    gh.down = {"issue list", "issue comment"}
    with pytest.raises(RuntimeError, match="HTTP 502"):
        health.sync_issue(["y"], at("14:35"), gh)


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


REMINDERS = {  # the days on which each one opens, and what its text must hold
    date(2027, 1, 2): "`/checkpoint 30`",
    date(2027, 3, 3): "`/checkpoint 90`",
    date(2027, 6, 1): "`/checkpoint 180`",
    date(2027, 8, 1): "/blob/main/docs/when-a-model-ends.md",
    date(2027, 11, 1): "ops/dispatch-worker/README.md",
    date(2027, 12, 3): "`/checkpoint 365`",
}


def test_reminders_open_once_from_their_date() -> None:
    gh = FakeGitHub()
    opened = {}
    for i in range(400):
        day = date(2026, 12, 25) + timedelta(days=i)
        for clock in ("12:30", "21:14"):
            for title in health.sync_reminders(at(clock, day), gh):
                assert title not in opened
                opened[title] = day
        for issue in gh.issues:
            issue["open"] = False  # dealt with: a closed one never opens again
    assert list(opened.values()) == list(REMINDERS)
    for text, email in zip(REMINDERS.values(), gh.emails, strict=True):
        assert text in email


def test_a_missed_reminder_opens_at_the_next_run() -> None:
    gh = FakeGitHub()
    gh.down = {"issue list"}
    assert health.sync_reminders(at("12:30", date(2027, 1, 2)), gh) == []
    gh.down = set()
    assert len(health.sync_reminders(at("14:18", date(2027, 1, 2)), gh)) == 1


def test_checkpoint_reminders_come_on_the_day_the_checkpoint_is_scored() -> None:
    launch = eval_phase.launch_day()
    days = [
        eval_phase.DESCRIPTIVE_DAY,
        eval_phase.INTERIM_DAY,
        eval_phase.PRIMARY_COMMON_DAYS,  # the primary analysis, if no day is missed
        eval_phase.FINAL_DAY,
    ]
    by_date = {r["from"]: r["body"] for r in settings()["reminders"]}
    for n in days:
        delivery_day = launch + timedelta(days=n - 1)
        body = by_date[delivery_day - timedelta(days=1)]  # its prices come out the day before
        assert f"`/checkpoint {n}`" in body
        assert f"{delivery_day.day} {delivery_day:%B} {delivery_day.year}" in body
    primary = by_date[date(2027, 6, 1)]
    dashboard = "https://emildavidzzon.github.io/sweden-power-forecast/"
    assert primary.index(dashboard) < primary.index("/checkpoint 180")  # check it first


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
