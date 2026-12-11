"""The prepared backup trigger (ops/dispatch-worker/) agrees with the pipeline's timing and gate."""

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
    return [(int(hour), int(minute)) for hour in hours.split(",")]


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


def test_every_planned_forecast_run_is_after_the_earliest_issue_time() -> None:
    earliest = tuple(map(int, settings()["schedule"]["earliest_issue_utc"].split(":")))
    worker = [cron for cron, name in schedule().items() if name == "forecast.yml"]
    for cron in [*settings()["schedule"]["forecast"], *worker]:
        assert all(t >= earliest for t in times(cron)), cron
    assert earliest >= (6, 0)  # D's 00 UTC weather run counts as public from 06:00


def test_each_triggers_last_morning_attempt_is_the_final_one() -> None:
    hour, minute = map(int, settings()["schedule"]["final_attempt_from_utc"].split(":"))
    final = (hour, minute)
    github = sorted(t for cron in settings()["schedule"]["forecast"] for t in times(cron))
    worker = sorted(
        t for cron, name in schedule().items() if name == "forecast.yml" for t in times(cron)
    )
    for attempts in (github, worker):
        assert attempts[-1] >= final and all(t < final for t in attempts[:-1])
