"""Every table of the report as a LaTeX ``tabular``, written to ``generated/tab-<name>.tex``.

Captions are written by hand in the chapters. Live and backtest numbers never
share a table. Numbers have a fixed number of decimals per column, so that
right-aligned columns line up.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

import pandas as pd

from spf.config import REPO_ROOT
from spf.eval.reports import exclusions
from spf.models import lear, registry
from spf.report import examples, numbers
from spf.report.data import ReportData, daily_means
from spf.report.names import INTERVAL_MODELS, MODEL_TEXT, MODELS, ZONE_MACRO, ZONES
from spf.report.numbers import DASH, day_text, number, percent

ALL = "Mean"
RULE = [r"\midrule"]  # a row that is only a rule
REPLAY_FILE = REPO_ROOT / "reports" / "audit" / "2026-12-23-replay-all.json"

Row = list[str]


def escape(text: str) -> str:
    """Plain text made safe for LaTeX."""
    for char in "&%$#_{}":
        text = text.replace(char, "\\" + char)
    return text


def code(text: str) -> str:
    return rf"\code{{{escape(text)}}}"


def _line(row: Row) -> str:
    """A row of cells; a single cell is a rule and stands alone."""
    return row[0] if len(row) == 1 else " & ".join(row) + r" \\"


def tabular(columns: str, header: list[Row], rows: Iterable[Row], long: bool = False) -> str:
    """A booktabs table; ``long`` breaks over pages and repeats its header."""
    head = "\n".join(_line(h) for h in header)
    body = "\n".join(_line(r) for r in rows)
    if long:
        return (
            rf"\begin{{longtable}}{{{columns}}}" + "\n\\longtablecaption\n"
            "\\toprule\n" + head + "\n\\midrule\n\\endfirsthead\n"
            "\\toprule\n"
            + head
            + "\n\\midrule\n\\endhead\n\\bottomrule\n\\endfoot\n"
            + body
            + "\n\\end{longtable}\n"
        )
    return (
        rf"\begin{{tabular}}{{{columns}}}" + "\n\\toprule\n" + head + "\n\\midrule\n" + body + "\n"
        "\\bottomrule\n\\end{tabular}\n"
    )


def _spanning(first: str, groups: list[tuple[str, int]]) -> list[Row]:
    """A header row with group names over several columns, and the thin rules under them."""
    cells, rules, column = [first], [], 2
    for name, width in groups:
        cells.append(rf"\multicolumn{{{width}}}{{c}}{{{name}}}")
        if name:
            rules.append(rf"\cmidrule(lr){{{column}-{column + width - 1}}}")
        column += width
    return [cells, ["".join(rules)]]


def _models(table: pd.DataFrame) -> list[str]:
    present = set(table.index.get_level_values("model_id"))
    return [m for m in MODELS if m in present]


def accuracy(table: pd.DataFrame) -> str:
    """MAE per zone, their mean, rMAE and the number of days."""
    rows = []
    for m in _models(table):
        r = table.loc[m]
        rows.append(
            [MODEL_TEXT[m]]
            + [number(r.loc[z, "mae"]) for z in (*ZONES, "all")]
            + [number(r.loc["all", "rmae"], 2), number(r.loc["all", "n"], 0)]
        )
    return tabular("lrrrrrrr", [["Model", *ZONES, ALL, "rMAE", "Days"]], rows)


def spread(rows: pd.DataFrame, zone: str) -> str:
    """How much one model's daily errors vary, in one zone. Never a difference between models."""
    out = []
    for m in MODELS:
        d = rows[(rows["model_id"] == m) & (rows["zone"] == zone)]
        if d.empty:
            continue
        mae = d["mae"].astype(float)
        worst = d.loc[mae.idxmax(), "target_day"]
        out.append(
            [
                MODEL_TEXT[m],
                number(mae.mean()),
                number(mae.median()),
                number(mae.std() if len(mae) > 1 else None),
                number(d["rmse"].astype(float).mean()),
                number(mae.max()),
                day_text(worst),
                number(len(mae), 0),
            ]
        )
    header = ["Model", "Mean", "Median", "Std.\\ dev.", "RMSE", "Worst", "Worst day", "Days"]
    return tabular("lrrrrrlr", [header], out)


