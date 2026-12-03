import json
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(relative_path: str) -> Any:
    """A real API response body recorded during development (see DATA_SOURCES.md)."""
    return json.loads((FIXTURES / relative_path).read_text(encoding="utf-8"))


@pytest.fixture
def fixture_body():
    return load_fixture


class Offline:
    """No network: every source answers 404, so only recorded data is used."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        self.urls.append(url)
        return httpx.Response(404, text="offline", request=httpx.Request("GET", url))


@pytest.fixture(autouse=True)
def no_github_actions_run(monkeypatch) -> None:
    """Tests behave the same on GitHub Actions as locally: no run to link, no trigger."""
    for name in (
        "GITHUB_RUN_ID",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_EVENT_NAME",
        "GITHUB_ACTOR",
        "SPF_TRIGGER_SOURCE",
        "SPF_TRIGGER_SLOT",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def data_root(tmp_path) -> Path:
    """A copy of the recorded raw data for end-to-end dry runs."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURES / "e2e", root)
    return root


@pytest.fixture
def small_gbm(monkeypatch):
    """End-to-end tests check the plumbing, not accuracy: keep LightGBM tiny and single-threaded."""
    from spf.models import gbm

    original = gbm.fit_predict

    def fast(config, train, predict, weights=None):
        params = config["params"] | {"n_estimators": 20, "num_threads": 1}
        return original(config | {"params": params}, train, predict, weights)

    monkeypatch.setattr(gbm, "fit_predict", fast)
