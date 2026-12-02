import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(relative_path: str) -> Any:
    """A real API response body recorded during development (see DATA_SOURCES.md)."""
    return json.loads((FIXTURES / relative_path).read_text(encoding="utf-8"))


@pytest.fixture
def fixture_body():
    return load_fixture
