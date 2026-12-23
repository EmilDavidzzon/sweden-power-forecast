"""Every number the text uses, as LaTeX macros in ``generated/numbers.tex``.

Prefixes say where a number comes from, and the linter relies on them:

- ``Live``: official live scores, always next to a number of days;
- ``Bt`` and ``Power``: the backtest; the sentence must contain the word "backtest";
- ``Mkt``: prices in the fixed period of chapter 2;
- ``Ex``: worked examples;
- everything else (``Day``, ``LastDay`` ...): the state of the experiment.

Test results are never macros. They appear only in generated tables and text,
which exist only when the phase allows them.
"""

from __future__ import annotations

import csv
import tomllib
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import numpy as np
import pandas as pd
import yaml

from spf.config import REPO_ROOT
from spf.eval import hypotheses, phase
from spf.models.conformal import first_calibrated_day
from spf.report import examples
from spf.report.data import DESCRIPTIVE_END, DESCRIPTIVE_START, ReportData, daily_means
from spf.report.names import (
    INTERVAL_MODELS,
    MODEL_MACRO,
    ZONE_MACRO,
    ZONES,
    letters,
    model_zone,
)

DASH = "--"  # what a missing value looks like


def rounded(value: float, digits: int) -> float:
    """Rounded to ``digits`` decimals with halves away from zero, as readers expect (22.5 is 23)."""
    exact = Decimal(repr(round(float(value), 10)))  # 0.285 * 100 is 28.499999999999996
    return (
        float(exact.quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)) + 0.0
    )  # no negative zero


def number(value: Any, digits: int = 1, plus: bool = False) -> str:
    """A number for the text: a real minus sign and a thin space between thousands."""
    if value is None or pd.isna(value):
        return DASH
    shown = rounded(value, digits)
    text = f"{abs(shown):,.{digits}f}".replace(",", r"\,")
    sign = r"\ensuremath{-}" if shown < 0 else "+" if plus and shown > 0 else ""
    return sign + text


def percent(value: Any, digits: int = 0) -> str:
    return DASH if value is None or pd.isna(value) else number(100 * float(value), digits) + r"\%"


def day_text(day: date, year: bool = True) -> str:
    return f"{day.day} {day:%B}" + (f" {day.year}" if year else "")


def meta(data: ReportData) -> dict[str, str]:
    """The state of the experiment and its fixed dates."""
    launch = data.launch
    files = data.forecasts
    ok = files[(files["status"] == "ok") & files["on_time"]]

    def day_n(n: int) -> str:
        return day_text(launch + timedelta(days=n - 1))

    return {
        "Day": number(data.day, 0),
        "NDays": number(data.n_days, 0),
        "LaunchDay": day_text(launch),
        "LastDay": day_text(data.last_day),
        "NForecasts": number(len(files), 0),
        "NForecastsOk": number(len(ok), 0),
        "NForecastsNotOk": number(len(files) - len(ok), 0),
        "LedgerRows": number(data.ledger_rows, 0),
        "NModels": number(data.rows["model_id"].nunique(), 0),
        "DayThirtyDate": day_n(phase.DESCRIPTIVE_DAY),
        "DayNinetyDate": day_n(phase.INTERIM_DAY),
        "DayPrimaryDate": day_n(phase.PRIMARY_COMMON_DAYS),
        "DayFinalDate": day_n(phase.FINAL_DAY),
        "FirstCalibratedDate": day_text(first_calibrated_day(launch, data.conformal)),
        "DescStart": day_text(DESCRIPTIVE_START),
        "DescEnd": day_text(DESCRIPTIVE_END),
        "TriggerWorkerDays": number(files[files["source"] == "cf-cron"]["target_day"].nunique(), 0),
    }


