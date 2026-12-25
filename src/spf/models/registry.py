"""The model registry (``models/registry.yaml``) and the frozen recipe configs.

Hard rule 4: a version's recipe never changes after ``effective_from``. The
registry stores the SHA-256 of each config file, and ``check_registry`` reports
any file that no longer matches, so CI catches a silent recipe change.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from spf.config import REPO_ROOT, settings
from spf.models.base import Model
from spf.models.claude import ClaudeForecaster
from spf.models.external import ExternalReference
from spf.models.gbm import QuantileGbm
from spf.models.lear import Lear
from spf.models.naive import NaiveD7, NaiveSimilarDay

REGISTRY_PATH = REPO_ROOT / "models" / "registry.yaml"
STATUSES = {"active", "retired", "disabled"}  # disabled: built, but not forecasting
MODEL_CLASSES: dict[str, type[Model]] = {
    "naive_d7": NaiveD7,
    "naive_similar_day": NaiveSimilarDay,
    "lear": Lear,
    "gbm": QuantileGbm,
}


@dataclass(frozen=True)
class RegistryEntry:
    model_id: str
    family: str
    version: int
    status: str
    effective_from: date | None  # set at launch; scored only from this day
    config_path: str
    config_sha256: str
    description: str
    has_intervals: bool
    prompt_sha256: str | None = None  # LLM models: the frozen prompt file
    last_delivery_day: date | None = None  # docs/when-a-model-ends.md

    def config(self, root: Path = REPO_ROOT) -> dict[str, Any]:
        return yaml.safe_load((root / self.config_path).read_text(encoding="utf-8"))

    def has_started(self, target_day: date) -> bool:
        """Active and effective for this delivery day: a forecast on record for it counts."""
        return (
            self.status == "active"
            and self.effective_from is not None
            and target_day >= self.effective_from
        )

    def has_ended(self, target_day: date) -> bool:
        """Whether this delivery day is after the model's last one."""
        return self.last_delivery_day is not None and target_day > self.last_delivery_day

    def is_live(self, target_day: date) -> bool:
        """Whether the model forecasts this delivery day: started and not ended.

        Ending a model never changes the answer for its earlier days.
        """
        return self.has_started(target_day) and not self.has_ended(target_day)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_registry(path: Path = REGISTRY_PATH) -> list[RegistryEntry]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        RegistryEntry(
            model_id=model_id,
            family=item["family"],
            version=int(item["version"]),
            status=item["status"],
            effective_from=item.get("effective_from"),
            config_path=item["config_path"],
            config_sha256=item["config_sha256"],
            description=item["description"],
            has_intervals=bool(item["has_intervals"]),
            prompt_sha256=item.get("prompt_sha256"),
            last_delivery_day=item.get("last_delivery_day"),
        )
        for model_id, item in raw["models"].items()
    ]


def _last_day_problem(entry: RegistryEntry) -> str | None:
    """Why ``last_delivery_day`` is not usable; None if it is, or if it is not set."""
    last = entry.last_delivery_day
    if last is None:
        return None
    if type(last) is not date:  # a quoted date is text, and a date with a clock time a datetime
        return f"last_delivery_day {last!r} is not a date like 2027-09-28 (no quotes, no time)"
    if entry.effective_from is None or last < entry.effective_from:
        return f"last_delivery_day {last} is before effective_from {entry.effective_from}"
    return None


def check_registry(root: Path = REPO_ROOT) -> list[str]:
    """Every problem with the registry: unknown field or status, bad last day, hash mismatch."""
    problems = []
    path = root / "models" / "registry.yaml"
    known = {field.name for field in fields(RegistryEntry)} - {"model_id"}
    for model_id, item in yaml.safe_load(path.read_text(encoding="utf-8"))["models"].items():
        problems += [f"{model_id}: unknown field {name!r}" for name in item if name not in known]
    for entry in load_registry(path):
        if entry.status not in STATUSES:
            problems.append(f"{entry.model_id}: unknown status {entry.status!r}")
        if problem := _last_day_problem(entry):
            problems.append(f"{entry.model_id}: {problem}")
        path = root / entry.config_path
        if not path.exists():
            problems.append(f"{entry.model_id}: config {entry.config_path} is missing")
            continue
        actual = file_sha256(path)
        if actual != entry.config_sha256:
            problems.append(
                f"{entry.model_id}: {entry.config_path} has sha256 {actual}, "
                f"registry says {entry.config_sha256}"
            )
        config = entry.config(root)
        if config.get("model_id") != entry.model_id:
            problems.append(f"{entry.model_id}: config names a different model_id")
        if "prompt_path" in config:
            prompt = file_sha256(root / config["prompt_path"])
            if prompt != config.get("prompt_sha256") or prompt != entry.prompt_sha256:
                problems.append(f"{entry.model_id}: {config['prompt_path']} has sha256 {prompt}")
    return problems


def build_model(
    entry: RegistryEntry,
    root: Path = REPO_ROOT,
    data_root: Path | None = None,
    dry_run: bool = False,
) -> Model:
    """Instantiate a model from its registry entry and config.

    The ensemble is not built here: it combines other models' outputs.
    """
    config = entry.config(root)
    if config["kind"] == "claude":
        spend_path = (data_root or root) / settings()["paths"]["claude_spend"]
        return ClaudeForecaster(entry.model_id, config, spend_path, dry_run=dry_run)
    if config["kind"] == "external":
        return ExternalReference(entry.model_id, config, data_root or root)
    return MODEL_CLASSES[config["kind"]](entry.model_id, config)
