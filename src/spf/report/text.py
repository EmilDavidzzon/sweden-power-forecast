"""Sentences that depend on the live numbers, written to ``generated/text-<name>.tex``.

They state facts and nothing else: which model has the lowest error, in which
zones, over how many days. They never explain. Test results and the word
"supported" appear only when the phase allows them. Rankings use the days on
which every model was scored, so that all averages cover the same days, and
errors that are equal as printed are called equal.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd

from spf.eval import hypotheses, phase
from spf.eval.phase import Phase
from spf.report.data import ReportData
from spf.report.names import MODELS, ZONES
from spf.report.numbers import day_text, number, percent, rounded

IN_SENTENCE = {
    "naive_d7": "the last-week benchmark",
    "naive_sd": "the similar-day benchmark",
    "lear_v1": "LEAR",
    "gbm_v1": "GBM",
    "gbm_adaptive_v1": "the adaptive GBM",
    "ensemble_v1": "the ensemble",
    "claude_v1": "Claude",
}
COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
UNIT = "EUR/MWh"
# PREREGISTRATION.md, "What would count as a negative result"
NEGATIVE_HEADLINE = (
    "This machine-learning setup does not beat a naive benchmark on live Swedish prices."
)


def listing(items: Iterable[str]) -> str:
    """``a, b and c``."""
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def count(n: int, noun: str) -> str:
    word = COUNT[n] if n < len(COUNT) else number(n, 0)
    return f"{word} {noun}" + ("" if n == 1 else "s")


def common_mae(rows: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """MAE per zone (rows) and model (columns) on the days every model was scored, and their number."""
    wide = rows.assign(mae=rows["mae"].astype(float)).pivot(
        index=["target_day", "zone"], columns="model_id", values="mae"
    )
    wide = wide.dropna()
    table = wide.groupby(level="zone").mean()
    table.loc["all"] = table.mean()
    return table, wide.index.get_level_values("target_day").nunique()


def lowest(errors: pd.Series) -> list[str]:
    """The models whose error is the lowest as printed, in the fixed model order."""
    printed = errors.map(lambda error: rounded(error, 1))
    return [m for m in MODELS if m in printed and printed[m] == printed.min()]


def status(data: ReportData) -> str:
    """Which days the record covers and what is missing."""
    span = f"{day_text(data.launch)} to {day_text(data.last_day)}"
    scored_days = (
        "all of them are scored"
        if data.n_days == data.day
        else f"{number(data.n_days, 0)} of these {number(data.day, 0)} days are scored"
    )
    out = [
        f"The record covers delivery days 1 to {number(data.day, 0)} ({span}), and {scored_days}."
    ]
    scored = data.rows.groupby("model_id")["target_day"].nunique()
    full = [m for m in MODELS if scored.get(m, 0) == data.n_days]
    if len(full) == len(MODELS):
        out.append("Every model was scored on every one of them.")
    else:
        rest = [
            f"{IN_SENTENCE[m]} on {number(scored.get(m, 0), 0)}" for m in MODELS if m not in full
        ]
        if full:
            verb = "was" if len(full) == 1 else "were"
            out.append(f"{capital(count(len(full), 'model'))} {verb} scored on all of them,")
            out.append(f"{listing(rest)}.")
        else:
            out.append(f"{capital(listing(rest))} were scored.")
    return " ".join(out)


def accuracy(data: ReportData) -> str:
    """The ranking by MAE over the four zones, and the lowest error in each zone, from day 30."""
    table, n = common_mae(data.rows)
    if n == 0:
        return "There is no day on which every model was scored, so the models are not ranked."
    if data.phase is Phase.START:
        return (
            f"All {count(table.shape[1], 'model')} were scored on {_days(n)}. That is too few to rank "
            "them, and the table is shown without comment until day 30."
        )
    errors = table.loc["all"].sort_values(kind="stable")
    best = lowest(errors)
    verb = "has" if len(best) == 1 else "share"
    first = (
        f"{capital(listing(IN_SENTENCE[m] for m in best))} {verb} the lowest mean absolute error "
        f"averaged over the four zones, {number(errors[best[0]])} {UNIT}"
    )
    others = [f"{IN_SENTENCE[m]} ({number(errors[m])})" for m in errors.index if m not in best]
    days = "On the one day" if n == 1 else f"On the {number(n, 0)} days"
    out = [f"{days} when all {count(table.shape[1], 'model')} were scored, {_lower(first)}"]
    out[0] += f", followed by {listing(others)}." if others else "."
    winners = {z: lowest(table.loc[z]) for z in ZONES}
    if len({tuple(w) for w in winners.values()}) == 1:
        names = listing(IN_SENTENCE[m] for m in winners[ZONES[0]])
        out.append(f"The lowest error in every zone belongs to {names}.")
    else:
        groups: dict[tuple[str, ...], list[str]] = {}
        for zone, models in winners.items():
            groups.setdefault(tuple(models), []).append(zone)
        parts = [
            f"to {listing(IN_SENTENCE[m] for m in models)} in {listing(zones)}"
            for models, zones in groups.items()
        ]
        out.append(f"By zone, the lowest error belongs {listing(parts)}.")
    return " ".join(out)


def _lower(text: str) -> str:
    """Undo a sentence's capital unless it belongs to a name."""
    return text[0].lower() + text[1:] if text.startswith("The ") else text


