"""Command line interface: ``uv run spf <command>``."""

from __future__ import annotations

import argparse
import functools
import http.server
import itertools
import logging
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from spf import health, stop2, timeutil, verify
from spf.audit import backup
from spf.audit import report as audit
from spf.config import REPO_ROOT
from spf.data import coverage, features, processed
from spf.eval import backtest_report, crosscheck, reports
from spf.models import registry, tuning
from spf.pipeline import backfill, backtest, forecast, score
from spf.site import build as site_build
from spf.sources import entsoe
from spf.sources.http import PoliteClient

HISTORY_START = date(2024, 1, 1)  # SPEC.md Section 12
COVERAGE_REPORT = REPO_ROOT / "data" / "COVERAGE.md"
REPORT_ISSUE = "Report: the PDF was not updated"
MODEL_CARD = REPO_ROOT / "models" / "gbm_v1" / "README.md"

log = logging.getLogger("spf")


def _cmd_backfill(args: argparse.Namespace) -> int:
    with PoliteClient() as client:
        if args.only in (None, "prices"):
            summary = backfill.backfill_prices_elpris(client, args.start, args.end)
            log.info("prices (elprisetjustnu.se): %s", summary)
            for key in summary.failed:
                log.warning("prices failed: %s", key)
        if args.only in (None, "weather"):
            budget = backfill.persistent_budget()
            log.info(
                "Open-Meteo calls used today (UTC): %s of %s", budget.used_today(), budget.per_day
            )
            summary = backfill.backfill_weather(client, args.start, args.end, budget)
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


def _dry_run_dir(args: argparse.Namespace) -> Path | None:
    if not args.dry_run:
        if args.out:
            raise SystemExit("--out is only allowed with --dry-run")
        return None
    path = args.out or Path(tempfile.mkdtemp(prefix="spf-dry-run-"))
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
            out_root=_dry_run_dir(args),
        )
    if run.too_early:
        log.info("%s", "; ".join(run.notes))
        print(f"forecast: {run.target_day} too early, nothing issued")
        return 0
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