def bias(hours: pd.DataFrame) -> str:
    """Mean error and the share of hours above P50, per model and zone."""
    table = daily_means(hours)
    rows = [
        [MODEL_TEXT[m]]
        + [number(table.loc[(m, z), "error"]) for z in ZONES]
        + [percent(table.loc[(m, z), "above_p50"]) for z in ZONES]
        + [number(table.loc[m, "days"].max(), 0)]
        for m in _models(table)
    ]
    header = _spanning("", [("Mean error (EUR/MWh)", 4), ("Hours above P50", 4)])
    header[0].append("")
    return tabular("lrrrrrrrrr", [*header, ["Model", *ZONES, *ZONES, "Days"]], rows)


def _interval_rows(frame: pd.DataFrame, label: str) -> list[Row]:
    """Coverage and misses on each side per model and zone."""
    table = daily_means(frame)
    rows = []
    for m in (m for m in _models(table) if m in INTERVAL_MODELS):
        for z in ZONES:
            r = table.loc[(m, z)]
            rows.append(
                [
                    f"{MODEL_TEXT[m]}{label}" if z == ZONES[0] else "",
                    z,
                    percent(1 - r["below_p10"] - r["above_p90"]),
                    percent(r["below_p10"]),
                    percent(r["above_p90"]),
                    number(r["width"], 0),
                    number(r["days"], 0),
                ]
            )
        rows.append(RULE)
    return rows


INTERVAL_HEADER = ["Model", "Zone", "Inside", "Below P10", "Above P90", "Width", "Days"]


def live_intervals(data: ReportData) -> str:
    """Live coverage; the GBMs' days before and after calibration are never blended."""
    hours = data.hours
    calibrated = hours["target_day"].isin(data.calibrated_days)
    trees = hours["model_id"].isin(("gbm_v1", "gbm_adaptive_v1"))
    rows = _interval_rows(hours[trees & ~calibrated], ", warm-up")
    if (trees & calibrated).any():
        rows += _interval_rows(hours[trees & calibrated], ", calibrated")
    rows += _interval_rows(hours[hours["model_id"] == "claude_v1"], "")
    return tabular("llrrrrr", [INTERVAL_HEADER], rows[:-1])


def cheapest(table: pd.DataFrame) -> str:
    """The cheapest three hours: extra cost, exact hits, and whether tomorrow is dearer."""
    rows = []
    for m in _models(table):
        r = table.loc[m]
        naive = m in ("naive_d7", "naive_sd")
        rows.append(
            [MODEL_TEXT[m]]
            + [number(r.loc[z, "cheapest_window_regret"]) for z in (*ZONES, "all")]
            + [
                percent(r.loc["all", "cheapest_window_hit"]),
                "n/a" if naive else percent(r.loc["all", "direction_correct"]),
                number(r.loc["all", "n"], 0),
            ]
        )
    header = ["Model", *ZONES, ALL, "Exact hit", "Direction", "Days"]
    return tabular("lrrrrrrrr", [header], rows)


def status(data: ReportData) -> str:
    """Forecast files per model: how many exist, are usable, were on time and are scored."""
    files, scored = data.forecasts, data.rows.drop_duplicates(["model_id", "target_day"])
    rows = []
    for m in MODELS:
        f = files[files["model_id"] == m]
        ok = f["status"] == "ok"
        rows.append(
            [
                MODEL_TEXT[m],
                code(m),
                number(len(f), 0),
                number(ok.sum(), 0),
                number((ok & f["on_time"]).sum(), 0),
                number((scored["model_id"] == m).sum(), 0),
            ]
        )
    header = ["Model", "Version", "Files", "Usable", "On time", "Scored days"]
    return tabular("llrrrr", [header], rows)


def live_prices(data: ReportData) -> str:
    """The prices the live forecasts met."""
    truth = data.hours.drop_duplicates(["zone", "target_day", "hour"]).groupby("zone")["y"]
    rows = [
        [
            z,
            *(number(v) for v in (truth.mean()[z], truth.median()[z], truth.std()[z])),
            *(number(v) for v in (truth.min()[z], truth.max()[z])),
        ]
        for z in ZONES
    ]
    return tabular("lrrrrr", [["Zone", "Mean", "Median", "Std.\\ dev.", "Min", "Max"]], rows)


