"""The report can never stop the forecasts, the scores or the dashboard."""

import re

import pytest
import yaml

from spf.config import REPO_ROOT

WORKFLOWS = REPO_ROOT / ".github" / "workflows"
LIVE = ("forecast.yml", "score.yml", "site.yml")


def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", LIVE)
def test_live_workflows_never_build_the_report(name) -> None:
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    assert not re.search(r"texlive|pdflatex|--group|spf report", text)
    assert "report.yml" not in str(load(name))  # comments may name it


def test_the_forecast_and_score_jobs_do_not_mention_the_report() -> None:
    for name in ("forecast.yml", "score.yml"):
        assert "report.pdf" not in (WORKFLOWS / name).read_text(encoding="utf-8")


def test_report_steps_cannot_fail_the_dashboard() -> None:
    steps = load("site.yml")["jobs"]["build"]["steps"]
    names = [step.get("name", "") for step in steps]
    ours = [step for step in steps if step.get("name", "").startswith("Report")]
    assert len(ours) == 2
    for step in ours:
        assert step["continue-on-error"] is True and step["timeout-minutes"] <= 3
    assert names.index("Build site data") < names.index("Report from the cache")
    for step in steps:
        if step not in ours:
            assert "report/out" not in str(step)


def test_callers_grant_what_the_dashboard_needs() -> None:
    """A called workflow that asks for more than its caller has does not start at all."""
    needed: dict[str, str] = {}
    for job in load("site.yml")["jobs"].values():
        needed |= job["permissions"]
    assert needed == {"contents": "read", "pages": "write", "id-token": "write"}
    for name in ("forecast.yml", "score.yml", "report.yml"):
        assert load(name)["jobs"]["site"]["permissions"] == needed, name


def test_the_report_workflow_can_change_nothing() -> None:
    report = load("report.yml")
    assert report["permissions"] == {}
    for name, job in report["jobs"].items():
        granted = {k for k, v in job["permissions"].items() if v == "write"}
        assert granted == {"site": {"pages", "id-token"}, "issue": {"issues"}}.get(name, set())
    assert report["concurrency"]["group"].startswith("report-")
    text = (WORKFLOWS / "report.yml").read_text(encoding="utf-8")
    assert "git push" not in text and "secrets." not in text


def test_a_pull_request_publishes_nothing() -> None:
    report = load("report.yml")
    save = next(s for s in report["jobs"]["build"]["steps"] if s.get("id") == "save")
    assert "env.PUBLISH == 'true'" in save["if"]
    assert report["jobs"]["site"]["if"] == "needs.build.outputs.built == 'true'"
    assert "github.event_name != 'pull_request'" in report["env"]["PUBLISH"]
    assert "github.ref == 'refs/heads/main'" in report["env"]["PUBLISH"]


def test_a_hung_latex_install_is_stopped_and_tried_again() -> None:
    build = load("report.yml")["jobs"]["build"]
    script = next(s for s in build["steps"] if s.get("name") == "Install LaTeX")["run"]
    attempts = re.search(r"for attempt in ([\d ]+);", script)[1].split()
    minutes = int(re.search(r"RuntimeMaxSec=(\d+)min", script)[1])
    assert (len(attempts), minutes) == (3, 5)
    assert "systemd-run" in script  # stops everything the attempt started, dpkg included
    assert len(attempts) * minutes <= build["timeout-minutes"] - 10  # time left to build


def test_a_job_stopped_by_its_timeout_opens_an_issue() -> None:
    """GitHub ends such a job as "cancelled". Taken for healthy, it would close an open issue."""
    report = load("report.yml")["jobs"]["issue"]
    failed = report["steps"][-1]["env"]["FAILED"]
    assert report["needs"] == ["build", "site"]
    assert "contains(needs.*.result, 'failure')" in failed
    assert "contains(needs.*.result, 'cancelled')" in failed

    audit = load("audit.yml")["jobs"]["issue"]
    assert audit["needs"] == "audit"
    assert audit["if"].startswith("${{ !cancelled()")  # not when a person cancels the run
    assert '["failure", "cancelled"]' in audit["if"]
    assert "spf audit --problem" in audit["steps"][-1]["run"]
