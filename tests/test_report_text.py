"""Generated sentences, tables and numbers on made-up scores: facts only, right in every corner."""

import re
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from spf.config import REPO_ROOT
from spf.eval.phase import Phase
from spf.report import markdown, tables, text
from spf.report.names import MODELS, ZONES
from spf.report.numbers import as_tex, number, percent

from .test_hypotheses import LAUNCH

CLAIMS = re.compile(r"signific|prove|outperform|because|p-value|\$p\$|supported", re.I)


def scores(
    maes: dict[str, list[float | None]], zones=ZONES, now: Phase = Phase.DESCRIPTIVE
) -> SimpleNamespace:
    """Daily MAE per model, the same in every zone; None is a day the model was not scored."""
    rows = [
        {"model_id": m, "zone": z, "target_day": LAUNCH + timedelta(days=i), "mae": v}
        for m, values in maes.items()
        for i, v in enumerate(values)
        for z in zones
        if v is not None
    ]
    frame = pd.DataFrame(rows)
    last = frame["target_day"].max()
    return SimpleNamespace(
        rows=frame,
        launch=LAUNCH,
        last_day=last,
        day=(last - LAUNCH).days + 1,
        n_days=frame["target_day"].nunique(),
        phase=now,
        waiting_days=[],
        primary_day=LAUNCH + timedelta(days=179),
    )


def constant(n: int, **change: list[float | None]) -> dict[str, list[float | None]]:
    base = {m: [50.0 - 5 * i] * n for i, m in enumerate(MODELS)}
    return base | change


def test_ranking_and_zones() -> None:
    out = text.accuracy(scores(constant(3)))
    assert out.startswith("On the 3 days when all seven models were scored, Claude has the lowest")
    assert "20.0 EUR/MWh, followed by the ensemble (25.0)" in out
    assert out.endswith("The lowest error in every zone belongs to Claude.")
    assert not CLAIMS.search(out)


def test_changed_ranking_changes_the_sentence() -> None:
    out = text.accuracy(scores(constant(3, lear_v1=[1.0] * 3)))
    assert "LEAR has the lowest mean absolute error" in out and "belongs to LEAR" in out


def test_tie_as_printed_is_called_a_tie() -> None:
    out = text.accuracy(scores(constant(2, claude_v1=[20.01] * 2, ensemble_v1=[19.99] * 2)))
    assert "the ensemble and Claude share the lowest mean absolute error" in out


def test_models_are_not_compared_before_day_30() -> None:
    data = scores(constant(20), now=Phase.START)
    assert "too few to rank" in text.accuracy(data)
    assert "lie between 20.0 and 50.0 EUR/MWh" in text.results(data)
    named = [text.IN_SENTENCE[m] for m in MODELS]
    assert not [name for name in named if name in text.accuracy(data) + text.results(data)]
    assert "not compared" in text.sensitivity(data)


def test_halves_are_rounded_away_from_zero() -> None:
    assert [percent(x) for x in (0.225, 0.175, 0.285)] == [r"23\%", r"18\%", r"29\%"]
    assert number(-0.25) == r"\ensuremath{-}0.3" and number(-0.04) == "0.0"


def test_one_day() -> None:
    data = scores(constant(1))
    assert text.accuracy(data).startswith("On the one day when all seven models were scored")
    assert "delivery days 1 to 1" in text.status(data)


def test_only_common_days_are_ranked() -> None:
    # Claude looks best on its own days, but on the common day it is the worst
    data = scores(constant(3, claude_v1=[90.0, None, None], naive_d7=[50.0, 99.0, 99.0]))
    out = text.accuracy(data)
    assert out.startswith("On the one day") and "Claude (90.0)" in out
    status = text.status(data)
    assert "Six models were scored on all of them," in status and "Claude on 1." in status


def test_model_that_has_ended_or_never_ran() -> None:
    ended = {m: [10.0 + i] for i, m in enumerate(MODELS)}
    ended["claude_v1"] = [None]
    assert text.accuracy(scores(ended)).startswith("On the one day when all six models")
    never = constant(2, claude_v1=[5.0, None], lear_v1=[None, 5.0])
    assert text.accuracy(scores(never)).startswith("There is no day on which every model")


def finding(**change) -> str:
    base = {
        "id": "H1",
        "zone": "SE3",
        "n": 180,
        "model_a": "gbm_v1",
        "model_b": "naive_sd",
        "two_sided": False,
        "mean_differential": -5.0,
        "p_value": 0.001,
        "p_value_holm": 0.005,
        "supported": True,
        "robust": True,
        "confirmatory": True,
    }
    return text._finding(base | change)


def test_findings_name_the_direction() -> None:
    assert finding().startswith("H1 is supported: the mean absolute error of GBM was 5.0 EUR/MWh")
    weak = finding(supported=False, p_value_holm=0.2)
    assert "in the registered direction, but too little to rule out chance" in weak
    wrong = finding(supported=False, p_value_holm=1.0, mean_differential=5.0)
    assert "the error of the similar-day benchmark was 5.0" in wrong
    assert "opposite of the registered direction" in wrong
    assert "only one of the two versions of the test" in finding(robust=False)
    assert "could not be tested" in text._finding(
        {"id": "H5", "n": 10, "model_a": "gbm_v1", "model_b": "claude_v1"}
    )