def _pair(r: dict[str, Any]) -> str:
    return f"{MODEL_TEXT[r['model_a']]} / {MODEL_TEXT[r['model_b']]}"


def sensitivity(data: ReportData) -> str:
    """Amendment 4: the MAEs of H1 to H5 with and without the two degraded days."""
    rows = []
    for r in data.sensitivity:
        every, without = r["all_days"], r["without_degraded_days"]
        rows.append(
            [
                r["id"],
                _pair(r),
                r["zone"],
                f"{number(every['mae_a'])} / {number(every['mae_b'])}",
                number(every["n"], 0),
                f"{number(without['mae_a'])} / {number(without['mae_b'])}",
                number(without["n"], 0),
            ]
        )
    header = _spanning("", [("", 2), ("Every official day", 2), ("Without the two days", 2)])
    names = ["", "Pair (A / B)", "Zone", "MAE A / B", "Days", "MAE A / B", "Days"]
    return tabular("lllrrrr", [*header, names], rows)


def tests(result: dict[str, Any]) -> str:
    """H1 to H5 and H7 at one checkpoint. Exists only once the checkpoint has been reached."""

    def p(value: float | None) -> str:
        return DASH if value is None else r"$<$0.0001" if value < 0.0001 else number(value, 4)

    rows = []
    for r in result["hypotheses"]:
        if r["id"] == "H6":
            continue
        rows.append(
            [
                r["id"],
                _pair(r),
                r["zone"],
                number(r.get("mean_differential")),
                number(r.get("statistic"), 2),
                *(p(r.get(f"p_value{x}")) for x in ("", "_holm", "_hac", "_hac_holm")),
                number(r["n"], 0),
            ]
        )
    header = _spanning("", [("", 3), ("Standard statistic", 3), ("HAC", 2)])
    header[0].append("")
    names = ["", "Pair (A / B)", "Zone", "$\\bar d$", "DM", "$p$", "Holm", "$p$", "Holm", "Days"]
    return tabular("lllrrrrrrr", [*header, names], rows)


def monthly(table: dict[str, list[dict[str, Any]]]) -> str:
    """MAE per month, model and zone."""
    rows = []
    for month, records in table.items():
        by_key = {(r["model_id"], r["zone"]): r for r in records}
        for i, m in enumerate(m for m in MODELS if (m, "all") in by_key):
            cells = [number(by_key[(m, z)]["mae"]) for z in (*ZONES, "all")]
            days = number(by_key[(m, "all")]["n"], 0)
            rows.append([month if i == 0 else "", MODEL_TEXT[m], *cells, days])
        rows.append(RULE)
    header = ["Month", "Model", *ZONES, ALL, "Days"]
    return tabular("llrrrrrr", [header], rows[:-1], long=True)


def full_results(table: pd.DataFrame) -> str:
    """Every metric per model and zone."""
    rows = []
    for m in _models(table):
        for z in (*ZONES, "all"):
            r = table.loc[(m, z)]
            rows.append(
                [
                    MODEL_TEXT[m] if z == ZONES[0] else "",
                    ALL if z == "all" else z,
                    *(number(r[k]) for k in ("mae", "rmse", "daily_mean_error")),
                    *(number(r[k], 2) for k in ("rmae", "pinball")),
                    percent(r["coverage"]),
                    number(r["interval_width"], 0),
                    number(r["cheapest_window_regret"]),
                    number(r["n"], 0),
                ]
            )
        rows.append(RULE)
    header = ["Model", "Zone", "MAE", "RMSE", "DME", "rMAE", "Pinball", "Cov."]
    header += ["Width", "Regret", "Days"]
    return tabular("llrrrrrrrrr", [header], rows[:-1], long=True)


# --- the backtest, always labelled in the caption ------------------------------


def backtest_shift(data: ReportData) -> str:
    rows = [
        [
            MODEL_TEXT[r["model_id"]],
            number(r["mae_live"]),
            number(r["mae_shifted"]),
            percent(r["change"], 1),
            number(r["n"], 0),
        ]
        for r in data.backtest["shift_test"]
        if r["zone"] == "all"
    ]
    header = ["Model", "Normal weather", "Weather one day older", "Change", "Zone-days"]
    return tabular("lrrrr", [header], rows)


