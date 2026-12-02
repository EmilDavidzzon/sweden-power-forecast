"""Command line interface: ``uv run spf <command>``."""

from __future__ import annotations

import argparse
import itertools
import logging
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from dotenv import load_dotenv

from spf import timeutil
from spf.config import REPO_ROOT
from spf.data import coverage, features, processed
from spf.models import registry, tuning
from spf.pipeline import backfill, forecast
from spf.sources import entsoe
from spf.sources.http import PoliteClient

HISTORY_START = date(2024, 1, 1)  # SPEC.md Section 12
COVERAGE_REPORT = REPO_ROOT / "data" / "COVERAGE.md"
TUNING_REPORT = REPO_ROOT / "models" / "gbm_v1" / "tuning.md"

log = logging.getLogger("spf")


def _cmd_backfill(args: argparse.Namespace) -> int:
    today = timeutil.local_date(datetime.now(UTC))
    with PoliteClient() as client:
        if args.only in (None, "prices"):
            token = entsoe.token_from_env()
            if token:
                log.info("prices: ENTSO-E (token found)")
                summary = backfill.backfill_prices_entsoe(
                    client, token, args.start, args.end, today
                )
            else:
                log.info("prices: elprisetjustnu.se (ENTSOE_API_TOKEN not set)")
                summary = backfill.backfill_prices_elpris(client, args.start, args.end)
            log.info("prices: %s", summary)
            for key in summary.failed:
                log.warning("prices failed: %s", key)
        if args.only in (None, "weather"):
            summary = backfill.backfill_weather(client, args.start, args.end, backfill.CallBudget())
            log.info("weather: %s", summary)
            if summary.missing:
                log.warning("weather runs missing at the source: %s", ", ".join(summary.missing))
    return 0


def _cmd_rebuild(args: argparse.Namespace) -> int:
    prices = processed.rebuild_prices()
    log.info(
        "prices: %s periods, %s hourly rows, %s zone-days failed validation",
        len(prices.periods),
        len(prices.hourly),
        int((~prices.checks["ok"]).sum()),
    )
    weather = processed.rebuild_weather()
    log.info("weather: %s rows", len(weather))
    return 0


def _cmd_coverage(args: argparse.Namespace) -> int:
    end = args.end or timeutil.local_date(datetime.now(UTC))
    prices = processed.rebuild_prices()
    weather = processed.rebuild_weather()
    report = coverage.coverage_report(prices.checks, weather, args.start, end)
    COVERAGE_REPORT.write_text(report, encoding="utf-8")
    print(report)
    return 0


def _dry_run_dir(enabled: bool) -> Path | None:
    if not enabled:
        return None
    path = Path(tempfile.mkdtemp(prefix="spf-dry-run-"))
    log.info("dry run: writing outputs to %s (never committed)", path)
    return path


def _cmd_forecast(args: argparse.Namespace) -> int:
    only = set(args.models.split(",")) if args.models else None
    if only and not args.dry_run:
        raise SystemExit("--models is only allowed with --dry-run")
    with PoliteClient() as client:
        run = forecast.run_forecast(
            client,
            datetime.now(UTC),
            target_day=args.date,
            dry_run=args.dry_run,
            only=only,
            out_root=_dry_run_dir(args.dry_run),
        )
    log.info(
        "forecast %s: %s/%s models ok, on_time=%s, %s",
        run.target_day,
        run.n_ok,
        len(run.statuses),
        run.on_time,
        run.statuses,
    )
    for note in run.notes:
        log.info("note: %s", note)
    print(f"forecast: {run.target_day} ({run.n_ok}/{len(run.statuses)} models)")
    return 0


def _cmd_tune_gbm(args: argparse.Namespace) -> int:
    entry = next(e for e in registry.load_registry() if e.model_id == "gbm_v1")
    config = entry.config()
    prices, weather = features.load_inputs()
    first = date.fromisoformat(config["first_point_in_time_day"])
    log.info("building feature rows %s to %s", first, tuning.TUNING_END)
    table = features.build_table(first, tuning.TUNING_END, prices, weather)
    log.info(
        "cross-validating %s configurations", len(list(itertools.product(*tuning.GRID.values())))
    )
    results = tuning.tune(table, config)
    report = TUNING_REPORT.read_text(encoding="utf-8") if TUNING_REPORT.exists() else ""
    TUNING_REPORT.parent.mkdir(parents=True, exist_ok=True)
    TUNING_REPORT.write_text(
        report
        + f"\n## Run of {datetime.now(UTC):%Y-%m-%d %H:%M} UTC\n\n"
        + f"Target days {first} to {tuning.TUNING_END}; validation months "
        + ", ".join(f"{m:%Y-%m}" for m in tuning.VALIDATION_MONTHS)
        + ".\n\n"
        + coverage.markdown_table(results, floatfmt=".4f")
        + "\n",
        encoding="utf-8",
    )
    print(results.head(10).to_string(index=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The ``spf`` argument parser."""
    parser = argparse.ArgumentParser(prog="spf", description="Sweden Power Forecast pipeline")
    commands = parser.add_subparsers(dest="command", required=True)

    fill = commands.add_parser("backfill", help="fetch raw price and weather history")
    fill.add_argument("--start", type=date.fromisoformat, required=True, help="first day")
    fill.add_argument("--end", type=date.fromisoformat, required=True, help="last day")
    fill.add_argument("--only", choices=["prices", "weather"], help="limit to one data type")
    fill.set_defaults(handler=_cmd_backfill)

    rebuild = commands.add_parser("rebuild", help="rebuild data/processed/ from data/raw/")
    rebuild.set_defaults(handler=_cmd_rebuild)

    cover = commands.add_parser("coverage", help="write data/COVERAGE.md (rebuilds first)")
    cover.add_argument("--start", type=date.fromisoformat, default=HISTORY_START)
    cover.add_argument("--end", type=date.fromisoformat, help="default: today")
    cover.set_defaults(handler=_cmd_coverage)

    predict = commands.add_parser("forecast", help="the morning forecast job")
    predict.add_argument("--date", type=date.fromisoformat, help="target day (default: tomorrow)")
    predict.add_argument("--dry-run", action="store_true", help="write to a temporary directory")
    predict.add_argument("--models", help="comma-separated model ids (dry runs only)")
    predict.set_defaults(handler=_cmd_forecast)

    tune = commands.add_parser(
        "tune-gbm", help="one-off GBM hyperparameter search on data up to 2025-06-30"
    )
    tune.set_defaults(handler=_cmd_tune_gbm)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point. Loads ``.env`` (never printed) and runs one command."""
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
