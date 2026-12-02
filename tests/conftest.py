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