def backtest_lear_windows(data: ReportData) -> str:
    """What each estimation window keeps and how well it does alone, over the four zones."""
    rows = [
        [
            number(r["window_days"], 0),
            number(100 * 2 / r["window_days"], 1),
            number(r["selected_inputs"]),
            number(r["window_mae"]),
            number(r["lear_v1_mae"]),
            number(r["n"], 0),
        ]
        for r in data.backtest["lear_windows"]
        if r["zone"] == "all"
    ]
    header = ["Window", "Required rise", "Inputs kept", "MAE alone", "MAE LEAR", "Zone-days"]
    return tabular("rrrrrr", [header], rows)


def backtest_cqr(data: ReportData) -> str:
    """GBM's interval in the backtest before and after calibration."""
    table = pd.DataFrame(data.backtest["cqr"]["gbm_v1"]["steady_state"])
    table = table.set_index(["variant", "zone"])
    rows = []
    for z in (*ZONES, "all"):
        cells = []
        for variant in ("uncalibrated", "calibrated"):
            r = table.loc[(variant, z)]
            cells += [percent(r["coverage"]), number(r["width"], 0), number(r["pinball"], 2)]
        days = table.loc[("calibrated", "SE1" if z == "all" else z), "n"]
        rows.append([ALL if z == "all" else z, *cells, number(days, 0)])
    header = _spanning("", [("Uncalibrated", 3), ("Calibrated", 3)])
    header[0].append("")
    three = ["Inside", "Width", "Pinball"]
    return tabular("lrrrrrrr", [*header, ["Zone", *three, *three, "Days"]], rows)


def power(data: ReportData) -> str:
    """The smallest detectable difference for H1 to H4, from backtest differences only."""
    rows = []
    for c, d in numbers.backtest_differences(data):
        r = examples.detectable(d, c.two_sided)
        n = examples.POWER_DAYS
        stretches = [
            examples.detectable(d[i : i + n], c.two_sided).registered for i in range(len(d) - n + 1)
        ]
        rows.append(
            [c.id, number(float(d.mean())), number(r.sd), number(r.ratio)]
            + [number(v) for v in (r.standard, r.hac, r.registered, r.strictest)]
            + [f"{number(min(stretches))} to {number(max(stretches))}", percent(r.size)]
        )
    header = ["", r"$\bar d$", "SD", r"$\hat\omega^2/\gamma_0$", "Indep.", "HAC"]
    header += ["Registered", "Strictest", "Range", "Size"]
    return tabular("lrrrrrrrrr", [header], rows)


# --- the market, the models and the software -----------------------------------


def market(data: ReportData) -> str:
    m = numbers.market(data)
    columns = ("Mean", "Median", "Sd", "Skew", "Min", "Max", "Negative", "CorrDay", "CorrWeek")
    rows = [[z, *(m[f"Mkt{c}{ZONE_MACRO[z]}"] for c in columns)] for z in ZONES]
    header = ["Zone", "Mean", "Median", "Std.\\ dev.", "Skewness", "Min", "Max", "Negative"]
    return tabular("lrrrrrrrrr", [[*header, r"$r_{24}$", r"$r_{168}$"]], rows)


