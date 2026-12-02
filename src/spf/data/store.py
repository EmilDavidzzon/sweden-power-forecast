"""Immutable storage of raw API responses under ``data/raw/``.

Every response is kept as gzip-compressed JSON inside a small envelope that
records where and when it was fetched. Raw files are written once and never
overwritten; ``data/processed/`` is always rebuilt from them.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spf.config import REPO_ROOT, settings


@dataclass(frozen=True)
class RawResponse:
    """One raw API response plus its provenance."""

    source: str
    url: str  # never contains secrets
    fetched_at_utc: datetime
    status_code: int
    body: Any  # the parsed JSON body


def raw_path(source: str, key: str, root: Path = REPO_ROOT) -> Path:
    """Where the raw response for ``source`` and ``key`` lives."""
    return root / settings()["paths"]["raw"] / source / f"{key}.json.gz"


def save_raw(path: Path, response: RawResponse) -> None:
    """Write a raw response once. Raises ``FileExistsError`` if it already exists."""
    if path.exists():
        raise FileExistsError(f"raw responses are immutable: {path}")
    envelope = {
        "source": response.source,
        "url": response.url,
        "fetched_at_utc": response.fetched_at_utc.isoformat(),
        "status_code": response.status_code,
        "body": response.body,
    }
    data = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(gzip.compress(data.encode("utf-8"), mtime=0))  # mtime=0: reproducible bytes
    tmp.replace(path)


def load_raw(path: Path) -> RawResponse:
    """Read a raw response written by :func:`save_raw`."""
    envelope = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    return RawResponse(
        source=envelope["source"],
        url=envelope["url"],
        fetched_at_utc=datetime.fromisoformat(envelope["fetched_at_utc"]),
        status_code=envelope["status_code"],
        body=envelope["body"],
    )
