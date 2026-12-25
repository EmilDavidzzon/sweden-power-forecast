# CLAUDE.md

Guidance for Claude Code sessions in this repo. `SPEC.md` is the full design; read it before changing models, data or workflows. `LAUNCH.md` is the launch-day runbook.

## What this is

A live, pre-registered forecasting experiment. Every morning before the Nordic day-ahead gate closure (12:00 Europe/Stockholm), several models forecast tomorrow's hourly prices for SE1 to SE4; every afternoon they are scored against the auction results. GitHub Actions commits forecasts, scores and logs, so the git history is the track record. A GitHub Pages dashboard shows it.

## Hard rules (SPEC.md Section 2, non-negotiable)

1. **Forecasts are immutable.** Never modify or delete anything committed under `forecasts/`. Never backfill forecasts or present a late forecast as on time. Missed days stay missing.
2. **Point-in-time inputs only.** Every input record carries `available_at_utc`; the feature builder asserts `available_at_utc <= issue_time_utc` (live and backtest alike).
3. **On time or it does not count.** Only forecasts issued before gate closure are scored officially; late ones are stored with `on_time: false`.
4. **Frozen model versions.** A version's recipe (code path, config, hyperparameters, features, prompt, model id) never changes after `effective_from`. Any change is a new version id (e.g. `gbm_v2`) that runs alongside the old one.
5. **Change budget.** At most one new version per model family per 28 days, added to `models/registry.yaml` and `CHANGELOG.md` with `effective_from` at least one day after the commit.
6. **Backtest and live never mix.** Backtest output lives only in `backtest/` and is labelled as backtest.
7. **Claude is live only.** Never backtest `claude_v1`.
8. **No secrets in git.** Keys live only in GitHub Actions secrets and the local `.env`. Never print, cat or echo `.env` or any key, and never log request headers.
9. **Honest reporting.** Show every model, report `n` next to every metric, no significance test computed or shown on live data before day 90 (scratch work included), and after that only at the three checkpoints on their fixed days (day 90, primary, day 365; PREREGISTRATION.md, amendment 6). "Interim" until the primary analysis, the only one that draws conclusions (`spf.eval.phase`).
10. **Failure isolation.** One failing model or source never stops the others; every failure is logged and visible.
11. **Pre-registration is append-only** after launch (dated "Amendments" section only).

If a request conflicts with these rules, stop and say so.

## Decisions made at planning time (approved 2026-12-02)

