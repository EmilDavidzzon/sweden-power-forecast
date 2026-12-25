"""Build the report: generated files, LaTeX, and the small ``report.json`` the dashboard reads.

``generate`` writes everything the chapters ``\\input`` from ``generated/``.
``compile_pdf`` runs pdfLaTeX and BibTeX. Nothing in the forecasting, scoring or
dashboard jobs imports this module, so a broken chapter can only stop the report.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from spf.config import REPO_ROOT
from spf.eval.phase import Phase, launch_day
from spf.report import figures, lint, markdown, numbers, tables, text
from spf.report.data import (
    REPORT_DIR,
    SNAPSHOT_DIR,
    ReportData,
    record_until,
    report_settings,
)
from spf.report.tables import escape

SOURCES = ("main.tex", "preamble.tex", "references.bib", "chapters", "figures", "notes")
# What the PDF depends on: a new scored day, the report itself, the code, the fixed inputs.
KEY_PATHS = (
    "scores/daily",
    "report",
    "src/spf",
    "config",
    "backtest/report.json",
    "PREREGISTRATION.md",
    "prompts",
    "reports/audit",
    "uv.lock",
)
EXAMPLE_DAY = date(2026, 12, 5)  # appendix E: the first official delivery day
WRAP = 107  # characters per line of a listing
OVERFULL_PT = 10.0  # a line that sticks out further than this is a defect
LATEX = ("pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error", "main.tex")


class BuildError(Exception):
    """The report could not be built."""


@dataclass(frozen=True)
class Built:
    pdf: Path
    pages: int
    problems: list[str]  # undefined references and lines that stick out


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def key() -> str:
    """A fingerprint of everything the PDF depends on, from git's own hashes at HEAD."""
    trees = [_git("rev-parse", f"HEAD:{path}") for path in KEY_PATHS]
    return hashlib.sha256("\n".join(trees).encode()).hexdigest()[:16]


# --- generated files -----------------------------------------------------------


def _switch(name: str, on: bool) -> str:
    return rf"\newif\if{name}\{name}{'true' if on else 'false'}"


def phase_tex(data: ReportData, built_at: datetime) -> str:
    """Switches and front-page facts: what this version of the report may show."""
    config = report_settings()
    phase = data.phase
    facts = {
        "ReportTitle": escape(config["title"]),
        "ReportAuthor": escape(config["author"]),
        "DraftLabel": escape(config["draft_label"]),
        "PhaseName": str(phase),
        "BuildCommit": _git("describe", "--always", "--dirty", "--exclude=*"),
        "BuildTime": f"{built_at.day} {built_at:%B %Y, %H:%M} UTC",
    }
    switches = {
        "draft": bool(config["draft"]),
        "simulated": data.simulated,
        "timeseries": phase is not Phase.START,
        "testsallowed": phase.tests_allowed,
        "concluded": phase in (Phase.PRIMARY, Phase.FINAL),
        "replayed": tables.REPLAY_FILE.exists(),
    }
    lines = [rf"\def\{name}{{{value}}}" for name, value in facts.items()]
    return "\n".join([*lines, *(_switch(*s) for s in switches.items())]) + "\n"


CHECKPOINT_TITLE = {
    Phase.INTERIM: "Interim look, days 1 to 90",
    Phase.PRIMARY: "Primary analysis",
    Phase.FINAL: "Final analysis, days 1 to 365",
}


def hypotheses_tex(data: ReportData) -> str:
    """The section on H1 to H7: a sentence before day 90, one subsection per checkpoint after."""
    waiting = f"\n{text.waiting(data)}\n" if data.waiting_days else ""
    if not data.phase.checkpoints:
        when = numbers.meta(data)["DayNinetyDate"]
        return (
            "No test has been computed. The first look at the hypotheses covers delivery days 1 to "
            f"90, the last of which is {when}.\n{waiting}"
        )
    out = []
    for checkpoint in data.phase.checkpoints:
        result = data.tests[checkpoint]
        last = numbers.day_text(date.fromisoformat(result["last_day"]))
        out.append(
            rf"""\subsection*{{{CHECKPOINT_TITLE[checkpoint]}}}
{escape(result["label"])} The analysis covers delivery days up to {last}.

\begin{{table}}[htbp]
\centering\small
\caption[{CHECKPOINT_TITLE[checkpoint]}]{{{CHECKPOINT_TITLE[checkpoint]}: H1 to H5 and H7. $\bar d$ is the mean absolute error of A
minus that of B in EUR/MWh, so a negative value favours A. H1 to H3 and H5 are one-sided, H4 and H7
two-sided. H7 is exploratory and has no Holm correction. The standard statistic is the registered one;
the HAC version is shown next to it.}}
\label{{tab:tests-{checkpoint}}}
\widetable{{\input{{generated/tab-tests-{checkpoint}}}}}
\end{{table}}

\input{{generated/text-tests-{checkpoint}}}
"""
        )
    return "\n".join(out) + waiting