FEATURE_TEXT = {
    "canonical_hour": ("Delivery hour, 0 to 23", ""),
    "weekday": ("Day of the week", ""),
    "month": ("Month", ""),
    "doy_sin": ("Day of the year, sine", ""),
    "doy_cos": ("Day of the year, cosine", ""),
    "is_holiday": ("Public holiday, Midsummer Eve or Christmas Eve", "0/1"),
    "is_bridge_day": ("Working day between a holiday and a weekend", "0/1"),
    "is_day_before_holiday": ("Day before such a holiday", "0/1"),
    "price_d1": ("Price, same hour, one day before", "EUR/MWh"),
    "price_d2": ("Price, same hour, two days before", "EUR/MWh"),
    "price_d7": ("Price, same hour, one week before", "EUR/MWh"),
    "d1_mean": ("Mean price of the day before", "EUR/MWh"),
    "d1_min": ("Lowest price of the day before", "EUR/MWh"),
    "d1_max": ("Highest price of the day before", "EUR/MWh"),
    "d1_std": ("Spread of prices within the day before", "EUR/MWh"),
    "d7_mean": ("Mean price one week before", "EUR/MWh"),
    "d7_min": ("Lowest price one week before", "EUR/MWh"),
    "d7_max": ("Highest price one week before", "EUR/MWh"),
    "d7_std": ("Spread of prices within the day one week before", "EUR/MWh"),
    "mean_d1_SE1": ("Mean price of the day before in SE1", "EUR/MWh"),
    "mean_d1_SE2": ("Mean price of the day before in SE2", "EUR/MWh"),
    "mean_d1_SE3": ("Mean price of the day before in SE3", "EUR/MWh"),
    "mean_d1_SE4": ("Mean price of the day before in SE4", "EUR/MWh"),
    "temp": ("Forecast temperature, zone index", r"\textdegree C"),
    "wind": ("Forecast wind speed at 100 m, zone index", "m/s"),
    "wind3": ("Cube of the wind index, wind capped at 25 m/s", r"m\textsuperscript{3}/s\textsuperscript{3}"),
    "solar_SE3": ("Forecast solar radiation at the cities of SE3", r"W/m\textsuperscript{2}"),
    "solar_SE4": ("Forecast solar radiation in SE4", r"W/m\textsuperscript{2}"),
    "wind_hamburg": ("Forecast wind speed in Hamburg", "m/s"),
    "wind_esbjerg": ("Forecast wind speed in Esbjerg", "m/s"),
    "temp_daily_mean": ("Mean of the day's temperature index", r"\textdegree C"),
    "wind_daily_mean": ("Mean of the day's wind index", "m/s"),
}  # fmt: skip


def gbm_features() -> str:
    """The inputs of both GBMs, in the order of the frozen configuration."""
    names = numbers.model_configs()["gbm_v1"]["features"]
    rows = [[number(i, 0), code(f), *FEATURE_TEXT[f]] for i, f in enumerate(names, 1)]
    return tabular("rlll", [["", "Name", "Meaning", "Unit"]], rows, long=True)


def lear_inputs() -> str:
    """LEAR's inputs in groups, from the lists the model itself uses."""
    lags = ", ".join(str(k) for k in lear.LAGS)
    names = {
        "temp": ("Temperature index, target hour", "\\textdegree C"),
        "wind": ("Wind index, target hour", "m/s"),
        "temp_daily_mean": ("Temperature index, mean of day $T$", "\\textdegree C"),
        "wind_daily_mean": ("Wind index, mean of day $T$", "m/s"),
    }
    prices = f"Own zone's price in each of the 24 hours of days $T-k$, $k$ = {lags}"
    rows = [[code("p1_h0 ... p7_h23"), prices, "EUR/MWh", number(len(lear.PRICE_INPUTS), 0)]]
    rows += [[code(name), *names[name], "1"] for name in lear.WEATHER_INPUTS]
    rows.append(["weekday", "One indicator per day of the week", "0/1", "7"])
    total = len(lear.PRICE_INPUTS) + len(lear.WEATHER_INPUTS) + 7
    rows += [[r"\midrule"], ["", "Total", "", number(total, 0)]]
    return tabular("lllr", [["Name", "Meaning", "Unit", "Inputs"]], rows)


def gbm_params() -> str:
    """The hyperparameters of the two GBMs side by side."""
    configs = numbers.model_configs()
    a, b = configs["gbm_v1"], configs["gbm_adaptive_v1"]
    rows = [[code(k), str(v), str(b["params"][k])] for k, v in a["params"].items()]
    rows.append(["Half-life of the weights (days)", "none", str(b["half_life_days"])])
    rows.append(["Random seed", str(a["seed"]), str(b["seed"])])
    return tabular("lrr", [["Setting", "GBM", "GBM adaptive"]], rows)


def tuning() -> str:
    """Every setting tried, best first within each round (data up to 30 June 2025)."""
    rows = [
        [
            *(r[k] for k in ("round", "n_estimators", "learning_rate", "num_leaves")),
            r["min_child_samples"],
            number(float(r["mean_pinball"]), 4),
        ]
        for r in numbers.tuning_rows()
    ]
    header = ["Round", "Trees", "Learning rate", "Leaves", "Min.\\ per leaf", "Pinball loss"]
    return tabular("rrrrrr", [header], rows, long=True)


