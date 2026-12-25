"""The Cloudflare Worker (ops/dispatch-worker/) and GitHub's own schedule start the jobs as planned."""

import json
import re

import yaml

from spf.config import REPO_ROOT, settings

WORKER = REPO_ROOT / "ops" / "dispatch-worker"


def worker_crons() -> list[str]:
    text = (WORKER / "wrangler.jsonc").read_text(encoding="utf-8")
    config = json.loads(re.sub(r"^\s*//.*$|\s//[^\"\n]*$", "", text, flags=re.M))
    return config["triggers"]["crons"]


def schedule() -> dict[str, str]:
    source = (WORKER / "src" / "index.js").read_text(encoding="utf-8")
    return dict(re.findall(r'"([0-9*, ]+)": "([a-z]+\.yml)"', source))


def times(cron: str) -> list[tuple[int, int]]:
    minute, hours, *_ = cron.split()
    every = range(24) if hours == "*" else hours.split(",")
    return [(int(hour), int(minute)) for hour in every]


def test_config_and_code_list_the_same_crons() -> None:
    assert sorted(worker_crons()) == sorted(schedule())
    assert sorted(schedule().values()) == ["forecast.yml", "score.yml"]
    assert len(worker_crons()) <= 5  # Cloudflare's free plan: 5 cron triggers per account


def test_dispatch_times_fit_the_market_day() -> None:
    for cron, workflow in schedule().items():
        for hour, minute in times(cron):
            if workflow == "forecast.yml":
                # after the 00 UTC weather run is public (06:00), before gate closure (10:00 in summer)
                assert (6, 0) <= (hour, minute) < (10, 0), cron
            else:
                assert (hour, minute) >= (12, 0), cron  # after the results, about 12:00 UTC


def test_live_runs_need_spf_live_whatever_starts_them() -> None:
    for name in ("forecast.yml", "score.yml"):
        workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name).read_text())
        job = workflow["jobs"][name.removesuffix(".yml")]
        assert job["if"] == (
            "vars.SPF_LIVE == 'true' || (github.event_name == 'workflow_dispatch' && inputs.dry_run)"
        )


def workflow(name: str) -> dict:
    loaded = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name).read_text())
    return loaded.get("on") or loaded[True]  # YAML 1.1 reads the key `on` as True


def test_workflows_declare_every_input_the_worker_sends() -> None:
    """GitHub rejects a dispatch with undeclared inputs (HTTP 422)."""
    source = (WORKER / "src" / "index.js").read_text(encoding="utf-8")
    body = re.search(r"inputs: \{([^}]*)\}", source).group(1)
    sent = {item.split(":")[0].strip() for item in body.split(",")}
    assert sent == {"dry_run", "source", "slot"}
    for name in ("forecast.yml", "score.yml"):
        assert sent <= set(workflow(name)["workflow_dispatch"]["inputs"]), name


def test_workflow_crons_match_the_settings() -> None:
    for job in ("forecast", "score"):
        crons = [item["cron"] for item in workflow(f"{job}.yml")["schedule"]]
        assert crons == settings()["schedule"][job]


def clock(name: str) -> tuple[int, ...]:
    return tuple(map(int, settings()["schedule"][name].split(":")))


def worker_attempts() -> list[tuple[int, int]]:
    crons = [cron for cron, name in schedule().items() if name == "forecast.yml"]
    return sorted(t for cron in crons for t in times(cron))


def test_the_workers_attempts_are_in_the_morning_and_the_last_one_is_final() -> None:
    attempts, final = worker_attempts(), clock("final_attempt_from_utc")
    assert clock("earliest_issue_utc") >= (6, 0)  # D's 00 UTC weather run is public from 06:00
    assert all(t >= clock("earliest_issue_utc") for t in attempts)
    assert attempts[-1] >= final and all(t < final for t in attempts[:-1])


def test_githubs_schedule_starts_a_forecast_run_every_hour() -> None:
    """Its runs start hours late, so only a run for every hour reaches the morning."""
    (cron,) = settings()["schedule"]["forecast"]
    runs = times(cron)
    assert len(runs) == 24 and cron.split()[2:] == ["*", "*", "*"]
    assert runs[0][1] not in (0, *(minute for _, minute in worker_attempts()))
    # on time, it would also work alone in summer, when the gate closes at 10:00 UTC
    morning = [t for t in runs if clock("earliest_issue_utc") <= t < (9, 45)]
    assert len(morning) >= 3 and morning[-1] >= clock("final_attempt_from_utc")


def test_a_waiting_run_is_never_cancelled() -> None:
    """GitHub's default lets a new run cancel the one waiting, which could be the Worker's."""
    for name in ("forecast.yml", "score.yml"):
        loaded = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name).read_text())
        assert loaded["concurrency"] == {
            "group": "pipeline",
            "cancel-in-progress": False,
            "queue": "max",
        }


def test_a_forecast_run_that_pushes_nothing_builds_no_dashboard_and_opens_no_issue() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "forecast.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    assert set(jobs) == {"forecast", "site"}
    assert jobs["site"]["if"] == "needs.forecast.outputs.pushed == 'true'"
    assert jobs["forecast"]["permissions"] == {"contents": "write"}  # no issues
    push = next(step for step in jobs["forecast"]["steps"] if step.get("id") == "push")["run"]
    nothing = push.index("if git diff --cached --quiet; then")
    assert push.index("pushed=false") > nothing and push.index("exit 0") < push.index("git commit")
