"""Checks on the hand-written LaTeX that a reader could not make: ``spf report lint``.

Live results move every day, so chapters that show them must not contain a
typed number, nor a sentence that says which model is ahead. Backtest numbers
must say so in the same sentence. The rest are references, citations, leftover
markers and the wording rules of the specification, section 10.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from spf.eval.phase import Phase
from spf.report.data import REPORT_DIR

LIVE_CHAPTERS = ("00-abstract.tex", "09-live.tex", "10-discussion.tex", "11-conclusion.tex")
OK_MARK = "% static-ok"
BANNED = (
    "delve", "crucial", "pivotal", "landscape", "leverage", "leverages", "leveraging",
    "underscore", "underscores", "showcase", "showcases", "it is worth noting", "in conclusion",
    "studies show", "not only", "plays a key role", "testament", "seamless", "comprehensive",
    "intricate", "furthermore", "moreover", "notably", "importantly",
)  # fmt: skip
AMERICAN = r"(?<![\\=])\b(behavior\w*|color\w*|center(ed|s)?|favor\w*|model(ing|ed)|label(ing|ed)|\w+ization|" \
    r"(minimi|maximi|optimi|summari|regulari|standardi|normali|generali|recogni|organi|penali)z\w+)\b"  # fmt: skip
MODEL_NAMES = r"\b(LEAR|GBM|Claude|ensemble|benchmarks?|naive)\b"
COMPARISON = (
    r"\b(better|worse|best|worst|lower|higher|lowest|highest|leads?|leading|ahead|behind|"
    r"beats?|outperforms?|wins?|(more|less|most|least) accurate)\b"
)
# The report has sections. LaTeX's own name for them may only stand in its commands:
# \chapter{...}, {toc}{chapter}, \newtheorem{...}[chapter].
CHAPTER = re.compile(r"(?<!\\)(?<!\{toc\}\{)(?<!\}\[)\bchapters?\b", re.I)
P_VALUE = re.compile(r"\\?\$?\bp\b\$?(-values?)?\s*(=|<|of|is|below)\s*\$?\s*0?[.,]\d")
MACRO = re.compile(r"\\((?:Live|Bt|Power|Mkt|Ex|Day|NForecasts|Desc|Trigger|Ledger)[A-Za-z]*)")
IGNORED = re.compile(
    r"\\(label|ref|cref|Cref|eqref|autoref|pageref|citet?p?\*?|citeauthor|citeyear|input|includegraphics|"
    r"url|code|begin|end|bibliography|vspace|hspace|setlength|figurefile|tablefile)\*?(\[[^\]]*\])*\{[^}]*\}"
)
ALLOWED_DIGITS = re.compile(r"\b(SE[1-4]|H[1-7]|P[159]0|20[0-9]{2})\b|\\\\\[[^\]]*\]")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    text: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.rule}: {self.text}"


def _strip_comment(line: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", line)


def sentences(text: str) -> Iterator[tuple[int, str]]:
    """Sentences with the line they start on. Blank lines and list items also end one."""
    clean = "\n".join(_strip_comment(line) for line in text.splitlines())
    clean = re.sub(r"\b(e\.g|i\.e|vs|cf|Std|Min)\.", r"\1", clean)
    start = 0
    for end in [m.end() for m in re.finditer(r"[.?!](?=[\s}]|$)|\n\s*\n|\\item\b", clean)] + [
        len(clean)
    ]:
        part = clean[start:end]
        if part.strip():
            lead = len(part) - len(part.lstrip())
            yield clean.count("\n", 0, start + lead) + 1, part.strip()
        start = end


def _words(sentence: str) -> str:
    """The sentence without commands' arguments that are not text."""
    return IGNORED.sub(" ", sentence)


def check_live(name: str, text: str) -> Iterator[Finding]:
    """A typed number or a comparison of models in a chapter with live results."""
    marked = {i for i, line in enumerate(text.splitlines(), 1) if OK_MARK in line}
    for i, raw in enumerate(text.splitlines(), 1):
        line = ALLOWED_DIGITS.sub(" ", _words(_strip_comment(raw)))
        if i not in marked and (digits := re.search(r"\d[\d.,]*", line)):
            yield Finding(name, i, "typed number", digits[0])
    for i, sentence in sentences(text):
        words = _words(sentence)
        lines = range(i, i + sentence.count("\n") + 1)
        found = re.search(COMPARISON, words, re.I)
        if found and marked.isdisjoint(lines) and re.search(MODEL_NAMES, words):
            yield Finding(name, i, "comparison of models", found[0])