def waiting(data: ReportData) -> str:
    """Why a checkpoint that has been reached is not shown yet."""
    days = listing(day_text(d) for d in data.waiting_days)
    return f"The next analysis waits for the scores of {days}, which may still come."


def _primary_when(data: ReportData) -> str:
    """When the primary analysis can be made, given the days lost so far."""
    if data.waiting_days and data.phase is Phase.INTERIM:
        return waiting(data)
    return f"It can be made when delivery day {day_text(data.primary_day)} has been scored, at the earliest."


def _coverage_percent(share: float, in_range: bool, digits: int = 0) -> str:
    """The coverage with enough decimals not to contradict the verdict on the registered range."""
    low, high = (100 * x for x in hypotheses.H6_RANGE)
    while digits < 4 and (low <= rounded(100 * share, digits) <= high) != in_range:
        digits += 1
    return percent(share, digits)


def coverage(data: ReportData) -> str:
    """Coverage of GBM's interval in SE3, warm-up and calibrated days apart."""
    rows = data.rows[(data.rows["model_id"] == "gbm_v1") & (data.rows["zone"] == "SE3")]
    calibrated = rows["target_day"].isin(data.calibrated_days)
    warm = rows[~calibrated]
    out = []
    if len(warm):
        out.append(
            f"In SE3, GBM's interval contained {percent(warm['coverage'].astype(float).mean())} of "
            f"the hours over {_days(len(warm))} before calibration started."
        )
    low, high = (percent(x) for x in hypotheses.H6_RANGE)
    h6 = hypotheses.coverage(data.rows, data.launch, data.calibrated_days)
    if h6["n"]:
        side = "inside" if h6["in_range"] else "outside"
        out.append(
            f"Over {_days(h6['n'])} with a calibrated interval, up to day "
            f"{hypotheses.H6_LAST_DAY} at the latest, it contained "
            f"{_coverage_percent(h6['coverage'], h6['in_range'])}. "
            f"That is {side} the range of {low} to {high} registered in H6."
        )
        if data.phase not in (Phase.PRIMARY, Phase.FINAL):
            out.append("H6 is judged in the primary analysis.")
    else:
        out.append("There is no scored day with a calibrated interval yet, so H6 has no data.")
    return " ".join(out)


def _days(n: int) -> str:
    return "one day" if n == 1 else f"{number(n, 0)} days"


