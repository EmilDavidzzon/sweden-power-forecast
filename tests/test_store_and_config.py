import subprocess
from datetime import UTC, datetime

import pytest

from spf.config import REPO_ROOT, locations, zones
from spf.data.store import RawResponse, load_raw, raw_path, save_raw


def make_response() -> RawResponse:
    return RawResponse(
        source="elprisetjustnu",
        url="https://example.test/prices.json",
        fetched_at_utc=datetime(2026, 12, 2, 9, 30, tzinfo=UTC),
        status_code=200,
        body=[{"EUR_per_kWh": 0.09906, "time_start": "2026-12-02T00:00:00+01:00"}],
    )


def test_raw_roundtrip(tmp_path) -> None:
    path = raw_path("elprisetjustnu", "2026/2026-12-02_SE3", root=tmp_path)
    save_raw(path, make_response())
    assert path.name == "2026-12-02_SE3.json.gz"
    assert load_raw(path) == make_response()


def test_raw_files_are_immutable(tmp_path) -> None:
    path = raw_path("elprisetjustnu", "x", root=tmp_path)
    save_raw(path, make_response())
    with pytest.raises(FileExistsError):
        save_raw(path, make_response())


def test_raw_bytes_are_reproducible(tmp_path) -> None:
    first = tmp_path / "a.json.gz"
    second = tmp_path / "b.json.gz"
    save_raw(first, make_response())
    save_raw(second, make_response())
    assert first.read_bytes() == second.read_bytes()


def test_config() -> None:
    assert zones() == ["SE1", "SE2", "SE3", "SE4"]
    locs = locations()
    assert len(locs) == 17
    assert len({loc.id for loc in locs}) == 17
    for zone in zones():  # every zone has a load location with a population weight
        load = [loc for loc in locs if loc.area == zone and "load" in loc.roles]
        assert load
        assert all(loc.population for loc in load)


def test_entsoe_raw_files_are_never_committed() -> None:
    """ENTSO-E day-ahead prices are not open for re-use (DATA_SOURCES.md): git must ignore them."""
    probe = "data/raw/entsoe/2026/2026-12-02_SE3.json.gz"
    result = subprocess.run(["git", "check-ignore", "-q", probe], cwd=REPO_ROOT)
    assert result.returncode == 0