def software() -> str:
    return tabular("ll", [["Package", "Version"]], [[code(n), v] for n, v in numbers.software()])


def runs_of_days(lines: list[str]) -> list[tuple[date, date, str]]:
    """Exclusion lines (``- 2026-12-19, every model: reason``) with consecutive days merged."""
    runs: list[tuple[date, date, str]] = []
    for line in lines:
        day, text = date.fromisoformat(line[2:12]), line[12:].strip(" ,").replace("`", "")
        for i, (first, last, other) in enumerate(runs):
            if other == text and last + timedelta(days=1) == day:
                runs[i] = (first, day, text)
                break
        else:
            runs.append((day, day, text))
    return runs


def excluded(data: ReportData) -> str:
    """Every exclusion since launch, as the monthly reports list them."""
    months = sorted({f"{d:%Y-%m}" for d in data.forecasts["target_day"]})
    scores, forecasts = data.root / "scores", data.root / "forecasts"
    lines = [line for m in months for line in exclusions(m, scores, forecasts)]
    open_day = data.first_open_day.isoformat()
    lines = [
        line.replace("never scored", "not scored yet") if line[2:12] >= open_day else line
        for line in lines
        if line[2:12] <= data.last_day.isoformat()
    ]
    runs = runs_of_days(lines)
    ended = [e for e in registry.load_registry() if e.has_ended(data.last_day)]
    if not runs and not ended:
        return "No forecast has been excluded so far.\n"
    items = []
    for first, last, text in runs:
        days = day_text(first) if first == last else f"{day_text(first)} to {day_text(last)}"
        items.append(rf"\item {days}, {escape(text)}.")
    for e in ended:
        last = day_text(e.last_delivery_day)
        items.append(rf"\item After {last}, {escape(e.model_id)}: the model has ended.")
    lead = "These forecasts are left out of the results, for the reason given:\n"
    return lead + "\\begin{itemize}\n" + "\n".join(items) + "\n\\end{itemize}\n"


def replay() -> str:
    """Outcomes of the full replay on GitHub's runners, by the setting that was used for it."""
    days = json.loads(REPLAY_FILE.read_text(encoding="utf-8"))["replay"]
    outcomes = pd.DataFrame(
        [
            (m["setting"].removeprefix("AVX-512 "), m["outcome"])
            for d in days
            for m in d["models"].values()
        ],
        columns=["setting", "outcome"],
    )
    counts = pd.crosstab(outcomes["setting"], outcomes["outcome"])
    kinds = ("exact", "not testable", "mismatch")
    rows = [
        [setting, number(row.sum(), 0), *(number(row.get(k, 0), 0) for k in kinds)]
        for setting, row in counts.iterrows()
    ]
    header = ["AVX-512", "Forecasts", "Exact", "Not testable", "Mismatch"]
    return tabular("lrrrr", [header], rows)


def all_tables(data: ReportData) -> dict[str, str]:
    """Every table by name. Test tables exist only for checkpoints that have been reached."""
    out = {
        "live-status": status(data),
        "live-prices": live_prices(data),
        "live-accuracy": accuracy(data.averages),
        "live-spread": spread(data.rows, "SE3"),
        "live-bias": bias(data.hours),
        "live-intervals": live_intervals(data),
        "live-cheapest": cheapest(data.averages),
        "live-sensitivity": sensitivity(data),
        "live-excluded": excluded(data),
        "live-full": full_results(data.averages),
        "live-monthly": monthly(data.summary["by_month"]),
        "backtest-accuracy": accuracy(data.backtest_averages),
        "backtest-bias": bias(data.backtest_hours),
        "backtest-shift": backtest_shift(data),
        "backtest-lear-windows": backtest_lear_windows(data),
        "backtest-cqr": backtest_cqr(data),
        "backtest-monthly": monthly(data.backtest["by_month"]),
        "backtest-power": power(data),
        "market": market(data),
        "lear-inputs": lear_inputs(),
        "gbm-features": gbm_features(),
        "gbm-params": gbm_params(),
        "tuning": tuning(),
        "software": software(),
    }
    if REPLAY_FILE.exists():
        out["replay"] = replay()
    for checkpoint in data.phase.checkpoints:
        out[f"tests-{checkpoint}"] = tests(data.tests[checkpoint])
    return out