def cheapest(data: ReportData) -> str:
    """The cheapest three hours in words a household understands, from day 30."""
    if data.phase is Phase.START:
        return (
            "Table~\\ref{tab:live-cheapest} gives this extra cost for every model. It is shown "
            "without comment until day 30."
        )
    pair = ["gbm_v1", "naive_sd"]
    rows = data.rows[(data.rows["zone"] == "SE3") & data.rows["model_id"].isin(pair)]
    rows = rows[rows.groupby("target_day")["model_id"].transform("nunique") == len(pair)]
    n = rows["target_day"].nunique()
    if n == 0:
        return "GBM and the similar-day benchmark have not been scored on the same day in SE3."
    columns = ["cheapest_window_regret", "cheapest_window_hit"]
    means = rows.astype(dict.fromkeys(columns, float)).groupby("model_id")[columns].mean()
    regret, hit = means[columns[0]], means[columns[1]]
    extra = [
        f"{number(regret[m] / 10, 2)} euro cents per kWh with {IN_SENTENCE[m]}'s forecast"
        for m in pair
    ]
    exact = [f"{percent(hit[m])} of the days" for m in pair]
    return (
        "Take a household in SE3 that charges a car for three hours in a row and lets a forecast "
        f"choose when. Over {_days(n)} it would on average have paid {' and '.join(extra)} more than "
        "with perfect foresight. The forecasts named exactly the right three hours on "
        f"{' and '.join(exact)} in SE3. Taxes and grid fees come on top and do not depend on the choice."
    )


def claude(data: ReportData) -> str:
    """Claude's retries and its cost and, from day 30, its error next to GBM's in SE3."""
    calls = data.claude_calls
    retried = int((calls["attempts"] > 1).sum())
    out = []
    if data.phase is not Phase.START:
        in_zone = data.rows[data.rows["zone"] == "SE3"]
        maes = in_zone.pivot(index="target_day", columns="model_id", values="mae")
        maes = maes[["claude_v1", "gbm_v1"]].dropna().astype(float)
        out.append(
            f"On the {_days(len(maes))} when both were scored in SE3, Claude's mean absolute error "
            f"is {number(maes['claude_v1'].mean())} {UNIT} and GBM's {number(maes['gbm_v1'].mean())}."
        )
    out += [
        f"A second answer was needed in {number(retried, 0)} of {number(len(calls), 0)} runs.",
        f"The live calls have cost {number(calls['cost_usd'].sum(), 2)} US dollars in total.",
    ]
    return " ".join(out)


def _order_changes(r: dict[str, Any]) -> bool:
    """Whether the lower error belongs to the other model without the two days, as printed."""
    if not (r["all_days"]["n"] and r["without_degraded_days"]["n"]):
        return False
    signs = [
        rounded(m["mae_a"], 1) - rounded(m["mae_b"], 1)
        for m in (r["all_days"], r["without_degraded_days"])
    ]
    return signs[0] * signs[1] < 0


def sensitivity(data: ReportData) -> str:
    """Whether leaving out the two degraded days changes the order of any pair, from day 30."""
    days = {
        Phase.INTERIM: "delivery days 1 to 90",
        Phase.PRIMARY: "the days of the primary analysis",
        Phase.FINAL: "the days of the primary analysis",
    }.get(data.phase, "every day so far")
    sample = f"The table covers {days}."
    if data.phase is Phase.START:
        return (
            f"{sample} The models are not compared before day 30, so it is shown without comment."
        )
    changed = [r["id"] for r in data.sensitivity if _order_changes(r)]
    if changed:
        noun = "pair" if len(changed) == 1 else "pairs"
        return (
            f"{sample} Leaving out the two days changes which model has the lower error in the {noun} of "
            f"{listing(changed)}."
        )
    return (
        f"{sample} Leaving out the two days does not change which model has the lower error in any "
        "pair."
    )


# --- the registered hypotheses, only when the phase allows them --------------------


def _p(value: float, alpha: float = 0.05) -> str:
    """A p-value with four decimals, or more where rounding would hide the side of ``alpha``."""
    if value < 0.0001:
        return "below 0.0001"
    digits = 4
    while digits < 10 and value != alpha and rounded(value, digits) == alpha:
        digits += 1
    return number(value, digits)


