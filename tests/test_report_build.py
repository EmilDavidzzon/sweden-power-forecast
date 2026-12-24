"""The report builds in every phase from simulated data, and shows only what the phase allows.

Needs the ``report`` dependency group; the PDF itself also needs pdfLaTeX. Both are
installed in ``report.yml``. Without them these tests are skipped.
"""

import re
import shutil
import subprocess
import sys
from datetime import timedelta

import pytest

from spf.eval.phase import Phase
from spf.report.simulate import PHASE_DAYS, write_record

pytest.importorskip("matplotlib")

from spf.report import build, figures, lint, tables, text
from spf.report.data import ReportData

REACHED = {
    "start": [],
    "descriptive": [],
    "interim": ["interim"],
    "primary": ["primary"],
    "final": ["primary", "final"],
}


@pytest.fixture(scope="module", params=list(PHASE_DAYS))
def simulated(request, tmp_path_factory) -> ReportData:
    root = tmp_path_factory.mktemp(f"record-{request.param}")
    data = ReportData(write_record(root, PHASE_DAYS[request.param]), simulated=True)
    assert data.phase == Phase(request.param)
    return data


def test_only_reached_checkpoints_appear(simulated) -> None:
    names = {n.removeprefix("tests-") for n in tables.all_tables(simulated) if "tests-" in n}
    assert names == set(REACHED[simulated.phase])
    texts = text.all_texts(simulated)
    assert {n.removeprefix("tests-") for n in texts if "tests-" in n} == names
    everything = " ".join(texts.values())
    if not simulated.phase.tests_allowed:
        assert "Holm" not in everything and "supported" not in everything
    if simulated.phase in (Phase.START, Phase.DESCRIPTIVE, Phase.INTERIM):
        assert texts["conclusion"].startswith("There is no conclusion yet.")
    else:
        assert "H1 is" in texts["conclusion"]
        assert texts["conclusion"].split("\n\n")[-len(names)].startswith("H6")


def test_no_generated_text_says_chapter(simulated) -> None:
    generated = text.all_texts(simulated) | tables.all_tables(simulated)
    assert [f for n, t in generated.items() for f in lint.check_chapter(n, t)] == []


def test_no_sentence_compares_two_models_before_day_30(simulated) -> None:
    names = ("accuracy", "cheapest", "claude", "sensitivity", "results")
    early = simulated.phase is Phase.START
    texts = text.all_texts(simulated)
    assert ("GBM" in " ".join(texts[n] for n in names)) is not early


def test_sensitivity_uses_the_days_of_the_analysis_it_belongs_to(simulated) -> None:
    n = simulated.sensitivity[0]["all_days"]["n"]
    if simulated.phase.checkpoints:
        result = simulated.tests[simulated.phase.checkpoints[0]]
        assert n == next(h for h in result["hypotheses"] if h["id"] == "H1")["n"]
    else:
        assert n == int(simulated.averages.loc[("gbm_v1", "SE3"), "n"])


def test_report_stays_one_step_back_while_a_checkpoint_waits(tmp_path) -> None:
    data = ReportData(write_record(tmp_path, PHASE_DAYS["primary"]), simulated=True)
    waiting = {"checkpoint": "primary", "waiting_for": ["2027-05-01"]}
    data.__dict__["summary"] = data.summary | {"tests": [waiting]}
    assert data.phase is Phase.INTERIM
    assert list(data.tests) == ["interim"]
    shown = build.hypotheses_tex(data)
    assert "Interim look" in shown and "waits for the scores of 1 May 2027" in shown
    assert "waits for the scores of 1 May 2027" in text.results(data)


def test_a_lost_day_moves_the_primary_analysis(simulated) -> None:
    """The simulated record lacks one day, for good once the scoring job no longer looks for it."""
    lost = 0 if simulated.phase is Phase.START else 1
    assert simulated.primary_day == simulated.launch + timedelta(days=179 + lost)
    if simulated.phase in (Phase.DESCRIPTIVE, Phase.INTERIM):
        assert "3 June 2027" in text.conclusion(simulated)


@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="needs pdfLaTeX")
def test_pdf_builds_without_problems(simulated, tmp_path) -> None:
    built = build.build(simulated, tmp_path / "report")
    assert built.problems == []
    assert built.pages > 40
    generated = {p.name for p in (tmp_path / "report" / "generated").glob("fig-*.pdf")}
    over_time = {f"fig-{f.__name__.replace('_', '-')}.pdf" for f in figures.FROM_DAY_30}
    if simulated.phase is Phase.START:
        assert not over_time & generated
    else:
        assert over_time <= generated


@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="needs pdfLaTeX")
def test_broken_chapter_stops_the_report_with_a_clear_message(tmp_path) -> None:
    folder = tmp_path / "report"
    folder.mkdir()
    (folder / "main.tex").write_text(
        "\\documentclass{article}\\begin{document}\n\\brokenmacro\n\\end{document}\n",
        encoding="utf-8",
    )
    with pytest.raises(build.BuildError, match=r"main\.tex:2: Undefined control sequence"):
        build.compile_pdf(folder, build.datetime.now(build.UTC))


def test_listing_wraps_after_a_comma_and_loses_nothing() -> None:
    line = ",".join(f"{i}.25" for i in range(60))
    wrapped = build._listing(line)
    assert max(map(len, wrapped.splitlines())) <= build.WRAP
    assert re.sub(r"\n\s*", "", wrapped) == line


def test_log_problems() -> None:
    log = "LaTeX Warning: Reference `a' on page 1 undefined\nOverfull \\hbox (12.5pt too wide)\n"
    log += "Overfull \\hbox (2.0pt too wide)\n"
    assert build.log_problems(log) == ["Reference `a' on page 1 undefined", "overfull hbox: 12.5pt"]


def test_the_pipeline_does_not_need_the_report_packages() -> None:
    """Forecast and score jobs install neither matplotlib nor LaTeX."""
    code = "import sys, spf.cli, spf.site.build; assert 'matplotlib' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
