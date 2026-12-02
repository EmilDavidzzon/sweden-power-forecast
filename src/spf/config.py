"""Read the YAML configuration in ``config/``."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"


@dataclass(frozen=True)
class Location:
    """A weather site from ``config/locations.yaml``."""

    id: str
    name: str
    area: str  # bidding zone (SE1-SE4) or neighbour area (DE, DK1, NO1, FI)
    lat: float
    lon: float
    roles: tuple[str, ...]
    population: int | None = None


@cache
def settings() -> dict[str, Any]:
    """Pipeline settings from ``config/settings.yaml``."""
    return yaml.safe_load((CONFIG_DIR / "settings.yaml").read_text(encoding="utf-8"))


def zones() -> list[str]:
    """The four Swedish bidding zones, in order (SE1 to SE4)."""
    return list(settings()["zones"])


@cache
def locations() -> tuple[Location, ...]:
    """All weather locations, in the order they are requested from Open-Meteo."""
    raw = yaml.safe_load((CONFIG_DIR / "locations.yaml").read_text(encoding="utf-8"))
    return tuple(
        Location(
            id=item["id"],
            name=item["name"],
            area=item["area"],
            lat=float(item["lat"]),
            lon=float(item["lon"]),
            roles=tuple(item["roles"]),
            population=item.get("population"),
        )
        for item in raw["locations"]
    )
