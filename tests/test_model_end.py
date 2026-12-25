"""Ending a model with ``last_delivery_day`` (docs/when-a-model-ends.md)."""

import json
import re
import shutil
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from spf import health
from spf.audit import checks
from spf.config import REPO_ROOT
from spf.eval import phase, reports
from spf.models import registry
from spf.models.claude import ClaudeForecaster
from spf.pipeline import forecast, score
from spf.report import simulate
from spf.site import build as site_build

from .conftest import Offline
from .test_claude import reply_json, response
from .test_github_actions import fake_gh
from .test_score_verify_health import LAUNCH, NO_FORECASTS, simulated_scores, summary_after

T = date(2026, 12, 2)  # the delivery day of the recorded data, forecast on 1 December
MORNING = datetime(2026, 12, 1, 6, 50, tzinfo=UTC)
LAST_ATTEMPT = MORNING.replace(hour=8, minute=50)
AFTERNOON = datetime(2026, 12, 1, 14, 18, tzinfo=UTC)
CLAUDE = "claude_v1"
# without the last days the real registry may hold one day, so that these tests keep working
ENTRIES = [replace(e, last_delivery_day=None) for e in registry.load_registry()]


def set_registry(monkeypatch, last: date | None, launch: date = LAUNCH) -> None:
    """The real registry, launched on ``launch``, with ``last`` as Claude's last delivery day."""
    entries = [
        replace(e, effective_from=launch, last_delivery_day=last if e.model_id == CLAUDE else None)
        for e in ENTRIES
    ]
    monkeypatch.setattr(registry, "load_registry", lambda *args, **kwargs: entries)


# --- The registry field ---


def test_a_model_is_live_up_to_and_including_its_last_day() -> None:
    claude = next(e for e in ENTRIES if e.model_id == CLAUDE)
    assert claude.is_live(date(2030, 1, 1))
    ended = replace(claude, last_delivery_day=date(2027, 9, 28))
    assert ended.is_live(date(2027, 9, 28)) and not ended.has_ended(date(2027, 9, 28))
    assert not ended.is_live(date(2027, 9, 29)) and ended.has_ended(date(2027, 9, 29))
    assert ended.is_live(ended.effective_from)  # past days keep their answer
    assert not ended.is_live(ended.effective_from - timedelta(days=1))


def problems_with(root, line: str) -> list[str]:
    """What ``spf verify`` says when ``line`` is added under claude_v1 in the registry."""
    text = (REPO_ROOT / "models" / "registry.yaml").read_text(encoding="utf-8")
    text = re.sub(r" +last_delivery_day: .*\n", "", text)
    text, n = re.subn(
        r"(  claude_v1:\n(?:    .*\n)*?    effective_from: .*\n)", rf"\1{line}\n", text
    )
    assert n == 1
    for folder in ("config", "prompts"):
        shutil.copytree(REPO_ROOT / folder, root / folder, dirs_exist_ok=True)
    (root / "models").mkdir(exist_ok=True)
    (root / "models" / "registry.yaml").write_text(text, encoding="utf-8")
    return registry.check_registry(root)


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        ('    last_delivery_day: "2027-09-28"', "is not a date"),
        ("    last_delivery_day: 2027-9-28", "is not a date"),
        ("    last_delivery_day: 2027-09-28 12:00:00", "is not a date"),
        ("    last_delivery_day: 2026-12-04", "is before effective_from"),
        ("    last_delivery_dag: 2027-09-28", "unknown field 'last_delivery_dag'"),
    ],
)
def test_a_mistake_in_the_registry_is_named(tmp_path, line, problem) -> None:
    (found,) = problems_with(tmp_path, line)
    assert found.startswith(f"{CLAUDE}: ") and problem in found


def test_the_line_in_the_guide_works(tmp_path) -> None:
    guide = (REPO_ROOT / "docs" / "when-a-model-ends.md").read_text(encoding="utf-8")
    (line,) = re.findall(r"^ *(last_delivery_day: \S+)$", guide, re.M)
    assert problems_with(tmp_path, f"    {line}") == []
    entries = registry.load_registry(tmp_path / "models" / "registry.yaml")
    assert {e.model_id for e in entries if e.last_delivery_day} == {CLAUDE}


# --- Forecasts, health and scores around the last day ---