def _cmd_score(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    with PoliteClient() as client:
        run = score.run_score(client, now, args.date, args.dry_run, out_root=_dry_run_dir(args))
    for note in run.notes:
        log.info("note: %s", note)
    if run.waiting:
        log.info("truth not available yet for: %s", ", ".join(map(str, run.waiting)))
    print(f"score: {', '.join(map(str, run.scored)) or 'nothing new'}")
    if not args.dry_run:
        problems = health.check(now)
        log.info("health: %s", "; ".join(problems) or "ok")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    problems = verify.verify(since=args.since)
    for problem in problems:
        print(f"FAIL {problem}")
    print("verify: ok" if not problems else f"verify: {len(problems)} problem(s)")
    return 1 if problems else 0


def _cmd_health(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    problems = health.check(now)
    for problem in problems:
        print(f"PROBLEM {problem}")
    if args.sync_issue:
        print(f"issue: {health.sync_issue(problems, now)}")
        for title in health.sync_reminders(now):
            print(f"reminder opened: {title}")
    print("health: ok" if not problems else f"health: {len(problems)} problem(s)")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    if args.problem:
        print(f"issue: {health.sync_issue([args.problem], now, title=audit.ISSUE_TITLE)}")
        return 0
    days = {None: None, "all": 0}.get(args.replay, args.replay)
    checks = audit.run(now.date(), None if days is None else int(days), out=args.out)
    for c in checks:
        print(f"{'ok' if c.ok else 'FAILED' if c.integrity else 'note'}: {c.name}: {c.detail}")
    failed = [f"{c.name}: {c.detail}" for c in checks if not c.ok and c.integrity]
    if args.sync_issue:
        print(f"issue: {health.sync_issue(failed, now, title=audit.ISSUE_TITLE)}")
        backup_issue = health.sync_issue(backup.problems(checks), now, title=backup.ISSUE_TITLE)
        print(f"backup issue: {backup_issue}")
    print("audit: ok" if not failed else f"audit: {len(failed)} integrity check(s) failed")
    return 1 if failed else 0


def _cmd_site(args: argparse.Namespace) -> int:
    if args.action == "build":
        source = args.source or REPO_ROOT
        sizes = site_build.build_site_data(source, dry_run=args.source is not None)
        total = sum(sizes.values())
        log.info("site data: %s", ", ".join(f"{k} {v / 1024:.1f} KB" for k, v in sizes.items()))
        print(f"site build: {total / 1024:.1f} KB of data" + (" (dry run)" if args.source else ""))
        return 0 if total < 1_000_000 else 1
    site_dir = REPO_ROOT / "site"
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=site_dir)
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"serving {site_dir} at http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
        server.serve_forever()
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    if args.action == "issue":
        problems = [args.problem] if args.problem else []
        print(f"issue: {health.sync_issue(problems, datetime.now(UTC), title=REPORT_ISSUE)}")
        return 0
    # imported here: only the report needs matplotlib, which the forecast and score jobs lack
    from spf.report import build, simulate
    from spf.report.data import ReportData

    if args.action == "key":
        print(build.key())
        return 0
    if args.action == "lint":
        findings = build.check()
        print("\n".join(map(str, findings)) or "report lint: ok")
        return 1 if findings else 0
    with tempfile.TemporaryDirectory(prefix="spf-report-") as folder:
        work = Path(folder)
        if args.action in ("snapshot", "note"):
            if args.day is None:
                raise SystemExit(f"spf report {args.action} needs --day N")
            today = datetime.now(UTC).date()
            made = (
                build.snapshot(args.day, work)
                if args.action == "snapshot"
                else build.note(args.day, work, today)
            )
            print("\n".join(str(path) for path in made))
            return 0
        if args.simulate:
            simulate.write_record(work, simulate.PHASE_DAYS[args.simulate])
            built = build.build(ReportData(work, simulated=True), args.out or work / "report")
        else:
            built = build.publishable(args.out or build.REPORT_DIR / "out")
    print("\n".join(built.problems))
    print(f"report: {built.pages} pages, {len(built.problems)} problem(s), {built.pdf}")
    return 1 if args.strict and built.problems else 0


def _cmd_crosscheck(args: argparse.Namespace) -> int:
    days = (
        [date.fromisoformat(d) for d in args.days.split(",")]
        if args.days
        else crosscheck.configured_days()
    )
    with PoliteClient() as client:
        for note in crosscheck.ensure_raw(client, REPO_ROOT, days, entsoe.token_from_env()):
            log.warning(note)
    result = crosscheck.run(days)
    md, _ = crosscheck.write(result)
    print(
        f"crosscheck: {result['periods_compared']} periods in {result['zone_days_compared']} zone-days, "
        f"largest difference {result['largest_abs_diff_eur_mwh']} EUR/MWh -> {md.relative_to(REPO_ROOT)}"
    )
    return 0 if result["all_within_tolerance"] else 1


def _cmd_backtest(args: argparse.Namespace) -> int:
    if not args.report_only:
        if args.end is None:
            raise SystemExit("--end is required: the last target day (the day before launch)")
        processed.rebuild_prices()
        processed.rebuild_weather()
        main = backtest.run(args.start, args.end, workers=args.workers)
        log.info("backtest: %s days in %.1f minutes", len(main.days), main.seconds / 60)
        runs = [main]
        if args.shift_days:
            first = max(args.start, args.end - timedelta(days=args.shift_days - 1))
            runs.append(backtest.run(first, args.end, workers=args.workers, weather_lag_days=1))
            log.info("shift test: %s days", len(runs[-1].days))
        backtest.write(runs)
    md, _ = backtest_report.write(backtest_report.build())
    print(f"backtest report (not a result): {md.relative_to(REPO_ROOT)}")
    return 0


def _cmd_stop2(args: argparse.Namespace) -> int:
    end = args.end or timeutil.local_date(datetime.now(UTC))
    text = stop2.report(args.start, end)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"stop2: written to {args.out}")
    return 0


