"""Checkpoints: the dated note, the snapshot, and the day that ``/checkpoint`` picks.

Everything runs on made-up scores in temporary folders, with a stand-in for LaTeX.
Needs the ``report`` dependency group, like the other tests that build the report.
"""

import functools
import json
import re
import shlex
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from spf import cli, ledger
from spf.config import REPO_ROOT
from spf.report import data as record
from spf.report import simulate

pytest.importorskip("matplotlib")

from spf.report import build, numbers

# the real ones; the tests put others in their place
ReportData, record_until = record.ReportData, record.record_until

COMMAND = REPO_ROOT / ".claude" / "commands" / "checkpoint.md"
GUIDE = REPO_ROOT / "docs" / "report-checkpoints.md"
LAUNCH = date(2026, 12, 5)
# The day of each checkpoint, a later day on which it is made, its phase, and the last day
# of its tests. The made-up record lacks day 15, so its primary analysis is on day 181.
LATE = [
    (30, 34, "descriptive", {}),
    (90, 97, "interim", {"interim": "2027-03-04"}),
    (181, 186, "primary", {"primary": "2027-06-03"}),
    (365, 372, "final", {"primary": "2027-06-03", "final": "2027-12-04"}),
]


def delivery_day(number: int) -> date:
    return LAUNCH + timedelta(days=number - 1)