def _averages(prefix: str, table: pd.DataFrame) -> dict[str, str]:
    out = {}
    for (model_id, zone), r in table.iterrows():
        if model_id not in MODEL_MACRO:
            continue
        name = model_zone(model_id, zone)
        out |= {
            f"{prefix}Mae{name}": number(r["mae"]),
            f"{prefix}Rmse{name}": number(r["rmse"]),
            f"{prefix}Rmae{name}": number(r["rmae"], 2),
            f"{prefix}Regret{name}": number(r["cheapest_window_regret"]),
            f"{prefix}Hit{name}": percent(r["cheapest_window_hit"]),
            f"{prefix}Direction{name}": percent(r["direction_correct"]),
            f"{prefix}N{name}": number(r["n"], 0),
        }
        if model_id in INTERVAL_MODELS:
            out |= {
                f"{prefix}Pinball{name}": number(r["pinball"], 2),
                f"{prefix}Coverage{name}": percent(r["coverage"]),
                f"{prefix}Width{name}": number(r["interval_width"], 0),
            }
    return out


def _bias(prefix: str, hours: pd.DataFrame) -> dict[str, str]:
    out = {}
    for (model_id, zone), r in daily_means(hours).iterrows():
        name = model_zone(model_id, zone)
        out |= {
            f"{prefix}Bias{name}": number(r["error"]),
            f"{prefix}Above{name}": percent(r["above_p50"]),
        }
        if model_id in INTERVAL_MODELS:
            out |= {
                f"{prefix}BelowLow{name}": percent(r["below_p10"]),
                f"{prefix}AboveHigh{name}": percent(r["above_p90"]),
            }
    return out


def live(data: ReportData) -> dict[str, str]:
    """Live averages since launch, bias, and what Claude's calls cost."""
    calls = data.claude_calls
    truth = data.hours.drop_duplicates(["zone", "target_day", "hour"]).groupby("zone")["y"]
    out = _averages("Live", data.averages) | _bias("Live", data.hours)
    for zone in ZONES:
        out[f"LivePriceMean{ZONE_MACRO[zone]}"] = number(truth.mean()[zone])
        out[f"LivePriceSd{ZONE_MACRO[zone]}"] = number(truth.std()[zone])
    is_calibrated, days = data.calibration_sample
    kind = "calibrated" if is_calibrated else "warm-up"
    return out | {
        "LiveQuantileDays": f"{number(len(days), 0)} {kind} days",
        "LiveClaudeForecasts": number(len(calls), 0),
        "LiveClaudeRetries": number((calls["attempts"] > 1).sum(), 0),
        "LiveClaudeCost": number(calls["cost_usd"].sum(), 2),
        "LiveClaudeCostDay": number(calls["cost_usd"].mean(), 3),
        "LiveClaudeTokensIn": number(calls["input_tokens"].mean(), 0),
        "LiveClaudeTokensOut": number(calls["output_tokens"].mean(), 0),
        "LiveClaudeSeconds": number(calls["seconds"].median(), 0),
    }


def backtest(data: ReportData) -> dict[str, str]:
    """The backtest's averages, bias, shift test, LEAR windows and calibration."""
    report = data.backtest
    out = _averages("Bt", data.backtest_averages) | _bias("Bt", data.backtest_hours)
    run = report["runs"][0]
    out["BtDays"] = number(data.backtest_averages["n"].max(), 0)
    out["BtFirst"] = day_text(date.fromisoformat(run["start"]))
    out["BtLast"] = day_text(date.fromisoformat(run["end"]))
    for r in report["lear_windows"]:
        if r["zone"] == "all":
            w = letters(r["window_days"])
            out[f"BtLearKept{w}"] = number(r["selected_inputs"])
            out[f"BtLearMae{w}"] = number(r["window_mae"])
    for r in report["cqr"]["gbm_v1"]["steady_state"]:
        kind = "Cal" if r["variant"] == "calibrated" else "Raw"
        name = model_zone("gbm_v1", r["zone"])
        out[f"BtCoverage{kind}{name}"] = percent(r["coverage"])
        out[f"BtWidth{kind}{name}"] = number(r["width"], 0)
        out[f"BtPinball{kind}{name}"] = number(r["pinball"], 2)
        out["BtCqrDays"] = number(r["n"], 0) if r["zone"] == "SE3" else out.get("BtCqrDays", DASH)
    for r in report["shift_test"]:
        if r["zone"] == "all":
            out[f"BtShift{MODEL_MACRO[r['model_id']]}"] = percent(r["change"], 1)
    return out


