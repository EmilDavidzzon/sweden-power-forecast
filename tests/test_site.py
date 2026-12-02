"""Dashboard data build and static-site integrity."""

import json
import re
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
    assert data["leaderboard.json"]["n_days"] == 1 and data["leaderboard.json"]["interim"] is True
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


def test_prelaunch_placeholder() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "Launching soon: a live forecasting experiment on Swedish electricity prices." in html
    assert '<main class="live-only">' in html
    status = build.status_data(REPO_ROOT, dry_run=False, now=datetime(2026, 12, 2, tzinfo=UTC))
    assert status["launch_date"] is None  # before launch the page shows the placeholder
