"""Integrity checks: ``spf verify``, CI, and every pipeline job before it pushes.

- the ledger's hash chain and every forecast file's hash (``spf.ledger``);
- each forecast file's input snapshot still has the hash recorded in it;
- forecast and score files match their JSON schemas (``schemas/``);
- the model registry still matches the frozen configs and prompts;
- optionally, git history since a commit only *adds* files under ``forecasts/``
  (hard rule 1: an ``M``, ``D`` or rename fails).
"""

from __future__ import annotations

import json
import subprocess
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

from spf import ledger
from spf.config import REPO_ROOT, settings
from spf.models import registry

SCHEMAS = REPO_ROOT / "schemas"


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def schema_problems(root: Path) -> list[str]:
    """Forecast and score files that do not match their schema, or whose input snapshot changed."""
    paths = settings()["paths"]
    problems = []
    for path in sorted((root / paths["forecasts"]).rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        for error in _validator("forecast").iter_errors(document):
            problems.append(f"{path.relative_to(root)}: {error.message}")
        snapshot = document.get("inputs", {}).get("input_snapshot")
        if snapshot:
            snapshot_path = path.parent / snapshot
            expected = document["inputs"].get("input_snapshot_sha256")
            if not snapshot_path.exists() or ledger.file_sha256(snapshot_path) != expected:
                problems.append(f"{path.relative_to(root)}: input snapshot missing or modified")
    for path in sorted((root / paths["scores"] / "daily").glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        for error in _validator("score").iter_errors(document):
            problems.append(f"{path.relative_to(root)}: {error.message}")
    return problems


def immutability_problems(root: Path, since: str) -> list[str]:
    """Any change other than an added file under ``forecasts/`` since commit ``since``."""
    forecasts = settings()["paths"]["forecasts"]
    try:
        output = subprocess.run(
            [
                "git",
                "diff",
                "--name-status",
                "--no-renames",
                f"{since}..HEAD",
                "--",
                f"{forecasts}/",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"could not compare with {since}: {exc}"]
    problems = []
    for line in output.splitlines():
        status, _, path = line.partition("\t")
        if status != "A":
            problems.append(
                f"{path}: {status} (forecasts may only be added, never changed or deleted)"
            )
    return problems


def verify(root: Path = REPO_ROOT, since: str | None = None) -> list[str]:
    """Every integrity problem in the repository; empty means all checks pass."""
    paths = settings()["paths"]
    problems = ledger.verify(root / paths["ledger"], root, root / paths["forecasts"])
    problems += schema_problems(root)
    problems += registry.check_registry()
    if since:
        problems += immutability_problems(root, since)
    return problems
