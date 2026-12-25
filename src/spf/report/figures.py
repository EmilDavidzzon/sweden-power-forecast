"""Every figure of the report as a vector PDF, ``generated/fig-<name>.pdf``.

One shared style: the document's font, the dashboard's model colours, and a
line style and marker per model so that greyscale prints stay readable. The
PDFs carry no dates, so the same data give the same files. Live and backtest
numbers never share a figure.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import MultipleLocator, PercentFormatter
from sklearn.tree import DecisionTreeRegressor

from spf.eval import phase
from spf.eval.hypotheses import H6_RANGE
from spf.report import examples
from spf.report.data import ReportData
from spf.report.names import INTERVAL_MODELS, MODEL_LINE, MODEL_TEXT, MODELS, ZONES
from spf.site.build import MIN_ROLLING_DAYS, MODEL_STYLE, ROLLING_DAYS

WIDTH = 6.3  # inches, the text width
INK, MUTED, GRID = "#1f2933", "#6b7480", "#d9dde2"
ACCENT, SECOND = "#1f5fbf", "#a26f0c"
ZONE_STYLE = {
    "SE1": ("#8fb8e8", "-"),
    "SE2": ("#5b94d6", "--"),
    "SE3": ("#1f5fbf", "-"),
    "SE4": ("#0c2f66", "-."),
}
STYLE = {
    "font.family": "serif",
    "font.serif": ["cmr10"],
    "mathtext.fontset": "cm",
    "axes.formatter.use_mathtext": True,
    "axes.unicode_minus": False,
    "font.size": 9,
    "axes.titlesize": 9,
    "axes.labelsize": 9,
    "legend.fontsize": 8,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "text.color": INK,
    "axes.labelcolor": INK,
    "axes.edgecolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "xtick.labelcolor": INK,
    "ytick.labelcolor": INK,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.5,
    "axes.linewidth": 0.6,
    "lines.linewidth": 1.4,
    "lines.markersize": 4,
    "legend.frameon": False,
    "pdf.fonttype": 42,
}
PRICE = "EUR/MWh"
LABEL_BOX = {"facecolor": "white", "edgecolor": "none", "pad": 0.6}
logging.getLogger("fontTools").setLevel(logging.ERROR)  # complains about the font's old dates


def _figure(height: float, rows: int = 1, columns: int = 1, **kwargs) -> tuple[Figure, np.ndarray]:
    fig = Figure(figsize=(WIDTH, height), layout="constrained")
    return fig, fig.subplots(rows, columns, squeeze=False, **kwargs)


def _model_style(model_id: str) -> dict[str, object]:
    line, marker = MODEL_LINE[model_id]
    return {
        "color": MODEL_STYLE[model_id]["color"],
        "linestyle": line,
        "marker": marker,
        "label": MODEL_TEXT[model_id],
    }


def _legend_below(fig: Figure, *panels: Axes, columns: int = 4) -> None:
    """One legend for all ``panels``: a line that only some of them have is named too."""
    named = {}
    for ax in panels:
        for handle, label in zip(*ax.get_legend_handles_labels(), strict=True):
            named.setdefault(label, handle)
    fig.legend(named.values(), named.keys(), loc="outside lower center", ncols=columns)


def _quiet(ax: Axes) -> None:
    ax.grid(False)


# --- The market, in the fixed period of chapter 2 -------------------------------


def merit_order(_: ReportData) -> Figure:
    """The made-up supply curve of the example, on a windy and on a calm day."""
    fig, axes = _figure(2.5, 1, 2, sharey=True)
    demand = sum(examples.DEMAND.values())
    prices = examples.merit_order()
    for ax, wind, price, title in (
        (axes[0, 0], None, prices["price"], "Windy day"),
        (axes[0, 1], examples.CALM_WIND, prices["calm"], "Calm day"),
    ):
        left = 0.0
        shades = ("#dbe7f6", "#b7cfec", "#8fb8e8", "#5b94d6")
        for plant, shade in zip(sorted(examples.PLANTS, key=lambda p: p.cost), shades, strict=True):
            width = wind if plant.name == "Wind" and wind is not None else plant.capacity
            ax.bar(left, plant.cost, width, align="edge", color=shade, edgecolor="white")
            name = plant.name.replace(" ", "\n")
            inside = width > 1
            ax.annotate(
                name,
                (left + width / 2, plant.cost),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7.5,
                visible=inside,
                bbox=LABEL_BOX,
                zorder=4,
            )
            left += width
        ax.axvline(demand, color=INK, linewidth=1)
        ax.axhline(price, color=SECOND, linewidth=1, linestyle="--")
        ax.text(0.1, price + 2, f"Price {price:.0f}", fontsize=8)
        ax.set(title=title, xlabel="Capacity (GW)", xlim=(0, 14), ylim=(0, 125))
        ax.text(demand - 0.15, 116, "Demand", fontsize=8, ha="right")
        _quiet(ax)
    axes[0, 0].set_ylabel(f"Marginal cost ({PRICE})")
    return fig


def price_history(data: ReportData) -> Figure:
    """Daily mean price per zone."""
    fig, axes = _figure(4.6, 4, 1, sharex=True, sharey=True)
    daily = data.prices.groupby(["zone", "delivery_day"])["eur_mwh"].mean()
    for ax, zone in zip(axes[:, 0], ZONES, strict=True):
        s = daily[zone]
        ax.plot(pd.to_datetime(s.index), s.to_numpy(), color=ACCENT, linewidth=0.7)
        ax.text(0.01, 0.95, zone, transform=ax.transAxes, va="top")
        ax.margins(x=0.01)
    fig.supylabel(f"Daily mean price ({PRICE})", fontsize=9)
    return fig


def daily_profile(data: ReportData) -> Figure:
    """Mean price per hour of the day, working days and weekends."""
    fig, axes = _figure(2.6, 1, 2, sharey=True)
    prices = data.prices
    weekend = prices["delivery_day"].map(lambda d: d.weekday() >= 5)
    hour = prices["hour_start_utc"].dt.tz_convert("Europe/Stockholm").dt.hour
    for ax, chosen, title in (
        (axes[0, 0], ~weekend, "Monday to Friday"),
        (axes[0, 1], weekend, "Saturday and Sunday"),
    ):
        table = prices[chosen].groupby([hour[chosen], "zone"])["eur_mwh"].mean().unstack()
        for zone in ZONES:
            color, line = ZONE_STYLE[zone]
            ax.plot(table.index, table[zone], color=color, linestyle=line, label=zone)
        ax.set(title=title, xlabel="Hour of the day (Swedish time)")
        ax.xaxis.set_major_locator(MultipleLocator(6))
    axes[0, 0].set_ylabel(f"Mean price ({PRICE})")
    axes[0, 0].set_ylim(bottom=0)
    _legend_below(fig, axes[0, 0])
    return fig


def price_distribution(data: ReportData) -> Figure:
    """The distribution of hourly prices in two zones, with mean and median."""
    fig, axes = _figure(2.4, 1, 2, sharey=True)
    bins = np.arange(-60, 301, 10)
    for ax, zone in zip(axes[0], ("SE1", "SE3"), strict=True):
        y = data.prices.loc[data.prices["zone"] == zone, "eur_mwh"].to_numpy()
        weights = np.full(len(y), 1 / len(y))
        ax.hist(np.clip(y, -60, 299), bins, weights=weights, color="#8fb8e8", edgecolor="white")
        ax.axvline(np.median(y), color=INK, linewidth=1.2, label=f"Median {np.median(y):.0f}")
        ax.axvline(
            y.mean(), color=SECOND, linewidth=1.2, linestyle="--", label=f"Mean {y.mean():.0f}"
        )
        ax.set(title=zone, xlabel=f"Hourly price ({PRICE})")
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0, symbol=r"%"))
        ax.legend(loc="upper right")
    axes[0, 0].set_ylabel("Share of hours")
    return fig


# --- Theory ---------------------------------------------------------------------


def pinball(_: ReportData) -> Figure:
    fig, axes = _figure(2.5)
    ax = axes[0, 0]
    u = np.linspace(-60, 60, 241)
    for level, line in ((0.1, ":"), (0.5, "-"), (0.9, "--")):
        loss = np.maximum(level * u, (level - 1) * u)
        ax.plot(u, loss, color=ACCENT, linestyle=line, label=f"$a={level}$")
    ax.set(xlabel=f"Price minus forecast $y-q$ ({PRICE})", ylabel=r"Pinball loss $\rho_a(y-q)$")
    ax.legend(loc="upper center", ncols=3)
    ax.set_ylim(0, 64)
    return fig


def asinh(_: ReportData) -> Figure:
    """asinh against the logarithm, near zero and in the tail."""
    fig, axes = _figure(2.5, 1, 2)
    for ax, limit in ((axes[0, 0], 4), (axes[0, 1], 40)):
        x = np.linspace(-limit, limit, 801)
        positive = x[x > limit / 400]
        ax.plot(x, np.arcsinh(x), color=ACCENT, label=r"$\mathrm{asinh}(x)$")
        ax.plot(positive, np.log(2 * positive), color=SECOND, linestyle="--", label=r"$\ln(2x)$")
        ax.plot(x, x, color=MUTED, linestyle=":", label="$x$")
        top = 1.15 * np.arcsinh(limit)
        ax.set(xlabel="Scaled price $x$", ylim=(-top, top))
    axes[0, 0].set(ylabel="Transformed value", title="Near zero")
    axes[0, 1].set_title("In the tails")
    _legend_below(fig, axes[0, 0])
    return fig


def lasso_geometry(_: ReportData) -> Figure:
    """Why the lasso sets coefficients to zero and ridge does not, with two inputs."""
    fig, axes = _figure(2.9, 1, 2, sharey=True)
    centre = np.array([1.15, 1.75])
    inverse = np.array([[1.0, 0.45], [0.45, 1.0]])
    b1, b2 = np.meshgrid(np.linspace(-1.6, 2.6, 400), np.linspace(-1.6, 2.6, 400))
    rss = (
        inverse[0, 0] * (b1 - centre[0]) ** 2
        + 2 * inverse[0, 1] * (b1 - centre[0]) * (b2 - centre[1])
        + inverse[1, 1] * (b2 - centre[1]) ** 2
    )
    angle = np.linspace(0, 2 * np.pi, 2001)
    ridge = np.array([np.cos(angle), np.sin(angle)])
    diamond = ridge / np.abs(ridge).sum(axis=0)
    for ax, border, title in ((axes[0, 0], diamond, "Lasso"), (axes[0, 1], ridge, "Ridge")):
        gap = border - centre[:, None]
        values = np.einsum("ij,ik,kj->j", gap, inverse, gap)
        best = int(np.argmin(values))
        ax.fill(*border, color="#dbe7f6", edgecolor=ACCENT, linewidth=1)
        levels = np.array([0.15, 0.6, 1.0]) * values[best]
        ax.contour(b1, b2, rss, levels=levels, colors=SECOND, linewidths=0.9)
        ax.plot(*centre, "o", color=SECOND)
        ax.annotate(
            "least squares",
            centre,
            xytext=(5, 4),
            textcoords="offset points",
            fontsize=8,
            bbox=LABEL_BOX,
        )
        ax.plot(*border[:, best], "s", color=INK)
        ax.axhline(0, color=MUTED, linewidth=0.6)
        ax.axvline(0, color=MUTED, linewidth=0.6)
        ax.set(title=title, xlabel=r"$\beta_1$", aspect="equal", xlim=(-1.6, 2.6), ylim=(-1.6, 2.6))
        _quiet(ax)
    axes[0, 0].set_ylabel(r"$\beta_2$")
    return fig


def soft_threshold(_: ReportData) -> Figure:
    fig, axes = _figure(2.4)
    ax = axes[0, 0]
    b = np.linspace(-3, 3, 601)
    ax.plot(b, b, color=MUTED, linestyle=":", label="Least squares")
    ax.plot(b, b / 2, color=SECOND, linestyle="--", label="Ridge")
    lasso = np.sign(b) * np.maximum(np.abs(b) - 1, 0)
    ax.plot(b, lasso, color=ACCENT, label=r"Lasso, $\lambda=1$")
    ax.set(xlabel="Least-squares coefficient", ylabel="Estimated coefficient")
    ax.legend(loc="upper left")
    return fig


def tree_extrapolation(_: ReportData) -> Figure:
    """A tree and a line fitted to the same made-up prices, asked about higher inputs."""
    fig, axes = _figure(2.5)
    ax = axes[0, 0]
    rng = np.random.default_rng(3)
    x = np.sort(rng.uniform(10, 100, 60))
    y = 5 + 0.95 * x + rng.normal(0, 6, 60)
    grid = np.linspace(10, 160, 601)
    tree = DecisionTreeRegressor(max_leaf_nodes=8, random_state=0).fit(x[:, None], y)
    slope, intercept = np.polyfit(x, y, 1)
    ax.axvspan(100, 160, color="#f1f3f5")
    ax.plot(x, y, "o", color=MUTED, markersize=2.5, label="Training days (made up)")
    ax.plot(grid, intercept + slope * grid, color=SECOND, linestyle="--", label="Linear model")
    ax.plot(grid, tree.predict(grid[:, None]), color=ACCENT, label="Tree")
    ax.text(130, 12, "no training data here", ha="center", fontsize=8)
    ax.set(xlabel=f"Yesterday's price ({PRICE})", ylabel=f"Predicted price ({PRICE})")
    ax.set(xlim=(10, 160), ylim=(0, 165))
    ax.legend(loc="upper left")
    return fig


def cqr(_: ReportData) -> Figure:
    """The worked example of conformal calibration: ten prices, one interval, one shift."""
    fig, axes = _figure(2.4)
    ax = axes[0, 0]
    result = examples.cqr()
    y = examples.CQR_PRICES
    x = np.arange(1, len(y) + 1)
    ax.axhspan(result["low"], result["high"], color="#dbe7f6", label="After calibration")
    ax.axhspan(examples.CQR_P10, examples.CQR_P90, color="#a9c6ea", label="Before")
    inside = (y >= result["low"]) & (y <= result["high"])
    ax.plot(x[inside], y[inside], "o", color=INK, label="Price, covered at the end")
    ax.plot(x[~inside], y[~inside], "X", color=SECOND, markersize=6, label="Price, missed")
    ax.set(xlabel="Hour in the example", ylabel=PRICE, ylim=(15, 85), xlim=(0.5, 10.5))
    ax.xaxis.set_major_locator(MultipleLocator(1))
    ax.xaxis.grid(False)
    _legend_below(fig, ax)
    return fig


def effective_sample(_: ReportData) -> Figure:
    """The recency weight of a training day, and the effective number of days it leaves."""
    fig, axes = _figure(2.2, 1, 2)
    age = np.arange(1, 731)
    axes[0, 0].plot(age, 0.5 ** (age / 60), color=ACCENT)
    axes[0, 0].set(xlabel="Age of the training day (days)", ylabel="Weight", ylim=(0, 1))
    n = np.arange(10, 731, 10)
    axes[0, 1].plot(n, n, color=MUTED, linestyle=":", label="Equal weights")
    values = [examples.effective_days(int(k)) for k in n]
    axes[0, 1].plot(n, values, color=ACCENT, label="Half-life 60 days")
    axes[0, 1].set(xlabel="Days of history", ylabel="Effective days", ylim=(0, 400))
    axes[0, 1].legend(loc="lower right")
    return fig


# --- The backtest ----------------------------------------------------------------


def backtest_months(data: ReportData) -> Figure:
    """Backtest MAE per month over the four zones: all models, and those that learn from data."""
    fig, axes = _figure(3.0, 1, 2)
    months = list(data.backtest["by_month"])
    x = np.arange(len(months))
    for m in (m for m in MODELS if m != "claude_v1"):
        y = [
            next(
                r["mae"]
                for r in data.backtest["by_month"][month]
                if (r["model_id"], r["zone"]) == (m, "all")
            )
            for month in months
        ]
        for ax in axes[0, 1:] if not m.startswith("naive") else ():
            ax.plot(x, y, **_model_style(m))
        axes[0, 0].plot(x, y, **_model_style(m))
    labels = [date.fromisoformat(f"{m}-01") for m in months]
    for ax in axes[0]:
        ax.set_xticks(x[::6], [f"{d:%b %Y}" for d in labels[::6]])
        ax.set_ylim(bottom=0)
    axes[0, 0].set(ylabel=f"Backtest MAE ({PRICE})")
    _legend_below(fig, *axes[0], columns=3)
    return fig


# --- Live results -----------------------------------------------------------------


def error_by_hour(data: ReportData) -> Figure:
    fig, axes = _figure(3.0)
    ax = axes[0, 0]
    table = data.hours.groupby(["model_id", "hour"])["abs_error"].mean().unstack("model_id")
    for m in (m for m in MODELS if m in table):
        ax.plot(table.index, table[m], **_model_style(m))
    ax.set(xlabel="Hour of the day (Swedish time)", ylabel=f"MAE ({PRICE})")
    ax.set_ylim(bottom=0)
    ax.xaxis.set_major_locator(MultipleLocator(3))
    _legend_below(fig, ax)
    return fig


def quantile_calibration(data: ReportData) -> Figure:
    """Share of prices below each quantile, per model; on the diagonal if calibrated."""
    _, tree_days = data.calibration_sample
    fig, axes = _figure(2.6, 1, 2, sharey=True, sharex=True)
    levels = (0.1, 0.5, 0.9)
    for ax, zone in zip(axes[0], ("SE1", "SE3"), strict=True):
        ax.plot([0, 1], [0, 1], color=MUTED, linestyle=":", marker="")
        for m in INTERVAL_MODELS:
            h = data.hours[(data.hours["model_id"] == m) & (data.hours["zone"] == zone)]
            if m != "claude_v1":
                h = h[h["target_day"].isin(tree_days)]
            if h.empty:
                continue
            below = [float((h["y"] <= h[q]).mean()) for q in ("p10", "p50", "p90")]
            ax.plot(levels, below, **_model_style(m))
        ax.set(title=zone, xlabel="Forecast quantile", xlim=(0, 1), ylim=(0, 1))
        ax.set_xticks(levels, ["P10", "P50", "P90"])
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[0, 0].set_ylabel("Hours at or below it")
    _legend_below(fig, axes[0, 0])
    return fig


def _rolling(series: pd.Series) -> pd.Series:
    """Mean of the last 30 scored days, as on the dashboard; needs at least 7."""
    return series.sort_index().rolling(ROLLING_DAYS, min_periods=MIN_ROLLING_DAYS).mean()


def _day_axis(ax: Axes, data: ReportData) -> None:
    ax.set_xlim(1, max(data.day, 2))
    ax.set_xlabel("Delivery day")


def rolling_mae(data: ReportData) -> Figure:
    """Rolling MAE in the two southern zones."""
    fig, axes = _figure(3.2, 1, 2, sharey=True)
    for ax, zone in zip(axes[0], ("SE3", "SE4"), strict=True):
        rows = data.rows[data.rows["zone"] == zone]
        for m in (m for m in MODELS if m in set(rows["model_id"])):
            s = _rolling(rows[rows["model_id"] == m].set_index("target_day")["mae"].astype(float))
            x = [phase.day_number(d, data.launch) for d in s.index]
            ax.plot(x, s, markevery=max(1, len(x) // 6), **_model_style(m))
        ax.set_title(zone)
        _day_axis(ax, data)
    axes[0, 0].set_ylabel(f"MAE, last {ROLLING_DAYS} scored days ({PRICE})")
    axes[0, 0].set_ylim(bottom=0)
    _legend_below(fig, axes[0, 0])
    return fig


def coverage_over_time(data: ReportData) -> Figure:
    """Rolling coverage of the 80% intervals in SE3, with the warm-up marked."""
    fig, axes = _figure(2.8)
    ax = axes[0, 0]
    rows = data.rows[data.rows["zone"] == "SE3"]
    calibrated = data.calibrated_days
    first = phase.day_number(min(calibrated), data.launch) if calibrated else data.day + 1
    ax.axvspan(1, min(first, data.day), color="#f1f3f5")
    ax.text(2, 0.42, "warm-up, GBMs uncalibrated", fontsize=8)
    ax.axhspan(*H6_RANGE, color="#dbe7f6")
    for m in INTERVAL_MODELS:
        own = rows[rows["model_id"] == m].set_index("target_day")["coverage"].astype(float)
        if own.empty:
            continue
        s = _rolling(own)
        x = [phase.day_number(d, data.launch) for d in s.index]
        ax.plot(x, s, markevery=max(1, len(x) // 6), **_model_style(m))
    ax.set(ylabel=f"Hours inside, last {ROLLING_DAYS} days", ylim=(0.4, 1))
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    _day_axis(ax, data)
    _legend_below(fig, ax)
    return fig


def chosen_days(data: ReportData) -> dict[str, date]:
    """The latest, best and worst day of the ensemble in SE3: a fixed rule, not a choice."""
    rows = data.rows[(data.rows["model_id"] == "ensemble_v1") & (data.rows["zone"] == "SE3")]
    mae = rows.set_index("target_day")["mae"].astype(float).sort_index()
    return {"Latest day": mae.index[-1], "Best day": mae.idxmin(), "Worst day": mae.idxmax()}


def three_days(data: ReportData) -> Figure:
    """Forecast against outcome in SE3 on the days chosen by ``chosen_days``."""
    fig, axes = _figure(2.9, 1, 3)
    hours = data.hours[data.hours["zone"] == "SE3"]
    for ax, (title, day) in zip(axes[0], chosen_days(data).items(), strict=True):
        h = hours[hours["target_day"] == day]
        gbm = h[h["model_id"] == "gbm_v1"].reset_index()
        x = np.arange(len(gbm))
        ax.fill_between(x, gbm["p10"], gbm["p90"], color="#dbe7f6", label="GBM, P10 to P90")
        for m in ("gbm_v1", "lear_v1", "ensemble_v1", "claude_v1"):
            own = h[h["model_id"] == m]
            if len(own):
                ax.plot(np.arange(len(own)), own["p50"], markevery=6, **_model_style(m))
        ax.plot(x, gbm["y"], color=INK, linewidth=2, label="Price")
        ax.set(title=f"{title}\n{day.day} {day:%b %Y}", xlabel="Hour")
        ax.xaxis.set_major_locator(MultipleLocator(6))
    axes[0, 0].set_ylabel(PRICE)
    _legend_below(fig, *axes[0], columns=3)
    return fig


ALWAYS: tuple[Callable[[ReportData], Figure], ...] = (
    merit_order,
    price_history,
    daily_profile,
    price_distribution,
    pinball,
    asinh,
    lasso_geometry,
    soft_threshold,
    tree_extrapolation,
    cqr,
    effective_sample,
    backtest_months,
    error_by_hour,
    quantile_calibration,
    three_days,
)
FROM_DAY_30: tuple[Callable[[ReportData], Figure], ...] = (rolling_mae, coverage_over_time)


def write(data: ReportData, folder: Path) -> list[Path]:
    """Draw every figure the phase allows into ``folder``."""
    chosen = ALWAYS if data.phase is phase.Phase.START else ALWAYS + FROM_DAY_30
    out = []
    with mpl.rc_context(STYLE):
        for draw in chosen:
            path = folder / f"fig-{draw.__name__.replace('_', '-')}.pdf"
            draw(data).savefig(
                path, metadata={"CreationDate": None, "Producer": None, "Creator": None}
            )
            out.append(path)
    return out