def _finding(r: dict[str, Any]) -> str:
    """One hypothesis in the primary analysis: supported or not, and by how much."""
    if "p_value" not in r:
        return f"{r['id']} could not be tested, because only {_days(r['n'])} are common to both models."
    a, b = IN_SENTENCE[r["model_a"]], IN_SENTENCE[r["model_b"]]
    d = r["mean_differential"]
    lower, higher = (a, b) if d < 0 else (b, a)
    size = f"{number(abs(d), 1 if rounded(abs(d), 1) else 3)} {UNIT}"
    p = _p(r["p_value_holm"])
    where = f"in {r['zone']} over {_days(r['n'])}"
    if r["supported"]:
        text = (
            f"{r['id']} is supported: the mean absolute error of {lower} was {size} lower than that "
            f"of {higher} {where} (Holm-adjusted $p$ {p})."
        )
    elif r["two_sided"]:
        text = (
            f"{r['id']} is not supported: {where}, the errors of {a} and {b} differed by {size}, "
            f"which is not enough to tell them apart (Holm-adjusted $p$ {p})."
        )
    elif d < 0:
        text = (
            f"{r['id']} is not supported: the error of {lower} was {size} lower than that of {higher} "
            f"{where}, in the registered direction, but too little to rule out chance "
            f"(Holm-adjusted $p$ {p})."
        )
    else:
        text = (
            f"{r['id']} is not supported: {where}, the error of {lower} was {size} lower than that of "
            f"{higher}, which is the opposite of the registered direction (Holm-adjusted $p$ {p})."
        )
    if not r["robust"]:
        text += (
            " The result is not robust: only one of the two versions of the test gives an adjusted "
            "$p$-value below 0.05."
        )
    return text


def _h6(result: dict[str, Any]) -> str:
    r = next(h for h in result["hypotheses"] if h["id"] == "H6")
    if not r["n"]:
        return "H6 has no calibrated days."
    side = "inside" if r["in_range"] else "outside"
    low, high = (percent(x) for x in hypotheses.H6_RANGE)
    text = (
        f"H6: GBM's interval in SE3 contained {_coverage_percent(r['coverage'], r['in_range'], 1)} "
        f"of the hours over {_days(r['n'])}, {side} the registered range of {low} to {high}"
    )
    if r["bootstrap_interval"]:
        ends = " to ".join(percent(x, 1) for x in r["bootstrap_interval"])
        text += (
            f" (95\\% bootstrap interval over days, not registered: {ends}). The interval treats days "
            "as independent and is therefore probably too narrow"
        )
    return text + "."


def _agree(r: dict[str, Any], alpha: float) -> bool:
    """Whether the standard and the HAC version give the same answer after Holm (amendment 3)."""
    return (r["p_value_holm"] < alpha) == (r["p_value_hac_holm"] < alpha)


def tests(result: dict[str, Any]) -> str:
    """What a checkpoint shows. Conclusions are drawn in the primary analysis only."""
    family = [r for r in result["hypotheses"] if r["confirmatory"]]
    if result["checkpoint"] == Phase.PRIMARY:
        return "\n\n".join([*(_finding(r) for r in family), _h6(result)])
    below = [r["id"] for r in family if r.get("p_value_holm", 1.0) < result["alpha"]]
    text = f"The Holm-adjusted $p$-value is below 0.05 for {listing(below)}" if below else (
        "No Holm-adjusted $p$-value is below 0.05"
    )  # fmt: skip
    fragile = [r["id"] for r in family if "p_value_holm" in r and not _agree(r, result["alpha"])]
    if fragile:
        ending = "result is" if len(fragile) == 1 else "results are"
        text += (
            f". For {listing(fragile)} the two versions of the test disagree, so the {ending} "
            "not robust"
        )
    closing = {
        Phase.INTERIM: "This is an interim look and no conclusion is drawn from it.",
        Phase.FINAL: "These results stand next to the conclusions of the primary analysis and do "
        "not replace them.",
    }[Phase(result["checkpoint"])]
    return f"{text}. {closing}\n\n{_h6(result)}"


