"""PREREGISTRATION.md as LaTeX, word for word, for appendix A.

Covers the Markdown the file uses: headings, paragraphs, bullet lists, quotes,
tables, bold, italics, code and links. A test compares the words on both sides.
"""

from __future__ import annotations

import re

from spf.report.tables import escape

HEADINGS = {1: "section", 2: "section", 3: "subsection", 4: "subsubsection"}
SYMBOLS = {
    "d\u0304": r"\ensuremath{\bar d}",
    "\u00b2": r"\ensuremath{^2}",
    "\u2080": r"\ensuremath{_0}",
    "\u03a3": r"\ensuremath{\Sigma}",
    "\u03a6": r"\ensuremath{\Phi}",
    "\u03b3": r"\ensuremath{\gamma}",
    "\u2026": r"\dots{}",
    "\u2212": r"\ensuremath{-}",
    "\u221a": r"\ensuremath{\surd}",
    "\u230a": r"\ensuremath{\lfloor}",
    "\u230b": r"\ensuremath{\rfloor}",
    "^": r"\textasciicircum{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
}
SYMBOL = re.compile("|".join(map(re.escape, SYMBOLS)))
INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\*(.+?)\*|\[([^\]]+)\]\(([^)]+)\)")


def inline(text: str) -> str:
    """Bold, italics, code and links; everything else escaped."""
    out, position = [], 0
    for match in INLINE.finditer(text):
        out.append(_plain(text[position : match.start()]))
        code, bold, italic, link, _ = match.groups()
        if code:
            out.append(rf"\code{{{_plain(code)}}}")
        elif bold:
            out.append(rf"\textbf{{{inline(bold)}}}")
        elif italic:
            out.append(rf"\emph{{{inline(italic)}}}")
        else:  # a printed page shows the link's text; the file itself is in the repository
            out.append(inline(link))
        position = match.end()
    return "".join([*out, _plain(text[position:])])


def _plain(text: str) -> str:
    return SYMBOL.sub(lambda m: SYMBOLS[m[0]], escape(text))


def _table(lines: list[str]) -> str:
    rows = [[inline(c.strip()) for c in line.strip().strip("|").split("|")] for line in lines]
    header, body = rows[0], rows[2:]
    text = " \\\\\n".join(" & ".join(r) for r in body)
    return (
        rf"\begin{{center}}\begin{{tabular}}{{l{'r' * (len(header) - 1)}}}\toprule"
        + "\n"
        + " & ".join(header)
        + " \\\\\n\\midrule\n"
        + text
        + " \\\\\n\\bottomrule\\end{tabular}\\end{center}"
    )


def convert(markdown: str) -> str:
    """The whole document; raises ``ValueError`` on a character it has no LaTeX for."""
    blocks: list[str] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        start = i
        if not line.strip():
            i += 1
        elif match := re.match(r"(#+) (.*)", line):
            blocks.append(rf"\{HEADINGS[len(match[1])]}*{{{inline(match[2])}}}")
            i += 1
        elif line.startswith(">"):
            while i < len(lines) and lines[i].startswith(">"):
                i += 1
            quoted = "\n".join(part[1:].removeprefix(" ") for part in lines[start:i])
            blocks.append("\\begin{quote}\n" + convert(quoted) + "\\end{quote}")
        elif line.startswith("|"):
            while i < len(lines) and lines[i].startswith("|"):
                i += 1
            blocks.append(_table(lines[start:i]))
        elif line.startswith("- "):
            while i < len(lines) and lines[i].startswith("- "):
                i += 1
            items = "\n".join(rf"\item {inline(part[2:])}" for part in lines[start:i])
            blocks.append("\\begin{itemize}\n" + items + "\n\\end{itemize}")
        else:
            while i < len(lines) and lines[i].strip() and not re.match(r"[#>|]|- ", lines[i]):
                i += 1
            # lines of one paragraph stay on lines of their own, as in the file's header
            blocks.append(" \\\\\n".join(inline(part.strip()) for part in lines[start:i]))
    text = "\n\n".join(blocks) + "\n"
    unknown = sorted({c for c in text if ord(c) > 127})
    if unknown:
        raise ValueError(f"no LaTeX for {unknown}")
    return text
