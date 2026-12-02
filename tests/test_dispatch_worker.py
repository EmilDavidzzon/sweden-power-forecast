"""The prepared backup trigger (ops/dispatch-worker/) agrees with the pipeline's timing and gate."""

import json
import re

import yaml

from spf.config import REPO_ROOT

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