def power(data: ReportData) -> dict[str, str]:
    """The smallest detectable differences for H1 to H4, from the backtest's daily differences."""
    out = {}
    for c, d in backtest_differences(data):
        r = examples.detectable(d, c.two_sided)
        out[f"PowerRegistered{letters(c.id)}"] = number(r.registered)
        out[f"PowerStrictest{letters(c.id)}"] = number(r.strictest)
        out[f"PowerSize{letters(c.id)}"] = percent(r.size)
        out[f"PowerDiff{letters(c.id)}"] = number(float(d.mean()))
    return out


def backtest_differences(data: ReportData) -> list[tuple[hypotheses.Comparison, np.ndarray]]:
    """The backtest's daily loss differences for H1 to H4; H5 was never backtested (hard rule 7)."""
    wide = data.backtest_daily.pivot(
        index="target_day", columns=["zone", "model_id"], values="mae"
    ).sort_index()
    return [
        (c, (wide[(c.zone, c.model_a)] - wide[(c.zone, c.model_b)]).to_numpy())
        for c in hypotheses.COMPARISONS
        if c.confirmatory and c.model_b != "claude_v1"
    ]


def market(data: ReportData) -> dict[str, str]:
    """Facts about prices in the fixed period of chapter 2."""
    prices = data.prices
    wide = prices.pivot(index="hour_start_utc", columns="zone", values="eur_mwh").sort_index()
    out = {
        "MktDays": number(prices["delivery_day"].nunique(), 0),
        "MktHours": number(len(wide), 0),
    }
    for zone in ZONES:
        s, z = wide[zone], ZONE_MACRO[zone]
        daily = prices[prices["zone"] == zone].groupby("delivery_day")["eur_mwh"].mean()
        out |= {
            f"MktMean{z}": number(s.mean()),
            f"MktMedian{z}": number(s.median()),
            f"MktSd{z}": number(s.std()),
            f"MktSkew{z}": number(s.skew()),
            f"MktMax{z}": number(s.max(), 0),
            f"MktMin{z}": number(s.min(), 0),
            f"MktNegative{z}": percent((s < 0).mean(), 1),
            f"MktCorrDay{z}": number(s.autocorr(24), 2),
            f"MktCorrWeek{z}": number(s.autocorr(168), 2),
            f"MktDailyCorr{z}": number(daily.autocorr(1), 2),
        }
    for low, high in (("SE1", "SE2"), ("SE2", "SE3"), ("SE3", "SE4")):
        gap = (wide[high] - wide[low]).abs()
        pair = ZONE_MACRO[low] + ZONE_MACRO[high]
        out[f"MktEqual{pair}"] = percent((gap < 0.01).mean())
        out[f"MktGap{pair}"] = number(gap.mean())
    years = prices["delivery_day"].map(lambda d: d.year)
    for (year, zone), mean in prices.groupby([years, "zone"])["eur_mwh"].mean().items():
        out[f"MktMean{letters(year)}{ZONE_MACRO[zone]}"] = number(mean)
    return out


