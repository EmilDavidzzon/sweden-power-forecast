"""The report's linter finds planted mistakes and accepts correct text."""

import pytest

from spf.eval.phase import Phase
from spf.report import lint


def rules(findings) -> list[str]:
    return [f.rule for f in findings]


def live(line: str) -> list[str]:
    return rules(lint.check_live("09-live.tex", line))


def prose(line: str, tests_allowed: bool = False) -> list[str]:
    return rules(lint.check_text("04-theory.tex", line, tests_allowed))


def test_typed_number_in_a_live_chapter() -> None:
    assert live("GBM's error is 27.7 so far.") == ["typed number"]
    assert live(r"GBM's error is \LiveMaeGbmSEthree{} in SE3, P50, H1, 2026.") == []
    assert live(r"See Table~\ref{tab:x1} and \input{generated/tab-1}.") == []
    assert live("The interval aims at 80\\%. % static-ok") == []


@pytest.mark.parametrize(
    "line",
    ["LEAR leads in every zone.", "The ensemble is ahead of GBM.", "Claude has a higher error."],
)
def test_claim_about_models_in_words(line) -> None:
    assert "comparison of models" in live(line)


def test_comparison_without_models_is_fine() -> None:
    assert live("A lower error is better.") == []


@pytest.mark.parametrize(
    "line", ["the test gives p = 0.03", "$p$ < 0.05 here", "a p-value of 0.01", "$p<0.001$"]
)
def test_early_p_value(line) -> None:
    assert prose(line) == ["p-value before day 90"]
    assert prose(line, tests_allowed=True) == []


def test_wording() -> None:
    assert prose("a robust result") == []
    assert prose("We delve into prices.") == ["wording", "first person plural"]
    assert prose("a \u2014 b") == ["em dash"] and prose("a --- b") == ["em dash"]
    assert prose("2024--2026") == []
    assert prose("% TODO later") == ["leftover marker"]
    assert prose("the normalized price") == ["American spelling"]
    assert prose(r"The MAE is \BtMaeGbmSEthree.") == ["backtest number without the word"]
    assert prose(r"In the backtest the MAE is \BtMaeGbmSEthree.") == []


def test_the_report_has_sections_and_no_chapters() -> None:
    def found(line: str) -> list[str]:
        return [f.text for f in lint.check_chapter("09-live.tex", line)]

    assert found("Every other chapter can wait.") == ["chapter"]
    assert found(r"See Chapter~\ref{ch:live}.") == ["Chapter"]
    assert found(r"Chapters~\ref{ch:data} to~\ref{ch:models}") == ["Chapters"]
    assert found(r"\emph{chapter}") == ["chapter"]
    for command in (
        r"\chapter{Theory}",
        r"\chapter*{Abstract}",
        r"\addcontentsline{toc}{chapter}{Abstract}",
        r"\newtheorem{theorem}{Theorem}[chapter]",
        r"\input{chapters/04-theory}",
        r"\citep[chapter 3]{vovk2005algorithmic}",
        r"See Section~\ref{ch:live}. % the old chapter 9",
    ):
        assert found(command) == [], command


def test_references_citations_and_audit() -> None:
    files = {"a.tex": r"\label{sec:x} \ref{sec:x} \ref{sec:y} \citep{lago} \citet{nobody}"}
    bib = "@article{lago,\n title={A}}\n@article{unused,\n title={B}}"
    found = [(f.rule, f.text) for f in lint.check_references(files, bib, "| `lago` |")]
    assert found == [
        ("undefined reference", "sec:y"),
        ("undefined citation", "nobody"),
        ("never cited", "unused"),
        ("source not in the audit", "unused"),
    ]


def test_undefined_macro() -> None:
    files = {"a.tex": "\\LiveMaeGbm{} and \\LiveMaeNobody{} % \\LiveMaeComment"}
    assert [f.text for f in lint.check_macros(files, {"LiveMaeGbm"})] == ["\\LiveMaeNobody"]


def test_no_test_result_in_generated_files_before_day_90(tmp_path) -> None:
    (tmp_path / "tab-tests-interim.tex").write_text("0.01", encoding="utf-8")
    (tmp_path / "text-accuracy.tex").write_text("Holm-adjusted", encoding="utf-8")
    (tmp_path / "tab-backtest-power.tex").write_text("strictest Holm step", encoding="utf-8")
    assert len(list(lint.check_generated(tmp_path, Phase.DESCRIPTIVE))) == 2
    assert list(lint.check_generated(tmp_path, Phase.INTERIM)) == []