def _quick_append(path: Path, root: Path, forecast: Path, target_date: str, *_) -> None:
    """``ledger.append`` reads the whole chain for every row; here only the date is used."""
    if not path.exists():
        path.parent.mkdir(parents=True)
        path.write_text(",".join(ledger.COLUMNS) + "\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(target_date + "," * (len(ledger.COLUMNS) - 1) + "\n")


@pytest.fixture(scope="module")
def year(tmp_path_factory) -> Path:
    """The made-up record of 372 delivery days."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(simulate.ledger, "append", _quick_append)
        return simulate.write_record(tmp_path_factory.mktemp("year"), 372)


@pytest.fixture(scope="module")
def first_days(year, tmp_path_factory):
    """``first_days(n, lost)``: a folder with the first ``n`` days, without the days in ``lost``."""

    @functools.cache
    def make(n_days: int, lost: tuple[int, ...]) -> Path:
        folder = tmp_path_factory.mktemp(f"live-{n_days}")
        record_until(delivery_day(n_days), folder, year)
        for day in map(delivery_day, lost):
            shutil.rmtree(folder / "forecasts" / str(day))
            (folder / "scores" / "daily" / f"{day}.json").unlink()
        return folder

    return make


@pytest.fixture(scope="module")
def fixed_parts() -> dict[str, Any]:
    """What is slow to load and the same for every record."""
    data = ReportData()
    return {name: getattr(data, name) for name in ("backtest", "backtest_hours", "prices")}


@pytest.fixture
def repository(first_days, fixed_parts, tmp_path, monkeypatch):
    """``repository(n, lost)`` makes a made-up record of ``n`` days the live one."""
    report = tmp_path / "report"
    (report / "notes").mkdir(parents=True)
    for module in (build, record):
        monkeypatch.setattr(module, "REPORT_DIR", report)
        monkeypatch.setattr(module, "SNAPSHOT_DIR", report / "snapshots")
    for name, value in fixed_parts.items():
        monkeypatch.setattr(ReportData, name, value)
    monkeypatch.setattr(numbers, "all_numbers", _live_numbers)
    monkeypatch.setattr(build, "build", _typeset)

    def use(n_days: int, lost: tuple[int, ...] = ()) -> Path:
        live = first_days(n_days, lost)
        for module in (build, record):
            monkeypatch.setattr(module, "ReportData", lambda root=live: ReportData(root))
            monkeypatch.setattr(module, "record_until", functools.partial(record_until, root=live))
        return report

    return use


def _live_numbers(data: ReportData) -> dict[str, str]:
    """The numbers that depend on the day, and one worked example."""
    return numbers.meta(data) | numbers.live(data) | {"ExDmLag": "4"}


def _typeset(data: ReportData, folder: Path) -> build.Built:
    """In the place of ``build.build``, which needs LaTeX."""
    folder.mkdir(parents=True)
    (folder / "main.pdf").write_text(f"day {data.day}, {data.phase}", encoding="utf-8")
    return build.Built(folder / "main.pdf", 1, [])


# --- the note ---------------------------------------------------------------------


def test_a_late_note_has_the_numbers_of_its_own_day(repository, tmp_path) -> None:
    report = repository(30)
    build.note(30, tmp_path / "on-time", date(2027, 1, 2))
    frozen = report / "notes" / "day-030-numbers.tex"
    on_time = frozen.read_text(encoding="utf-8")
    shutil.rmtree(report / "notes")
    (report / "notes").mkdir()

    repository(34)
    made = build.note(30, tmp_path / "late", date(2027, 1, 6))
    assert made == [report / "notes" / "day-030.tex", frozen]
    assert frozen.read_text(encoding="utf-8") == on_time
    assert r"\def\Day{30}" in on_time and r"\def\LastDay{3 January 2027}" in on_time
    assert r"\def\NDays{29}" in on_time and "ExDmLag" not in on_time
    header = made[0].read_text(encoding="utf-8")
    assert header.startswith("% written: 2027-01-06\n% day: 30\n% draft: true\n")
    printed = build.notes_tex(report / "notes")
    assert "day 30}" in printed and "Written on 6 January 2027" in printed


def test_a_note_that_comes_too_early_leaves_nothing_behind(repository, tmp_path) -> None:
    report = repository(29)
    with pytest.raises(build.BuildError, match=r"day 30 has not been scored.*ends at day 29"):
        build.note(30, tmp_path / "work", date(2027, 1, 1))
    assert list((report / "notes").iterdir()) == []


def test_a_note_and_its_numbers_are_never_overwritten(repository, tmp_path) -> None:
    repository(30)
    note, frozen = build.note(30, tmp_path / "first", date(2027, 1, 2))
    note.write_text("% day: 30\n\nEmil's own words.\n", encoding="utf-8")
    before = frozen.read_bytes()
    repository(34)
    with pytest.raises(build.BuildError, match=r"day-030\.tex exists"):
        build.note(30, tmp_path / "second", date(2027, 1, 6))
    assert "Emil's own words." in note.read_text(encoding="utf-8")
    assert frozen.read_bytes() == before


# --- the snapshot -----------------------------------------------------------------


@pytest.mark.parametrize(("day", "scored", "phase", "tests"), LATE)
def test_a_late_snapshot_shows_the_checkpoint_and_nothing_later(
    repository, tmp_path, day, scored, phase, tests
) -> None:
    snapshots = repository(scored) / "snapshots"
    names = [f"day-{day:03d}.pdf", f"day-{day:03d}-numbers.tex"]
    names += [f"tests-{checkpoint}.json" for checkpoint in tests]
    assert build.snapshot(day, tmp_path / "work") == [snapshots / name for name in names]
    assert (snapshots / names[0]).read_text(encoding="utf-8") == f"day {day}, {phase}"
    assert rf"\def\Day{{{day}}}" in (snapshots / names[1]).read_text(encoding="utf-8")
    for checkpoint, last_day in tests.items():
        stored = json.loads((snapshots / f"tests-{checkpoint}.json").read_text(encoding="utf-8"))
        assert stored["last_day"] == last_day


def test_a_snapshot_is_never_replaced(repository, tmp_path) -> None:
    snapshots = repository(97) / "snapshots"
    made = build.snapshot(90, tmp_path / "first")
    before = {path: path.read_bytes() for path in made}
    with pytest.raises(build.BuildError, match=r"day-090\.pdf exists"):
        build.snapshot(90, tmp_path / "second")
    assert {path: path.read_bytes() for path in snapshots.iterdir()} == before


def test_test_results_that_are_stored_already_stay(repository, tmp_path) -> None:
    """The primary analysis is stored once, and the snapshot of day 365 does not touch it."""
    snapshots = repository(90) / "snapshots"
    snapshots.mkdir()
    stored = snapshots / "tests-interim.json"
    stored.write_text('{"checkpoint": "interim", "stored": true}', encoding="utf-8")
    assert stored not in build.snapshot(90, tmp_path / "work")
    assert json.loads(stored.read_text(encoding="utf-8"))["stored"]


def test_a_snapshot_that_fails_can_be_made_again(repository, tmp_path, monkeypatch) -> None:
    snapshots = repository(90) / "snapshots"
    typeset = build.build

    def broken(data, folder):
        raise build.BuildError("pdflatex failed")

    monkeypatch.setattr(build, "build", broken)
    with pytest.raises(build.BuildError, match="pdflatex failed"):
        build.snapshot(90, tmp_path / "first")
    assert not snapshots.exists()
    monkeypatch.setattr(build, "build", typeset)
    assert len(build.snapshot(90, tmp_path / "second")) == 3


# --- the command ------------------------------------------------------------------


def run_step_2(checkpoint: int, folder: Path) -> None:
    """The Python of the command's step 2, with its folder in /tmp replaced by ``folder``."""
    code = re.search(r"<<'PYTHON'\n(.*?)\nPYTHON\n", COMMAND.read_text(encoding="utf-8"), re.S)[1]
    assert code.count("$ARGUMENTS") == code.count("/tmp/") == 1
    code = code.replace("$ARGUMENTS", str(checkpoint)).replace("/tmp/", f"{folder}/")
    exec(compile(code, str(COMMAND), "exec"), {})


@pytest.mark.parametrize(("day", "scored", "phase", "tests"), LATE)
def test_the_command_finds_the_day_and_its_numbers(
    repository, tmp_path, capsys, day, scored, phase, tests
) -> None:
    repository(scored)
    run_step_2(180 if day == 181 else day, tmp_path)
    said = capsys.readouterr().out
    assert f"DAY = {day}, delivery day {delivery_day(day)}. Note begun: False" in said
    folder = next(tmp_path.glob("spf-checkpoint-*"))
    facts = (folder / "facts.txt").read_text(encoding="utf-8")
    assert re.findall(r"^## Table tests-(\w+)$", facts, re.M) == list(tests)
    days = pd.read_csv(folder / "days.csv")["target_day"]
    assert days.max() == str(delivery_day(day))


@pytest.mark.parametrize(
    ("checkpoint", "scored", "lost", "outcome"),
    [
        (30, 29, (), "TOO EARLY.*2027-01-03"),
        (30, 31, (30,), "DAY = 31"),  # day 30 itself was lost
        (90, 91, (90,), "TOO EARLY.*2027-03-04"),
        (90, 90, (82,), "TOO EARLY.*2027-02-24"),  # may still be scored
        (90, 92, (82,), "DAY = 91"),  # lost for good
        (180, 180, (), "TOO EARLY.*2027-06-03"),
    ],
)
def test_the_command_waits_for_missing_days(
    repository, tmp_path, capsys, checkpoint, scored, lost, outcome
) -> None:
    repository(scored, lost)
    try:
        run_step_2(checkpoint, tmp_path)
        said = capsys.readouterr().out
    except SystemExit as stop:
        said = str(stop)
    assert re.search(outcome, said), said


def test_the_command_goes_on_with_a_note_that_was_begun(repository, tmp_path, capsys) -> None:
    repository(92, (82,))
    build.note(91, tmp_path / "work", date(2027, 3, 5))
    repository(97)  # with day 82, day 90 would be picked
    run_step_2(90, tmp_path)
    assert "DAY = 91" in (said := capsys.readouterr().out) and "Note begun: True" in said


def test_every_spf_command_in_the_instructions_exists() -> None:
    parser = cli.build_parser()
    for path in (COMMAND, GUIDE):
        text = path.read_text(encoding="utf-8")
        lines = re.findall(r"uv run (?:--group report )?spf ([^`\n]+)", text)
        assert len(lines) > 5
        for line in lines:
            parser.parse_args(shlex.split(re.sub(r"\b(DAY|N)\b", "30", line)))


def test_only_the_argument_is_replaced_in_the_command() -> None:
    """Claude Code would also fill in ``$0``, ``$1`` and so on."""
    text = COMMAND.read_text(encoding="utf-8")
    assert not re.search(r"\$\d|\$ARGUMENTS\[", text)
    assert "disable-model-invocation: true" in text.split("---")[1]  # only Emil starts it


# --- the notes in the repository --------------------------------------------------


def test_notes_only_use_what_every_later_version_of_the_report_has() -> None:
    """Some tables and figures exist only in some phases, and a published note is not changed."""
    for path in (REPO_ROOT / "report" / "notes").glob("day-???.tex"):
        text = path.read_text(encoding="utf-8")
        assert re.findall(r"\\ref\{(?!sec:|ch:|app:)[^}]*\}", text) == [], path.name
        assert re.findall(r"\\Ex[A-Z]\w*", text) == [], path.name  # not frozen with the note


def test_a_late_note_says_where_its_numbers_stop(tmp_path) -> None:
    for day, written in ((20, "2026-12-24"), (30, "2027-01-06")):
        text = f"% written: {written}\n% day: {day}\n\nText.\n"
        (tmp_path / f"day-{day:03d}.tex").write_text(text, encoding="utf-8")
    printed = build.notes_tex(tmp_path)
    assert (
        "\\section{Written on day 20}\n\\emph{Written on 24 December 2026, using the data available then.}"
        in printed
    )
    assert (
        "\\section{Note for day 30}\n\\emph{Written on 6 January 2027, using the data up to 3 January 2027.}"
        in printed
    )