def _header(path: Path) -> dict[str, str]:
    """``% name: value`` lines at the top of a note."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(re.findall(r"^% (\w+): (.+)$", "\n".join(lines[:10]), re.M))


def notes_tex(folder: Path) -> str:
    """The dated notes in order, each with the numbers it was written with.

    A note written after its delivery day says where its numbers stop.
    """
    out = []
    for path in sorted(folder.glob("day-???.tex")):
        header = _header(path)
        day, written = int(header["day"]), date.fromisoformat(header["written"])
        last_day = launch_day() + timedelta(days=day - 1)
        heading, data = f"Written on day {day}", "available then"
        if written > last_day:
            heading, data = f"Note for day {day}", f"up to {numbers.day_text(last_day)}"
        draft = "\\notedraft\n" if header.get("draft") == "true" else ""
        out.append(
            f"\\section{{{heading}}}\n"
            f"\\emph{{Written on {numbers.day_text(written)}, using the data {data}.}}\n\n{draft}"
            f"\\begingroup\n\\input{{notes/{path.stem}-numbers}}\n\\input{{notes/{path.stem}}}\n"
            "\\endgroup\n"
        )
    return "\n".join(out)


def _listing(content: str) -> str:
    """Plain text for ``\\VerbatimInput``, wrapped to the page after a space or a comma."""
    out = []
    for line in content.splitlines():
        while len(line) > WRAP:
            cut = max(line.rfind(" ", 0, WRAP), line.rfind(",", 0, WRAP)) + 1 or WRAP
            out.append(line[:cut])
            line = "    " + line[cut:]
        out.append(line)
    return "\n".join(out) + "\n"


def listings() -> dict[str, str]:
    """Appendix E: the frozen prompt, and one day's full prompt and answer."""
    log = json.loads((REPO_ROOT / "logs" / "claude" / f"{EXAMPLE_DAY}.json").read_text("utf-8"))
    return {
        "prompt-template": _listing((REPO_ROOT / "prompts" / "claude_v1.md").read_text("utf-8")),
        "prompt-example": _listing(log["prompt"]),
        "prompt-answer": _listing(log["attempts"][-1]["response_text"]),
    }


def generate(data: ReportData, folder: Path, built_at: datetime) -> dict[str, str]:
    """Write ``generated/`` in ``folder``; returns the number macros."""
    generated = folder / "generated"
    shutil.rmtree(generated, ignore_errors=True)
    generated.mkdir(parents=True)
    macros = numbers.all_numbers(data)
    files = {
        "numbers": numbers.as_tex(macros),
        "phase": phase_tex(data, built_at),
        "hypotheses": hypotheses_tex(data),
        "notes": notes_tex(folder / "notes"),
        "preregistration": markdown.convert(
            (REPO_ROOT / "PREREGISTRATION.md").read_text(encoding="utf-8")
        ),
    }
    files |= {f"tab-{name}": body for name, body in tables.all_tables(data).items()}
    files |= {f"text-{name}": body + "\n" for name, body in text.all_texts(data).items()}
    for name, body in files.items():
        (generated / f"{name}.tex").write_text(body, encoding="utf-8")
    for name, body in listings().items():
        (generated / f"{name}.txt").write_text(body, encoding="utf-8")
    figures.write(data, generated)
    return macros


# --- LaTeX ---------------------------------------------------------------------


def _run(command: tuple[str, ...], folder: Path, built_at: datetime) -> str:
    env = os.environ | {
        "SOURCE_DATE_EPOCH": str(int(built_at.timestamp())),
        "FORCE_SOURCE_DATE": "1",
    }
    done = subprocess.run(command, cwd=folder, env=env, capture_output=True, check=False)
    output = done.stdout.decode("utf-8", errors="replace")
    if done.returncode:
        errors = [
            line
            for line in output.splitlines()
            if re.match(r"\S+:\d+: |! ", line) and "ignored error" not in line
        ]
        raise BuildError(
            f"{command[0]} failed: " + " | ".join(errors[:5] or output[-500:].split("\n"))
        )
    return output


def _bibtex() -> str:
    """BibTeX from the same TeX installation as pdfLaTeX, which need not be on the path."""
    latex = shutil.which("pdflatex")
    if latex is None:
        raise BuildError("pdflatex is not installed")
    beside = Path(latex).resolve().parent / "bibtex"
    return str(beside) if beside.exists() else "bibtex"


