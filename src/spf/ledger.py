"""The forecast ledger: a hash chain over every forecast file (SPEC.md 10.3).

Each row records a forecast file's SHA-256 and chains it to the previous row:
``chain_hash = sha256(prev_chain_hash + sha256 + path)``. Editing, deleting or
reordering any forecast file or ledger row breaks the chain, which
``spf verify`` and CI check.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

COLUMNS = (
    "target_date",
    "model_id",
    "path",
    "sha256",
    "issued_at_utc",
    "on_time",
    "prev_chain_hash",
    "chain_hash",
)
GENESIS = "0" * 64


@dataclass(frozen=True)
class LedgerRow:
    target_date: str
    model_id: str
    path: str  # relative to the repository root
    sha256: str
    issued_at_utc: str
    on_time: str  # "true" / "false"
    prev_chain_hash: str
    chain_hash: str


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def chain(prev_chain_hash: str, sha256: str, path: str) -> str:
    return hashlib.sha256((prev_chain_hash + sha256 + path).encode("utf-8")).hexdigest()


def read(ledger_path: Path) -> list[LedgerRow]:
    if not ledger_path.exists():
        return []
    with ledger_path.open(newline="", encoding="utf-8") as handle:
        return [LedgerRow(**row) for row in csv.DictReader(handle)]


def append(
    ledger_path: Path,
    root: Path,
    forecast_path: Path,
    target_date: str,
    model_id: str,
    issued_at_utc: str,
    on_time: bool,
) -> LedgerRow:
    """Add a forecast file to the end of the chain."""
    rows = read(ledger_path)
    previous = rows[-1].chain_hash if rows else GENESIS
    relative = forecast_path.relative_to(root).as_posix()
    digest = file_sha256(forecast_path)
    row = LedgerRow(
        target_date=target_date,
        model_id=model_id,
        path=relative,
        sha256=digest,
        issued_at_utc=issued_at_utc,
        on_time="true" if on_time else "false",
        prev_chain_hash=previous,
        chain_hash=chain(previous, digest, relative),
    )
    new_file = not ledger_path.exists()
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        writer.writerow(asdict(row))
    return row


def verify(ledger_path: Path, root: Path, forecasts_dir: Path) -> list[str]:
    """Every problem with the chain, the file hashes, or files missing from the ledger."""
    problems = []
    previous = GENESIS
    listed = set()
    for i, row in enumerate(read(ledger_path), start=1):
        listed.add(row.path)
        if row.prev_chain_hash != previous:
            problems.append(f"row {i}: prev_chain_hash does not match the row before")
        if row.chain_hash != chain(row.prev_chain_hash, row.sha256, row.path):
            problems.append(f"row {i}: chain_hash is wrong")
        path = root / row.path
        if not path.exists():
            problems.append(f"row {i}: {row.path} is missing")
        elif file_sha256(path) != row.sha256:
            problems.append(f"row {i}: {row.path} was modified (sha256 differs)")
        previous = row.chain_hash
    if forecasts_dir.exists():
        for path in sorted(forecasts_dir.rglob("*.json")):
            relative = path.relative_to(root).as_posix()
            if relative not in listed:
                problems.append(f"{relative} is not in the ledger")
    return problems