def check_text(name: str, text: str, tests_allowed: bool) -> Iterator[Finding]:
    """The rules for every hand-written file."""
    for i, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw)
        if "\u2014" in line or re.search(r"(?<!-)---(?!-)", line):
            yield Finding(name, i, "em dash", line.strip()[:60])
        if re.search(r"\b(TODO|FIXME|XXX|TBD)\b", raw):
            yield Finding(name, i, "leftover marker", raw.strip()[:60])
        if not tests_allowed and (found := P_VALUE.search(line)) and OK_MARK not in raw:
            yield Finding(name, i, "p-value before day 90", found[0])
        for word in BANNED:
            if re.search(rf"\b{word}\b", line, re.I):
                yield Finding(name, i, "wording", word)
        if found := re.search(r"\b([Ww]e|[Oo]ur|[Oo]urs|us)\b", _words(line)):
            yield Finding(name, i, "first person plural", found[0])
        if found := re.search(AMERICAN, _words(line)):
            yield Finding(name, i, "American spelling", found[0])
    for i, sentence in sentences(text):
        if re.search(r"\\(Bt|Power)[A-Z]", sentence) and not re.search("backtest", sentence, re.I):
            yield Finding(name, i, "backtest number without the word", sentence[:60])


def check_chapter(name: str, text: str) -> Iterator[Finding]:
    """The word "chapter" in the report's own text, hand-written or generated."""
    for i, raw in enumerate(text.splitlines(), 1):
        if found := CHAPTER.search(_words(_strip_comment(raw))):
            yield Finding(name, i, 'write "section"', found[0])


def check_references(files: dict[str, str], bib: str, audit: str) -> Iterator[Finding]:
    """Labels, references and citations across all files, and the citation audit."""
    everything = {
        name: "\n".join(map(_strip_comment, text.splitlines())) for name, text in files.items()
    }
    joined = "\n".join(everything.values())
    labels = re.findall(
        r"\\label\{([^}]+)\}|label=\{?([\w:-]+)|\\longtablefile\{[^}]*\}\{([^}]+)\}", joined
    )
    known = {label for group in labels for label in group if label}
    keys = set(re.findall(r"@\w+\{([^,\s]+),", bib))
    for name, text in everything.items():
        for i, line in enumerate(text.splitlines(), 1):
            for group in re.findall(r"\\(?:eq|c|C|auto|page)?ref\{([^}]+)\}", line):
                for label in group.split(","):
                    if label.strip() not in known:
                        yield Finding(name, i, "undefined reference", label)
            for group in re.findall(r"\\cite\w*\*?(?:\[[^\]]*\])*\{([^}]+)\}", line):
                for key in group.split(","):
                    if key.strip() not in keys:
                        yield Finding(name, i, "undefined citation", key)
    cited = {
        key.strip()
        for group in re.findall(r"\\cite\w*\*?(?:\[[^\]]*\])*\{([^}]+)\}", joined)
        for key in group.split(",")
    }
    for key in sorted(keys - cited):
        yield Finding("references.bib", 1, "never cited", key)
    for key in sorted(keys):
        if f"`{key}`" not in audit:
            yield Finding("citation_audit.md", 1, "source not in the audit", key)


def check_macros(files: dict[str, str], defined: set[str]) -> Iterator[Finding]:
    """Number macros that ``numbers.tex`` does not define."""
    for name, text in files.items():
        for i, line in enumerate(text.splitlines(), 1):
            for macro in MACRO.findall(_strip_comment(line)):
                if macro not in defined:
                    yield Finding(name, i, "undefined macro", "\\" + macro)


def check_generated(folder: Path, phase: Phase) -> Iterator[Finding]:
    """No test result may exist in ``generated/`` before the phase allows it."""
    if phase.tests_allowed:
        return
    for path in sorted(folder.glob("*.tex")):
        text = path.read_text(encoding="utf-8")
        live = path.name.startswith(("tab-live", "text-", "tab-tests"))
        if "tests-" in path.name or (live and re.search(r"Holm|\$p\$", text)):
            yield Finding(path.name, 1, "test result before day 90", path.name)


def handwritten(folder: Path = REPORT_DIR) -> dict[str, str]:
    """Every hand-written LaTeX file by name; notes keep their folder's name."""
    files = [folder / "main.tex", folder / "preamble.tex", *sorted(folder.glob("chapters/*.tex"))]
    files += sorted(folder.glob("figures/*.tex"))
    out = {p.name: p.read_text(encoding="utf-8") for p in files if p.exists()}
    notes = [p for p in sorted(folder.glob("notes/*.tex")) if not p.stem.endswith("-numbers")]
    return out | {f"notes/{p.name}": p.read_text(encoding="utf-8") for p in notes}


def run(defined: set[str], phase: Phase, folder: Path = REPORT_DIR) -> list[Finding]:
    """Every finding in the report's hand-written and generated files."""
    files = handwritten(folder)
    findings: list[Finding] = []
    for name, text in files.items():
        findings += check_text(name, text, phase.tests_allowed)
        if name in LIVE_CHAPTERS or name.startswith("notes/"):
            findings += check_live(name, text)
    generated = folder / "generated"
    labels = {p.name: p.read_text(encoding="utf-8") for p in generated.glob("*.tex")}
    for name, text in (files | labels).items():
        if name != "preregistration.tex":  # its wording is fixed
            findings += check_chapter(name, text)
    findings += check_references(
        files | labels, _read(folder / "references.bib"), _read(folder / "citation_audit.md")
    )
    findings += check_macros(files, defined)
    findings += check_generated(generated, phase)
    return findings


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""