def compile_pdf(folder: Path, built_at: datetime) -> Built:
    """pdfLaTeX, BibTeX and as many more runs as the references need."""
    _run(LATEX, folder, built_at)
    _run((_bibtex(), "main"), folder, built_at)
    for _ in range(4):
        _run(LATEX, folder, built_at)
        log = (folder / "main.log").read_text(encoding="latin-1")
        if "Rerun to get" not in log and "Rerun LaTeX" not in log:
            break
    pages = re.search(r"Output written on main\.pdf \((\d+) pages", log.replace("\n", ""))
    if pages is None:
        raise BuildError("no PDF was written")
    return Built(folder / "main.pdf", int(pages[1]), log_problems(log))


def log_problems(log: str) -> list[str]:
    """Undefined references and citations, and lines or pages that stick out of the text block."""
    flat = log.replace("\n", " ")
    out = re.findall(r"(?:Reference|Citation) `[^']+'[^.]*undefined", flat)
    for box, points in re.findall(r"Overfull \\(\w)box \((\d+\.\d+)pt too", log):
        if float(points) > OVERFULL_PT:
            out.append(f"overfull {box}box: {points}pt")
    return out


def build(data: ReportData, folder: Path = REPORT_DIR, now: datetime | None = None) -> Built:
    """Generate and compile in ``folder``; a folder other than ``report/`` gets a copy first."""
    now = now or datetime.now(UTC)
    if folder != REPORT_DIR:
        folder.mkdir(parents=True, exist_ok=True)
        for name in SOURCES:
            source, target = REPORT_DIR / name, folder / name
            if source.is_dir():
                shutil.copytree(source, target, dirs_exist_ok=True)
            else:
                shutil.copy(source, target)
    generate(data, folder, now)
    return compile_pdf(folder, now)


def describe(data: ReportData, built: Built, now: datetime) -> dict[str, Any]:
    """``report.json``, published next to the PDF."""
    config = report_settings()
    return {
        "key": key(),
        "day": data.day,
        "last_day": data.last_day.isoformat(),
        "phase": str(data.phase),
        "commit": _git("rev-parse", "HEAD"),
        "built_at_utc": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "pages": built.pages,
        "draft_label": config["draft_label"] if config["draft"] else None,
    }


def publishable(out: Path) -> Built:
    """Build the real report and put ``report.pdf`` and ``report.json`` in ``out``."""
    now = datetime.now(UTC)
    data = ReportData()
    built = build(data, REPORT_DIR, now)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(built.pdf, out / "report.pdf")
    text_ = json.dumps(describe(data, built, now), indent=2) + "\n"
    (out / "report.json").write_text(text_, encoding="utf-8")
    return built


def check() -> list[lint.Finding]:
    """``spf report lint``: writes the generated files first, because labels live there too."""
    data = ReportData()
    macros = generate(data, REPORT_DIR, datetime.now(UTC))
    return lint.run(set(macros), data.phase)


# --- checkpoints -----------------------------------------------------------------


def _as_of(day: int, folder: Path) -> ReportData:
    real = ReportData()
    if not 1 <= day <= real.day:
        raise BuildError(f"day {day} has not been scored; the record ends at day {real.day}")
    return record_until(real.launch + timedelta(days=day - 1), folder)


def snapshot(day: int, work: Path) -> list[Path]:
    """The PDF, its numbers and any new test results as they stood on ``day``. Never overwrites."""
    data = _as_of(day, work / "record")
    name = f"day-{day:03d}"
    pdf, frozen = SNAPSHOT_DIR / f"{name}.pdf", SNAPSHOT_DIR / f"{name}-numbers.tex"
    if pdf.exists():
        raise BuildError(f"{pdf.name} exists; a snapshot is never replaced")
    built = build(data, work / "report")
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(built.pdf, pdf)
    frozen.write_text(numbers.as_tex(numbers.all_numbers(data)), encoding="utf-8")
    out = [pdf, frozen]
    for checkpoint, result in data.tests.items():
        path = SNAPSHOT_DIR / f"tests-{checkpoint}.json"
        if not path.exists():
            path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            out.append(path)
    return out


NOTE = """% written: {today}
% day: {day}
% draft: true

% Write what the numbers show, what may explain them, and what they cannot show.
% Use the macros of notes/{name}-numbers.tex; docs/report-checkpoints.md has the questions.
"""


def note(day: int, work: Path, today: date) -> list[Path]:
    """An empty dated note with the numbers of ``day`` frozen next to it. Never overwrites."""
    name = f"day-{day:03d}"
    path = REPORT_DIR / "notes" / f"{name}.tex"
    if path.exists():
        raise BuildError(f"{path.name} exists; write a new note instead of changing an old one")
    data = _as_of(day, work)
    frozen = path.with_name(f"{name}-numbers.tex")
    macros = {k: v for k, v in numbers.all_numbers(data).items() if not k.startswith("Ex")}
    frozen.write_text(numbers.as_tex(macros), encoding="utf-8")
    path.write_text(NOTE.format(today=today, day=day, name=name), encoding="utf-8")
    return [path, frozen]