def _cmd_tune_gbm(args: argparse.Namespace) -> int:
    if args.round != tuning.FINAL_ROUND:
        raise SystemExit(f"only round {tuning.FINAL_ROUND} remains; earlier rounds are recorded")
    entry = next(e for e in registry.load_registry() if e.model_id == "gbm_v1")
    config = entry.config()
    prices, weather = features.load_inputs()
    first = date.fromisoformat(config["first_point_in_time_day"])
    log.info("building feature rows %s to %s", first, tuning.TUNING_END)
    table = features.build_table(first, tuning.TUNING_END, prices, weather)
    grid = tuning.ROUNDS[args.round]
    log.info("round %s: %s settings", args.round, len(list(itertools.product(*grid.values()))))
    results = tuning.tune(table, config, grid)
    results.to_csv(MODEL_CARD.parent / f"tuning_round{args.round}.csv", index=False)
    rounds = {
        number: pd.read_csv(MODEL_CARD.parent / f"tuning_round{number}.csv")
        for number in tuning.ROUNDS
        if (MODEL_CARD.parent / f"tuning_round{number}.csv").exists()
    }
    chosen = tuning.choose(tuning.combine(rounds))
    section = tuning.card_section(rounds, chosen, first, f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC")
    if not reports.replace_section(MODEL_CARD, tuning.CARD_START, tuning.CARD_END, section):
        raise SystemExit(f"tuning markers missing in {MODEL_CARD}")
    print(results.to_string(index=False))
    print("chosen over all rounds:", {k: chosen[k] for k in tuning.PARAMS})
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
    predict.add_argument("--out", type=Path, help="dry-run output directory")
    predict.set_defaults(handler=_cmd_forecast)

    scoring = commands.add_parser("score", help="the afternoon scoring job")
    scoring.add_argument("--date", type=date.fromisoformat, help="score only this delivery day")
    scoring.add_argument("--dry-run", action="store_true", help="write to a temporary directory")
    scoring.add_argument("--out", type=Path, help="dry-run directory (e.g. a forecast dry run's)")
    scoring.set_defaults(handler=_cmd_score)

    check = commands.add_parser("verify", help="ledger, hashes, schemas, registry, immutability")
    check.add_argument(
        "--since", help="also check that git only added forecast files since this commit"
    )
    check.set_defaults(handler=_cmd_verify)

    healthy = commands.add_parser("health", help="check tomorrow's forecasts and truth")
    healthy.add_argument(
        "--sync-issue", action="store_true", help="open/update/close the GitHub issue"
    )
    healthy.set_defaults(handler=_cmd_health)

    auditing = commands.add_parser("audit", help="check the whole record; writes reports/audit/")
    auditing.add_argument(
        "--replay", metavar="N|all", help="also re-make the last N delivery days' forecasts"
    )
    auditing.add_argument("--out", type=Path, help="write the report here instead")
    auditing.add_argument(
        "--sync-issue", action="store_true", help="open or close the audit's GitHub issue"
    )
    auditing.add_argument(
        "--problem", help="check nothing, only open the audit's GitHub issue with this text"
    )
    auditing.set_defaults(handler=_cmd_audit)

    site = commands.add_parser("site", help="build or serve the dashboard")
    site.add_argument("action", choices=["build", "serve"])
    site.add_argument("--from", dest="source", type=Path, help="build from a dry-run directory")
    site.add_argument("--port", type=int, default=8000)
    site.set_defaults(handler=_cmd_site)

    writing = commands.add_parser("report", help="the LaTeX report (needs --group report)")
    writing.add_argument("action", choices=["build", "lint", "key", "snapshot", "note", "issue"])
    writing.add_argument("--day", type=int, help="delivery day of the snapshot or note")
    writing.add_argument("--out", type=Path, help="folder for the PDF (default: report/out)")
    writing.add_argument(
        "--simulate",
        choices=["start", "descriptive", "interim", "primary", "final"],
        help="build with made-up data for this phase, marked as simulated; use with --out",
    )
    writing.add_argument(
        "--problem", help="issue: open the report's GitHub issue with this text (default: close it)"
    )
    writing.add_argument(
        "--strict", action="store_true", help="exit 1 on undefined references or overfull lines"
    )
    writing.set_defaults(handler=_cmd_report)

    cross = commands.add_parser("crosscheck", help="ENTSO-E vs elprisetjustnu.se on fixed days")
    cross.add_argument("--days", help="comma-separated days (default: crosscheck_days in settings)")
    cross.set_defaults(handler=_cmd_crosscheck)

    checkpoint = commands.add_parser(
        "stop2", help="assemble the STOP 2 report: coverage, gaps, probe timings, GitHub dry run"
    )
    checkpoint.add_argument("--start", type=date.fromisoformat, default=HISTORY_START)
    checkpoint.add_argument("--end", type=date.fromisoformat, help="default: today")
    checkpoint.add_argument(
        "--out", type=Path, default=REPO_ROOT / "reports" / "stop2.md", help="report file"
    )
    checkpoint.set_defaults(handler=_cmd_stop2)

    replay = commands.add_parser(
        "backtest", help="walk-forward backtest and shift test (a sanity check, not a result)"
    )
    replay.add_argument(
        "--start", type=date.fromisoformat, default=backtest.START, help="first target day"
    )
    replay.add_argument(
        "--end", type=date.fromisoformat, help="last target day (the day before launch)"
    )
    replay.add_argument("--workers", type=int, default=3, help="processes (results identical)")
    replay.add_argument(
        "--shift-days",
        type=int,
        default=backtest.SHIFT_DAYS,
        help="length of the shift test at the end of the period (0: none)",
    )
    replay.add_argument(
        "--report-only", action="store_true", help="rebuild the report from stored output"
    )
    replay.set_defaults(handler=_cmd_backtest)

    tune = commands.add_parser(
        "tune-gbm", help="one-off GBM hyperparameter search on data up to 2025-06-30"
    )
    tune.add_argument("--round", type=int, required=True, help="tuning round (2 is the last)")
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