def example_numbers() -> dict[str, str]:
    """The worked examples (``spf.report.examples``)."""
    merit, point, loss = examples.merit_order(), examples.point_forecasts(), examples.pinball()
    asinh, cqr = examples.transformation(), examples.cqr()
    dm, holm = examples.diebold_mariano(), examples.holm()
    out = {
        "ExMeritDemand": number(merit["demand"], 0),
        "ExMeritPrice": number(merit["price"], 0),
        "ExMeritCalm": number(merit["calm"], 0),
        "ExMeritNorth": number(merit["north"], 0),
        "ExMeritSouth": number(merit["south"], 0),
        "ExMeritIncome": number(merit["congestion_income"], 0),
        "ExMean": number(point["mean"], 0),
        "ExMedian": number(point["median"], 0),
        "ExMaeMean": number(point["mae_of_mean"]),
        "ExMaeMedian": number(point["mae_of_median"]),
        "ExRmseMean": number(point["rmse_of_mean"]),
        "ExRmseMedian": number(point["rmse_of_median"]),
        "ExPinballLow": number(loss["low"], 0),
        "ExPinballHigh": number(loss["high"], 0),
        "ExAsinhSixty": number(asinh["sixty"], 2),
        "ExAsinhSpike": number(asinh["spike"], 2),
        "ExAsinhNegative": number(asinh["negative"], 2),
        "ExAsinhBack": number(asinh["back"], 0),
        "ExAsinhMean": number(asinh["mean"], 0),
        "ExMadFactor": number(asinh["mad_factor"], 4),
        "ExEffectiveLimit": number(examples.effective_days(20_000), 1),
        "ExEffectiveThousand": number(examples.effective_days(1000), 1),
        "ExCqrK": number(cqr["k"], 0),
        "ExCqrQ": number(cqr["q"], 0),
        "ExCqrLow": number(cqr["low"], 0),
        "ExCqrHigh": number(cqr["high"], 0),
        "ExCqrBefore": number(cqr["covered_before"], 0),
        "ExCqrAfter": number(cqr["covered_after"], 0),
        "ExDmMean": number(dm.mean_differential, 0),
        "ExDmStat": number(dm.statistic, 2),
        "ExDmP": number(dm.p_value, 3),
        "ExDmStatHac": number(dm.statistic_hac, 2),
        "ExDmPHac": number(dm.p_value_hac, 3),
        "ExDmLag": number(dm.hac_lag, 0),
        "ExLooksOneSided": percent(examples.false_alarm(examples.CHECKPOINTS), 0),
        "ExLooksFive": percent(examples.false_alarm((1, 2, 3, 4, 5), two_sided=True), 0),
    }
    for n in (56, 84, 364, 728):
        out[f"ExAicStep{letters(n)}"] = number(100 * 2 / n, 1)
    out |= {f"ExHolm{letters(name)}": number(p, 3) for name, p in holm.items()}
    return out


def software() -> list[tuple[str, str]]:
    """The locked version of every package the project names, from ``uv.lock``."""
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    versions = {p["name"]: p.get("version", "") for p in lock["package"]}
    named = project["project"]["dependencies"] + project["dependency-groups"]["report"]
    names = [spec.split(">")[0].split("=")[0].strip() for spec in named]
    return sorted((name, versions[name]) for name in names)


def tuning_rows() -> list[dict[str, str]]:
    """Every setting tried in the two tuning rounds, best first within each round."""
    out = []
    for number_ in (1, 2):
        path = REPO_ROOT / "models" / "gbm_v1" / f"tuning_round{number_}.csv"
        with path.open(newline="", encoding="utf-8") as handle:
            out += [{"round": str(number_)} | row for row in csv.DictReader(handle)]
    return out


def model_configs() -> dict[str, Any]:
    """The frozen GBM and LEAR configurations, for the tables in chapter 7."""
    folder = REPO_ROOT / "config" / "models"
    return {
        name: yaml.safe_load((folder / f"{name}.yaml").read_text(encoding="utf-8"))
        for name in ("gbm_v1", "gbm_adaptive_v1", "lear_v1", "claude_v1")
    }


def all_numbers(data: ReportData) -> dict[str, str]:
    """Every macro, by name."""
    return meta(data) | live(data) | backtest(data) | power(data) | market(data) | example_numbers()


def as_tex(numbers: dict[str, str]) -> str:
    """``\\def`` rather than ``\\newcommand``, so that a note can restore its frozen numbers."""
    for name, value in numbers.items():
        if not (name.isascii() and name.isalpha()) or value in ("", "nan", "None"):
            raise ValueError(f"not a usable number macro: {name} = {value!r}")
    lines = [rf"\def\{name}{{{value}}}" for name, value in sorted(numbers.items())]
    return "% Generated by spf report build. Do not edit.\n" + "\n".join(lines) + "\n"