- Python is pinned to 3.12 (`.python-version`, `requires-python`) for local runs and CI. Always use `uv run`; never the system Python.
- `claude_v1` never uses the API's server-side model fallback: a refusal marks the forecast `failed` (a silent model swap would break rule 4). Sonnet 5.5 rejects sampling parameters, so `claude_v1` is not deterministic.
- `data/raw/` (gzip JSON, append-only) is committed; `data/processed/` is gitignored and rebuilt from raw.
- Only `forecast.yml` and `score.yml` share the `pipeline` concurrency group (they push), with `queue: max` in both, so a new run never cancels a waiting one. actionlint 1.7.12 does not know `queue` yet and reports it; GitHub accepts it (checked 2026-12-25). `site.yml` uses its own `pages` group and checks out `main`.
- Pushes made with `GITHUB_TOKEN` do not trigger CI, so the forecast and score jobs run `spf verify` and the immutability check before every push.
- Live runs (scheduled, manual or from the Cloudflare Worker `ops/dispatch-worker/`) only happen when the repository variable `SPF_LIVE` is `true` (set at launch); dry runs always may. The Worker, which calls `workflow_dispatch`, is the main scheduler.
- `main` is protected by repository ruleset 28566672: no force pushes and no branch deletion, with no bypass, owner included (2026-12-02). Fast-forward pushes, including the bot's, work. Never plan around rewriting history.
- `CLAUDE_MAX_MONTHLY_USD` is a repository variable (15); the code default is 10 for forks. It counts every real Claude API call, live or dry run, from the spend ledger `logs/claude_spend.jsonl` (each line flagged `dry_run`); dry runs on GitHub commit only that file (decided 2026-12-02).
- elprisetjustnu.se is the only source of truth and of model inputs, and the committed price history (backfilled from 2024-01-01). ENTSO-E day-ahead prices are not on ENTSO-E's open-data list (checked 2026-12-02, list of 18 Oct 2023), so ENTSO-E is a cross-check only: `data/raw/entsoe/` is gitignored and never committed, and no ENTSO-E price is ever written to a committed file (decided 2026-12-02, replacing the earlier ENTSO-E backfill).
- ENTSO-E URLs carry the security token: the `httpx`/`httpcore` loggers stay at WARNING, stored URLs are rebuilt without the token, and `EntsoeError` messages never include it.
- An official forecast is the first on-time forecast per model and T, whatever triggered the run (GitHub cron, the Worker, by hand); validity never depends on the trigger. First write wins: a model with a file for T is never rerun. Non-`ok` files are written only by the last attempt (`schedule.final_attempt_from_utc`, 08:45 UTC); earlier attempts log them in `logs/runs/` and leave them to be retried. Every forecast file records `trigger` (event, actor, source, slot) (decided 2026-12-03).
- GitHub's scheduler fired no run in the repository's first day (STOP 2), so the Cloudflare Worker is the primary scheduler and GitHub cron the backup. GitHub starts its runs 3 to 22 hours late, so since 2026-12-25 its cron starts `forecast.yml` every hour (`37 * * * *`): some late runs then land between 06:30 UTC and gate closure, and an extra run does nothing. `spf audit` counts those mornings (`spf.audit.backup`) and opens an issue if more than one in five had none; forecast and score check out the tip of `main` so a queued run sees the previous run's push (decided 2026-12-03).
- STOP 3 (approved 2026-12-03): both GBMs use conformal (CQR) intervals with option A, live forecasts only, no adjustment before 28 live days (`conformal:` in their configs, `spf.pipeline.calibration`); files keep `p10_raw`/`p90_raw` and a `calibration` block. `claude_v1` stays uncalibrated. H6 uses days 29 to 180. The score job also requires GitHub's `completed_at` of the forecast job to be before gate closure (`spf.sources.github_actions`); if GitHub cannot be asked, the day waits. The dashboard shows direction as n/a for naive models. Daily backtest refit kept despite the 60-minute guide.
- Audit (2026-12-23, `docs/audit/2026-12.md`): numpy rounds `wind3` differently with and without AVX-512, so the tree models replay exactly only with the live run's processor setting (`spf.audit.replay` picks it per day). Never change `wind3` or force a CPU setting for v1. Never backfill the 00 UTC runs of 2026-12-10 and 2026-12-11. One stored score breaks the tie rule and stays (`KNOWN_SCORES` in `spf.audit.checks`).
- Report (2026-12-23, `report/DECISIONS.md`): live numbers in `report/` are macros or generated text, never typed; old notes and snapshots are never edited; no p-value exists before day 90. Every cited source must be in `report/citation_audit.md` with what was read.
- ENTSO-E A44 uses curve type A03: omitted points repeat the previous price and must be filled forward (`spf.sources.entsoe.parse_day_ahead`).

## Layout

```
src/spf/            Python package (CLI: `uv run spf <command>`)
  timeutil.py       delivery days, gate closure, DST, canonical hours
  processor.py      processor and numpy features, recorded in forecast files
  sources/          one module per external API
  data/             storage, validation, point-in-time features
  models/           naive, LEAR, GBM, ensemble, Claude
  pipeline/         forecast, score, backfill, backtest
  eval/             metrics, phase, hypotheses H1 to H7, Diebold-Mariano tests, reports
  audit/            spf audit: checks that do not use spf.eval, exact replay, GitHub's schedule as backup
  site/             dashboard data builder
  report/           numbers, tables, figures, texts, linter and build of the PDF report
config/             settings.yaml, locations.yaml, models/*.yaml
models/             registry.yaml and model cards
prompts/            frozen LLM prompts
data/raw/           raw API responses (committed); data/processed/ is rebuilt
forecasts/{T}/      immutable forecast files
report/             LaTeX source of the report, dated notes, citation audit, PROGRESS.md, DECISIONS.md
scores/, ledger/, logs/, backtest/, reports/, site/, tests/
```