def headline(primary: dict[str, Any]) -> str:
    """The primary endpoint in one or two sentences, with the registered wording if H1 fails."""
    h1 = next(r for r in primary["hypotheses"] if r["id"] == "H1")
    if h1.get("supported"):
        return _finding(h1)
    return (
        f"{NEGATIVE_HEADLINE} {_finding(h1)} Judging by the backtest, a true difference of "
        f"\\PowerRegisteredHOne{{}} {UNIT} would have been found with 80\\% probability "
        "without Holm's correction, and one of \\PowerStrictestHOne{} in its strictest step."
    )


def results(data: ReportData) -> str:
    """The results paragraph of the abstract."""
    table, n = common_mae(data.rows)
    if n == 0:
        return "No day has been scored for every model yet."
    errors = table.loc["all"].sort_values(kind="stable")
    best = lowest(errors)
    spread = (
        f"mean absolute errors over the four zones range from {number(errors.iloc[0])} "
        f"({listing(IN_SENTENCE[m] for m in best)}) to {number(errors.iloc[-1])} {UNIT} "
        f"({IN_SENTENCE[errors.index[-1]]})"
    )
    if data.phase in (Phase.PRIMARY, Phase.FINAL):
        return (
            f"{headline(data.tests['primary'])} Over the {number(n, 0)} days when all models have "
            f"been scored so far, {spread}."
        )
    if data.phase is Phase.START:
        spread = (
            f"mean absolute errors over the four zones lie between {number(errors.iloc[0])} and "
            f"{number(errors.iloc[-1])} {UNIT}"
        )
    caution = {
        Phase.START: "It is too early to compare the models",
        Phase.DESCRIPTIVE: "These are averages only, and nothing has been tested",
        Phase.INTERIM: "An interim look at the first 90 days is reported without conclusions",
    }[data.phase]
    return (
        f"After {_days(n)} on which every model was scored, {spread}. {caution}. The registered analysis "
        f"comes after 180 common days. {_primary_when(data)}"
    )


def conclusion(data: ReportData) -> str:
    """The whole of chapter 11 that depends on the phase."""
    if not data.phase.checkpoints or data.phase is Phase.INTERIM:
        looked = (
            " The interim look in Section~\\ref{sec:hypotheses} does not change that."
            if data.phase is Phase.INTERIM
            else ""
        )
        return (
            f"There is no conclusion yet.{looked} The registered analysis uses the first 180 days on "
            f"which both GBM and the similar-day benchmark are scored in SE3. "
            f"{_primary_when(data)} Until then the tables in "
            "Chapter~\\ref{ch:live} are descriptive."
        )
    primary = data.tests["primary"]
    family = [r for r in primary["hypotheses"] if r["confirmatory"]]
    others = " ".join(_finding(r) for r in family if r["id"] != "H1")
    text = f"{headline(primary)}\n\n{others}\n\n{_h6(primary)}"
    if data.phase is Phase.FINAL:
        text += (
            "\n\nThe analysis was repeated on delivery days 1 to 365. "
            + tests(data.tests["final"]).split("\n\n")[0]
        )
    return text


def all_texts(data: ReportData) -> dict[str, str]:
    """Every generated text by name."""
    out = {
        "phase": phase.describe(data.phase, data.day),
        "status": status(data),
        "accuracy": accuracy(data),
        "coverage": coverage(data),
        "cheapest": cheapest(data),
        "claude": claude(data),
        "sensitivity": sensitivity(data),
        "results": results(data),
        "conclusion": conclusion(data),
    }
    for checkpoint in data.phase.checkpoints:
        out[f"tests-{checkpoint}"] = tests(data.tests[checkpoint])
    return out
