"""Dashboard data build and static-site integrity."""

import dataclasses
import json
import re
import shutil
import subprocess
from datetime import UTC, date, datetime

import pytest

from spf.config import REPO_ROOT
from spf.models import registry
from spf.pipeline import score
from spf.site import build

from .conftest import Offline
from .test_forecast_pipeline import dry_run

SITE = REPO_ROOT / "site"


@pytest.mark.usefixtures("small_gbm")
def test_site_data_from_a_dry_run(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    target = date(2026, 12, 2)
    dry_run(data_root, out, target, monkeypatch)
    score.run_score(
        Offline(),
        datetime(2026, 12, 5, tzinfo=UTC),
        target,
        dry_run=True,
        root=data_root,
        out_root=out,
    )
    site_dir = tmp_path / "site"
    sizes = build.build_site_data(out, site_dir, dry_run=True)
    assert sum(sizes.values()) < 1_000_000
    data = {name: json.loads((site_dir / "data" / name).read_text()) for name in sizes}
    latest = data["latest.json"]
    assert latest["target_date"] == "2026-12-02"
    assert len(latest["hours"]) == 24
    assert latest["models"]["naive_d7"]["status"] == "ok"
    assert len(latest["truth"]["SE3"]) == 24
    assert data["status.json"]["dry_run"] is True
    board = data["leaderboard.json"]
    assert board["n_days"] == 1 and board["phase"] == "start" and "Too early" in board["phase_note"]
    assert "tests" not in board
    assert set(data["timeseries.json"]["daily_average_price"]) == {"SE1", "SE2", "SE3", "SE4"}


def test_every_model_has_a_style() -> None:
    ids = {e.model_id for e in registry.load_registry()}
    assert ids <= set(build.MODEL_STYLE)
    assert build.MODEL_STYLE["claude_v1"]["color"] == "#a26f0c"  # Emil.ai's Sonnet colour
    styled = [m["id"] for m in build.registry_data()]
    assert styled[0] == "claude_v1"


def test_local_assets_referenced_by_the_page_exist() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="(assets/[^"]+)"', html)
    assert refs
    for ref in refs:
        assert (SITE / ref).exists(), ref
    css = (SITE / "assets" / "style.css").read_text(encoding="utf-8")
    for font in re.findall(r"url\((fonts/[^)]+)\)", css):
        assert (SITE / "assets" / font).exists(), font


def test_site_assets_stay_small() -> None:
    total = sum(p.stat().st_size for p in (SITE / "assets").rglob("*") if p.is_file())
    assert total < 600_000  # page assets; the data files are budgeted separately


def test_prelaunch_placeholder(monkeypatch) -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "Launching soon: a live forecasting experiment on Swedish electricity prices." in html
    assert '<main class="live-only">' in html
    unlaunched = [dataclasses.replace(e, effective_from=None) for e in registry.load_registry()]
    monkeypatch.setattr(registry, "load_registry", lambda *args, **kwargs: unlaunched)
    status = build.status_data(REPO_ROOT, dry_run=False, now=datetime(2026, 12, 2, tzinfo=UTC))
    assert status["launch_date"] is None  # before launch the page shows the placeholder


def test_day_number_starts_on_the_first_official_delivery_day(tmp_path, monkeypatch) -> None:
    launch = date(2026, 12, 10)
    entries = [dataclasses.replace(e, effective_from=launch) for e in registry.load_registry()]
    monkeypatch.setattr(registry, "load_registry", lambda *args, **kwargs: entries)

    def status_at(moment: datetime) -> dict:
        return build.status_data(tmp_path, dry_run=False, now=moment)

    before = status_at(datetime(2026, 12, 9, 7, 0, tzinfo=UTC))  # launch morning: T0's forecast
    assert before["launch_date"] == launch and before["day_number"] is None
    assert status_at(datetime(2026, 12, 10, 7, 0, tzinfo=UTC))["day_number"] == 1
    # 23:30 UTC on 10 December is already 11 December in Stockholm
    assert status_at(datetime(2026, 12, 10, 23, 30, tzinfo=UTC))["day_number"] == 2


def test_a_day_without_an_ok_forecast_on_time_is_a_missed_day(tmp_path, monkeypatch) -> None:
    launch = date(2027, 1, 1)
    entries = [dataclasses.replace(e, effective_from=launch) for e in registry.load_registry()]
    monkeypatch.setattr(registry, "load_registry", lambda *args, **kwargs: entries)
    files = {  # delivery day in January: (status, on_time) of its forecasts
        1: [("ok", True), ("failed", True)],
        2: [("failed", True), ("missing_source", True)],  # what the last attempt writes
        3: [("ok", False), ("failed", True)],
        4: [],
        5: [("ok", True)],
    }
    for day, forecasts in files.items():
        folder = tmp_path / "forecasts" / f"2027-01-{day:02}"
        folder.mkdir(parents=True)
        for i, (status, on_time) in enumerate(forecasts):
            document = {"model_id": f"m{i}", "target_date": folder.name}
            document |= {"status": status, "on_time": on_time}
            (folder / f"m{i}.json").write_text(json.dumps(document))
    now = datetime(2027, 1, 5, 12, 30, tzinfo=UTC)
    status = build.status_data(tmp_path, dry_run=False, now=now)
    assert status["missed_days"] == ["2027-01-02", "2027-01-03", "2027-01-04"]


# Runs app.js's main() in node against a do-nothing DOM. `status` is defined globally
# as "" the way browsers define window.status, which hid the launched dashboard.
PRELAUNCH_PROBE = """
process.on("unhandledRejection", () => {});
const added = [];
const stub = () => new Proxy(function () {}, {
  get: (target, key) => (key === "then" ? undefined : key === Symbol.toPrimitive ? () => "" : stub()),
  apply: () => stub(),
  set: () => true,
});
globalThis.document = new Proxy({}, {
  get: (target, key) => (key === "body"
    ? { classList: { add: (name) => added.push(name) } }
    : stub()),
});
globalThis.status = "";
const files = JSON.parse(process.argv[2]);
globalThis.fetch = async (url) => ({ ok: true, json: async () => files[url.slice(5, -5)] ?? {} });
require(process.argv[1]);
setTimeout(() => console.log(JSON.stringify(added.includes("prelaunch"))), 50);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
@pytest.mark.parametrize(
    ("status", "prelaunch"),
    [
        ({"launch_date": "2026-12-05", "day_number": None, "dry_run": False}, False),
        ({"launch_date": None, "dry_run": True}, False),
        ({"launch_date": None, "dry_run": False}, True),
    ],
)
def test_page_shows_prelaunch_only_before_launch(status: dict, prelaunch: bool) -> None:
    files = json.dumps({"registry": [], "status": status})
    app = str(SITE / "assets" / "app.js")
    result = subprocess.run(
        ["node", "-e", PRELAUNCH_PROBE, app, files],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert json.loads(result.stdout.strip().splitlines()[-1]) is prelaunch