## Commands

```bash
uv sync                      # install (Python 3.12)
uv run pytest                # tests (no network)
uv run ruff check . && uv run ruff format --check .

uv run spf backfill --start 2024-01-01 --end <day> [--only prices|weather]   # resumable
uv run spf rebuild           # data/processed/ from data/raw/
uv run spf coverage          # writes data/COVERAGE.md
uv run spf forecast [--date T] [--dry-run [--models a,b] [--out DIR]]   # morning job
uv run spf score [--date T] [--dry-run [--out DIR]]                     # afternoon job
uv run spf verify [--since REV]   # ledger chain, hashes, schemas, registry, forecasts only added
uv run spf health [--sync-issue]  # tomorrow's forecasts and truth; GitHub issue
uv run spf site build [--from DIR] && uv run spf site serve             # dashboard
uv run spf audit [--replay N|all]  # check the whole record; exit 1 if it does not hold
uv run --group report spf report build|lint   # the PDF report (report/), needs pdfLaTeX
uv run --group report spf report note|snapshot --day N   # dated note, frozen PDF; docs/report-checkpoints.md
/checkpoint 30|90|180|365    # typed by the owner in Claude Code: numbers, questions, checks and publishing of a note
uv run spf tune-gbm --round 2     # one-off, data up to 2025-06-30 only
uv run spf stop2                  # STOP 2 report: coverage, gaps, probe timings, GitHub dry run
uv run spf backtest --end <day before launch> [--workers N] [--report-only]   # backtest/ only, never claude_v1
```

Dry runs never commit and write forecasts, scores, ledger and logs to a temporary
directory (raw data they fetch is stored as usual). A dry run of a past day
simulates the 08:00 UTC issue time. Never run claude_v1 in a dry run without the
owner's go-ahead: every call costs money.

Workflows: `forecast.yml` and `score.yml` run on schedule only when the repository
variable `SPF_LIVE` is `true`; manual runs default to dry runs. `site.yml` deploys
the dashboard; `keepalive.yml` re-enables schedules; `ci.yml` runs lint, tests and
`spf verify`; `audit.yml` runs `spf audit` monthly, pushes nothing and also checks that GitHub's schedule still works as the backup;
`report.yml` builds and publishes the PDF report after each score run and is the only one that installs LaTeX or
matplotlib. `forecast.yml`, `score.yml` and `site.yml` must never depend on it (`tests/test_report_workflow.py`). The Cloudflare Worker `ops/dispatch-worker/` dispatches forecast and score
on its own cron, with inputs `source: cf-cron` and `slot`.

```text
Point-in-time rules (available_at_utc):
  prices of delivery day X      14:00 Europe/Stockholm on X-1  (timeutil.results_available_utc)
  ECMWF single run              run start + 6 h
  Open-Meteo _previous_day2     valid time - 39 h
  Open-Meteo forecast API       time it was fetched (live only)
```

## Conventions

- Simple, readable, typed Python; docstrings on public functions; small modules; no dead code. Recruiters read this code.
- UTC everywhere in storage; convert with `zoneinfo` via `spf.timeutil`. Never hard-code UTC offsets.
- Unit is EUR/MWh internally and on the dashboard. Never clip true prices (they can be negative or spike).
- Tests never touch the network: parsers are tested against real responses saved in `tests/fixtures/`. Exceptions with synthetic values, labelled as such: ENTSO-E (real A44 structure, made-up prices; its prices are not open for re-use) and the external feed.
- Before writing a parser for an external API, call the live endpoint and inspect the real response. Never invent fields or data.
