"""Command line interface: ``uv run spf <command>``."""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, date, datetime

from dotenv import load_dotenv

from spf import timeutil
from spf.pipeline import backfill
from spf.sources import entsoe
from spf.sources.http import PoliteClient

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


def build_parser() -> argparse.ArgumentParser:
    """The ``spf`` argument parser."""
    parser = argparse.ArgumentParser(prog="spf", description="Sweden Power Forecast pipeline")
    commands = parser.add_subparsers(dest="command", required=True)

    fill = commands.add_parser("backfill", help="fetch raw price and weather history")
    fill.add_argument("--start", type=date.fromisoformat, required=True, help="first day")
    fill.add_argument("--end", type=date.fromisoformat, required=True, help="last day")
    fill.add_argument("--only", choices=["prices", "weather"], help="limit to one data type")
    fill.set_defaults(handler=_cmd_backfill)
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