def test_failed_primary_hypothesis_gives_the_registered_headline() -> None:
    h1 = {
        "id": "H1", "zone": "SE3", "n": 180, "model_a": "gbm_v1", "model_b": "naive_sd",
        "two_sided": False, "mean_differential": 1.0, "p_value": 0.7, "p_value_holm": 1.0,
        "supported": False, "robust": True, "confirmatory": True,
    }  # fmt: skip
    headline = text.headline({"hypotheses": [h1]})
    assert headline.startswith(text.NEGATIVE_HEADLINE)
    assert r"a true difference of \PowerRegisteredHOne{} EUR/MWh" in headline
    registered = (REPO_ROOT / "PREREGISTRATION.md").read_text(encoding="utf-8")
    assert "does not beat a naive benchmark on live Swedish prices" in registered


def checkpoint_result(**change: dict) -> dict:
    """An interim or final result in which every hypothesis passes both versions of the test."""
    family = [
        {"id": f"H{i}", "confirmatory": True, "p_value_holm": 0.01, "p_value_hac_holm": 0.02}
        | change.get(f"H{i}", {})
        for i in range(1, 6)
    ]
    h6 = {"id": "H6", "confirmatory": False, "n": 100, "coverage": 0.8, "in_range": True}
    h6 |= {"bootstrap_interval": None} | change.get("H6", {})
    return {"checkpoint": "final", "alpha": 0.05, "hypotheses": [*family, h6]}


def test_every_checkpoint_says_when_the_two_versions_disagree() -> None:
    assert "not robust" not in text.tests(checkpoint_result())
    out = text.tests(checkpoint_result(H2={"p_value_hac_holm": 0.06}))
    assert "For H2 the two versions of the test disagree, so the result is not robust." in out


def test_rounding_never_contradicts_the_verdict_on_h6() -> None:
    assert "80.0\\% of the hours" in text.tests(checkpoint_result())
    out = text.tests(checkpoint_result(H6={"coverage": 0.85004, "in_range": False}))
    assert "85.004\\% of the hours over 100 days, outside" in out
    assert text._coverage_percent(0.853, False) == "85.3\\%"
    assert text._coverage_percent(0.80, True) == "80\\%"


def test_rounding_never_hides_the_side_of_the_significance_level() -> None:
    assert text._p(0.04996) == "0.04996"
    assert text._p(0.05004) == "0.05004"
    assert text._p(0.0312) == "0.0312"


def test_sensitivity_names_the_pairs_that_change() -> None:
    def pair(i: int, after: float) -> dict:
        every, without = ({"n": 90, "mae_a": a, "mae_b": 17.0} for a in (16.0, after))
        return {"id": f"H{i}", "all_days": every, "without_degraded_days": without}

    # in H4 the order changes too, but not in the numbers the table prints
    pairs = [pair(i, {2: 18.0, 5: 17.1, 4: 17.04}.get(i, 16.5)) for i in range(1, 6)]
    changed = SimpleNamespace(sensitivity=pairs, phase=Phase.INTERIM)
    assert text.sensitivity(changed).endswith("pairs of H2 and H5.")
    same = [pair(i, 16.9) for i in range(1, 6)]
    unchanged = text.sensitivity(SimpleNamespace(sensitivity=same, phase=Phase.PRIMARY))
    assert "does not change" in unchanged and "days of the primary analysis" in unchanged


def test_tables_escape_and_align() -> None:
    body = tables.tabular("lr", [["Model", "MAE (%)"]], [["a_b", "1.0"], [r"\midrule"]])
    assert r"\midrule" in body and r"\midrule \\" not in body
    assert tables.escape("50% of a_b & c") == r"50\% of a\_b \& c"


def test_macros_have_letters_only_and_no_missing_values() -> None:
    assert as_tex({"LiveMaeGbm": "1.0"}).endswith("\\def\\LiveMaeGbm{1.0}\n")
    with pytest.raises(ValueError):
        as_tex({"Live1": "1.0"})
    with pytest.raises(ValueError):
        as_tex({"LiveMae": str(np.nan)})


def _plain(latex: str) -> str:
    """The words of the converted appendix, without mathematical symbols."""
    latex = re.sub(r"\\ensuremath\{[^{}]*\}", " ", latex)
    latex = re.sub(
        r"\\(begin|end)\{\w+\}(\{[lr]+\})?|\\(toprule|midrule|bottomrule|item)", " ", latex
    )
    latex = re.sub(r"\\(sub)*section\*|\\(textbf|emph|code)(?=\{)", " ", latex)
    return " ".join(re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[a-zA-Z]+", " ", latex)))


def test_preregistration_is_printed_word_for_word() -> None:
    source = (REPO_ROOT / "PREREGISTRATION.md").read_text(encoding="utf-8")
    without_urls = re.sub(r"\]\([^)]+\)", "]", source)
    without_urls = without_urls.replace("d\u0304", " ")  # the bar over d is a command in LaTeX
    printed = _plain(markdown.convert(source)).replace(" d ", " ").split()
    words = [w for w in re.findall(r"[A-Za-z0-9]+", without_urls) if w != "d"]
    assert [w for w in printed if w != "d"] == words


def test_markdown_refuses_a_character_it_cannot_print() -> None:
    with pytest.raises(ValueError, match="no LaTeX"):
        markdown.convert("a \u2603 snowman")