@pytest.fixture
def claude_calls(monkeypatch) -> list[dict]:
    """Every request that would have gone to the Claude API; answered without a network."""
    calls: list[dict] = []

    def create(**kwargs):
        calls.append(kwargs)
        return response(reply_json(T))

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(ClaudeForecaster, "_client", lambda self: client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    monkeypatch.delenv("CLAUDE_MAX_MONTHLY_USD", raising=False)
    monkeypatch.delenv("ENTSOE_API_TOKEN", raising=False)
    return calls


def live_morning(data_root, out, now) -> forecast.ForecastRun:
    """A live run (no dry run), with files that link a GitHub Actions run."""
    return forecast.run_forecast(
        Offline(), now, root=data_root, out_root=out, history_start=date(2026, 10, 23)
    )


def in_actions(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", "EmilDavidzzon/sweden-power-forecast")
    monkeypatch.setenv("GITHUB_RUN_ID", "47054850085")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")


def scores_of(data_root, out) -> dict:
    gh = fake_gh("2026-12-01T06:55:00Z")
    run = score.run_score(Offline(), AFTERNOON, root=data_root, out_root=out, gh=gh)
    assert run.scored == [T]
    return json.loads((out / "scores" / "daily" / f"{T}.json").read_text())["models"]


@pytest.mark.usefixtures("small_gbm")
def test_the_last_day_is_forecast_and_scored(
    data_root, tmp_path, monkeypatch, claude_calls
) -> None:
    out = tmp_path / "out"
    in_actions(monkeypatch)
    set_registry(monkeypatch, last=T, launch=T)
    assert live_morning(data_root, out, MORNING).statuses[CLAUDE] == "ok"
    assert len(claude_calls) == 1
    # even if the end is entered too early by mistake, before the score run
    set_registry(monkeypatch, last=T - timedelta(days=1), launch=T - timedelta(days=9))
    claude = scores_of(data_root, out)[CLAUDE]
    assert claude["scored"] and claude["reason"] is None


@pytest.mark.usefixtures("small_gbm")
def test_the_day_after_makes_no_call_no_file_and_no_alarm(
    data_root, tmp_path, monkeypatch, claude_calls
) -> None:
    out = tmp_path / "out"
    in_actions(monkeypatch)
    set_registry(monkeypatch, last=T - timedelta(days=1), launch=T - timedelta(days=9))
    for now in (MORNING, LAST_ATTEMPT):
        assert CLAUDE not in live_morning(data_root, out, now).statuses
    assert claude_calls == [] and not list(out.rglob("claude*"))
    problems = health.check(AFTERNOON, out)
    assert not [p for p in problems if CLAUDE in p]
    models = scores_of(data_root, out)
    assert CLAUDE not in models and models["gbm_v1"]["scored"]


@pytest.mark.usefixtures("small_gbm")
def test_the_audit_reads_the_log_of_the_attempt_that_worked(
    data_root, tmp_path, monkeypatch, claude_calls
) -> None:
    """The API fails at 06:50 and answers at 07:50: two logs, and the first has no answer."""
    out = tmp_path / "out"
    set_registry(monkeypatch, last=None, launch=T)
    works = ClaudeForecaster._client
    monkeypatch.setattr(ClaudeForecaster, "_client", lambda self: SimpleNamespace(messages=None))
    assert live_morning(data_root, out, MORNING).statuses[CLAUDE] == "failed"
    monkeypatch.setattr(ClaudeForecaster, "_client", works)
    assert live_morning(data_root, out, MORNING.replace(hour=7)).statuses[CLAUDE] == "ok"
    document = json.loads((out / "forecasts" / str(T) / f"{CLAUDE}.json").read_text())
    assert len(list((out / "logs" / "claude").glob("*.json"))) == 2
    assert len(checks.claude_log(out, document)["attempts"]) == len(claude_calls) == 1
    assert checks.claude_log(out, document | {"issued_at_utc": "another run"}) is None


# --- The record after the end ---


@pytest.fixture
def ended_record(tmp_path, monkeypatch):
    """25 made-up delivery days; Claude's last is day 20 and it had failed on day 18."""
    last = phase.launch_day() + timedelta(days=19)
    monkeypatch.setattr(simulate, "CLAUDE_ENDS", 20)
    set_registry(monkeypatch, last)
    return simulate.write_record(tmp_path, 25), last


def test_the_audit_expects_no_file_after_the_last_day(ended_record, monkeypatch) -> None:
    root, last = ended_record
    missing_day = LAUNCH + timedelta(days=simulate.MISSING_DAY - 1)
    missing = checks.completeness(root)
    assert missing.detail.startswith(f"{missing_day} naive_d7: no file")
    monkeypatch.setattr(
        checks, "_result", lambda area, name, problems, fine, **kw: (problems, fine)
    )
    problems, fine = checks.completeness(root)
    failed_day = LAUNCH + timedelta(days=simulate.FAILED_CLAUDE_DAY - 1)
    assert [p for p in problems if CLAUDE in p] == [
        f"{missing_day} {CLAUDE}: no file",
        f"{failed_day} {CLAUDE}: failed, late or not ok",
    ]
    assert fine.endswith(f"7 models each, {CLAUDE} until {last}")
    # retired without warning: the last working day was day 17, the failure stays listed
    set_registry(monkeypatch, LAUNCH + timedelta(days=16))
    assert f"{failed_day} {CLAUDE}: failed, late or not ok" in checks.completeness(root)[0]
    set_registry(monkeypatch, None)  # without a last day every later day is missing
    assert f"{last + timedelta(days=1)} {CLAUDE}: no file" in checks.completeness(root)[0]


def test_reports_keep_the_results_and_name_the_end(ended_record) -> None:
    root, last = ended_record
    scores, forecasts = root / "scores", root / "forecasts"
    month = reports.monthly_report("2026-12", scores, forecasts)
    assert f"| `{CLAUDE}` | SE3 |" in month
    assert f"- {last + timedelta(days=1)} `{CLAUDE}`" not in month  # ended, not missing
    assert f"`{CLAUDE}`: status failed" in month
    assert f"- `{CLAUDE}` has ended: {last} was its last delivery day" in month
    summary = score.build_summary(scores, forecasts, last + timedelta(days=5))
    board = reports.leaderboard_markdown(summary)
    assert re.search(rf"\| `{CLAUDE}` \|.*\| 18 \|", board)  # 20 days, one missed, one failed
    assert f"`{CLAUDE}` has ended: {last}" in board
    (root / "scores" / "summary.json").write_text(json.dumps(summary))
    shown = site_build.leaderboard_data(root)["since_launch"]
    assert [r["n"] for r in shown if r["model_id"] == CLAUDE and r["zone"] == "all"] == [18]
    assert site_build.timeseries_data(root)["rolling_mae"][CLAUDE][-1][0] == str(last)


def test_nothing_says_ended_while_every_model_runs(tmp_path) -> None:
    simulated_scores(tmp_path, 27)
    text = reports.leaderboard_markdown(summary_after(tmp_path, 27))
    assert "ended" not in text + reports.monthly_report("2026-12", tmp_path, NO_FORECASTS)


def test_h5_uses_the_days_claude_was_scored(tmp_path, monkeypatch) -> None:
    """Amendment 7, on made-up scores: a last day in September, then the final analysis."""
    last = date(2027, 9, 28)
    set_registry(monkeypatch, last)
    simulated_scores(tmp_path, 366)
    for path in (tmp_path / "daily").glob("*.json"):
        if path.stem > str(last):
            document = json.loads(path.read_text())
            del document["models"][CLAUDE]
            path.write_text(json.dumps(document))
    n = {
        r["checkpoint"]: {h["id"]: h["n"] for h in r["hypotheses"]}
        for r in summary_after(tmp_path, 366)["tests"]
    }
    assert n["primary"]["H5"] == n["primary"]["H1"] == 180
    assert n["final"]["H5"] == phase.day_number(last, LAUNCH) == 298
    assert n["final"]["H1"] == 365


@pytest.mark.usefixtures("small_gbm")
def test_a_dry_run_after_the_last_day_does_not_call_the_model(
    data_root, tmp_path, monkeypatch, claude_calls
) -> None:
    set_registry(monkeypatch, last=T - timedelta(days=1))
    run = forecast.run_forecast(
        Offline(),
        MORNING,
        dry_run=True,
        root=data_root,
        out_root=tmp_path / "out",
        history_start=date(2026, 10, 23),
    )
    assert CLAUDE not in run.statuses and len(run.statuses) == 6
    assert claude_calls == []
