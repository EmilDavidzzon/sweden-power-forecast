# Sweden Power Forecast

A live, pre-registered experiment: every morning, competing models forecast tomorrow's electricity prices in Sweden, and every afternoon they are scored against the real auction results.

[![CI](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/ci.yml/badge.svg)](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/ci.yml)
[![Forecast](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/forecast.yml/badge.svg)](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/forecast.yml)
[![Pages](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/site.yml/badge.svg)](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/workflows/site.yml)

**Live dashboard: [emildavidzzon.github.io/sweden-power-forecast](https://emildavidzzon.github.io/sweden-power-forecast/)** · **Full report: [PDF](https://emildavidzzon.github.io/sweden-power-forecast/report.pdf)**, with the theory, proofs, models and results, rebuilt when a new day has been scored

<!-- STATUS:START -->
**Status:** Results through delivery day 22. Too early to compare models: the first descriptive look is at day 30, and nothing is tested before day 90. Last scored delivery day: 2026-12-26.
<!-- STATUS:END -->

<!-- LEADERBOARD:START -->
Averages over delivery days 2026-12-05 to 2026-12-26, all four zones. Lower is better; rMAE < 1 beats `naive_d7`.

| Model | MAE (EUR/MWh) | rMAE | 80% coverage | Cheapest-3h regret | n days |
|---|---|---|---|---|---|
| `ensemble_v1` | 25.76 | 0.42 | - | 5.82 | 22 |
| `lear_v1` | 26.79 | 0.44 | - | 8.66 | 22 |
| `gbm_v1` | 28.52 | 0.47 | 76% | 6.84 | 22 |
| `gbm_adaptive_v1` | 30.24 | 0.50 | 63% | 7.58 | 22 |
| `claude_v1` | 31.94 | 0.52 | 73% | 11.22 | 22 |
| `naive_sd` | 54.31 | 0.89 | - | 19.75 | 22 |
| `naive_d7` | 61.06 | 1.00 | - | 11.57 | 22 |
<!-- LEADERBOARD:END -->

## In short

Sweden's electricity for each hour of tomorrow is sold in a daily auction that closes at noon. This project forecasts those prices every morning for Sweden's four price zones, using two simple benchmarks, a statistical model, two machine-learning models, a combination of them, and Claude, a large language model. Each forecast is committed to this public repository before the auction closes, and any later change would be detectable: every forecast is chained into a hash ledger, checked before each push, and traceable to GitHub's own log of the run that made it. Every afternoon the forecasts are scored against the real prices, and the results build up into a track record anyone can audit. The questions, and what would count as a negative result, are written down before the first forecast.

## The daily cycle

All times come from cron schedules in UTC. The code converts them to Swedish time with the `Europe/Stockholm` time zone, so summer and winter time are handled automatically: Sweden is UTC+1 in winter and UTC+2 in summer.

```mermaid
flowchart LR
    A["Morning forecast<br/>forecast.yml<br/>06:50, 07:50, 08:50 UTC"] --> B["Gate closure<br/>12:00 Stockholm<br/>11:00 UTC winter, 10:00 UTC summer"]
    B --> C["Prices published<br/>about 13:00 Stockholm"]
    C --> D["Afternoon scoring<br/>score.yml<br/>12:35, 14:35, 17:35, 21:35 UTC"]
    D --> E["Dashboard deployed<br/>site.yml, GitHub Pages"]
    A --> E
```

| Step | UTC | Stockholm, winter | Stockholm, summer |
|---|---|---|---|
| Forecast attempts (later attempts only fill gaps: first write wins) | 06:50, 07:50, 08:50 | 07:50, 08:50, 09:50 | 08:50, 09:50, 10:50 |
| Gate closure (the auction stops taking bids) | 11:00 or 10:00 | 12:00 | 12:00 |
| Scoring attempts (truth is usually public around 13:00 Stockholm) | 12:35, 14:35, 17:35, 21:35 | 13:35, 15:35, 18:35, 22:35 | 14:35, 16:35, 19:35, 23:35 |

All three forecast attempts run before the earliest gate closure (10:00 UTC in summer). A small program at Cloudflare ([`ops/dispatch-worker/`](ops/dispatch-worker/)) starts the jobs at these times. GitHub's own schedule is the backup. It starts runs 3 to 22 hours late, so it is set to start the forecast job every hour: some of the late runs then still arrive in the morning. A run that comes too early, or finds the forecasts already made, does nothing. The monthly audit counts the mornings on which the backup was there in time. The official forecast is the first on-time one per model and day, whatever started the run: a model that already has a forecast is never run again, so a rerun cannot replace it. A forecast issued after gate closure is still stored, flagged `on_time: false`, and never counted.

## The competitors

A **bidding zone** is one of Sweden's four price areas (SE1 Luleå, SE2 Sundsvall, SE3 Stockholm, SE4 Malmö). Each model forecasts every hour of tomorrow in all four. A **quantile** forecast gives a value the price should fall below with a given probability: P50 is the median, and P10 to P90 is an 80% interval.

| Model | Family | Method | Interval | Training and refit |
|---|---|---|---|---|
| [`naive_d7`](models/naive_d7/README.md) | naive | Same hour one week earlier. The denominator of rMAE. | no | None |
| [`naive_sd`](models/naive_sd/README.md) | naive | Similar-day rule (Lago et al. 2021): yesterday for Tuesday to Friday, one week earlier for Saturday to Monday. | no | None |
| [`lear_v1`](models/lear_v1/README.md) | statistical | LEAR: a lasso regression per hour on the zone's prices of the last 1, 2, 3 and 7 days (96 inputs), temperature and wind (4) and weekday (7), with prices normalised and passed through `asinh`. | no | Refit for every forecast. Mean over calibration windows of 56, 84, 364 and 728 days; a window is used if it starts on 2024-03-15 or later and at least 90% of its days have complete data. |
| [`gbm_v1`](models/gbm_v1/README.md) | machine learning | LightGBM quantile regression for P10, P50 and P90, one model per zone and quantile, 32 features (calendar, recent prices, weather). | yes | Refit for every forecast on all data since 2024-03-15. Hyperparameters chosen once by a fixed rule (see the model card). 300 trees, learning rate 0.02, 15 leaves. The interval is conformally calibrated from the model's own live forecasts once 28 of them exist. |
| [`gbm_adaptive_v1`](models/gbm_adaptive_v1/README.md) | machine learning | Identical to `gbm_v1`, except that older training days count less: weight `0.5 ** (age_days / 60)`. | yes | As `gbm_v1` |
| [`ensemble_v1`](models/ensemble_v1/README.md) | combination | Hour-by-hour mean of the `lear_v1` and `gbm_v1` medians. | no | Missing whenever either member is missing |
| [`claude_v1`](models/claude_v1/README.md) | large language model | Claude Sonnet 5.5 (`claude-sonnet-5-5`) with a frozen, data-only [prompt](prompts/claude_v1.md): 14 days of prices in all zones, the weather forecast and the calendar. The JSON answer is checked in code. | yes | No training. Live only: never backtested, because its training data may contain historical prices. |
| [`external_unagi`](models/external_unagi/README.md) | external | An unofficial public forecast, snapshotted before gate closure. | yes | Built but disabled: its licence covers personal use, so it is not published until the author gives permission. |

Every model's recipe (code path, configuration, features, prompt) is frozen. The SHA-256 of each configuration file is pinned in [`models/registry.yaml`](models/registry.yaml).

## Data

| Source | Used for | Available for forecasting from | Licence and attribution |
|---|---|---|---|
| [elprisetjustnu.se](https://www.elprisetjustnu.se) | Day-ahead prices: the truth for scoring, every model's price inputs, and the committed price history from 2024-01-01 (the API serves from 2021-11-01). 15-minute prices from 2025-10-01, hourly before. | 14:00 Stockholm on the day before delivery. Results usually appear around 12:45 to 13:00, so this is deliberately late. | Free and open for any use. Attribution as the site asks: "Elpriser tillhandahålls av Elpriset just nu.se". |
| [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) | Daily cross-check of the truth only. | Same rule as above. | Free API token. Day-ahead prices are not on ENTSO-E's list of data open for re-use, so they are fetched for the check and never stored here; see [DATA_SOURCES.md](DATA_SOURCES.md). |
| [Open-Meteo](https://open-meteo.com/) (ECMWF IFS 9 km) | Weather forecasts for 17 locations: temperature, wind at 100 m and 10 m, solar radiation, cloud cover, precipitation. The 00 UTC run of the day before delivery, from the Single Runs archive (from 2024-03-14). | Run start + 6 hours. Fallback 1: the newest older run. Fallback 2: the Previous Runs value forecast 48 hours ahead, counted as available 39 hours before its valid time. Fallback 3 (live only): the latest Forecast API run, available when fetched. | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), non-commercial free tier. |
| [`holidays`](https://pypi.org/project/holidays/) package | Swedish public holidays, plus Midsummer Eve and Christmas Eve treated as holidays, bridge days and days before a holiday. | Known in advance. | MIT |

**Do the two price sources agree?** [`reports/crosscheck.md`](reports/crosscheck.md) compares them period by period on seven fixed days (hourly days, the first 15-minute day and both 2026 daylight-saving days) in all four zones: 1824 periods in 28 of 28 zone-days, largest difference 0.0000 EUR/MWh. Re-run it with `uv run spf crosscheck`. After launch, scored days are cross-checked again, if ENTSO-E answers when the day is scored, and flagged if the sources differ by more than 0.01 EUR/MWh.

The history up to launch, month by month and with its gaps, is in [data/COVERAGE.md](data/COVERAGE.md).

## Why you can trust the track record

- **Point-in-time inputs.** Every input record carries `available_at_utc`. The feature builder selects only records public at the issue time, then asserts it on every record it used and raises `LeakageError` otherwise. Live forecasts and the backtest use the same code.
- **Time-travel tests.** Tests build features at an early issue time and check that later inputs are left out, and inject a late record to check that `LeakageError` is raised.
- **On time or it does not count.** Only forecasts issued before gate closure are scored.
- **Immutable forecasts.** Files under `forecasts/` are only ever added. Each one is chained into a SHA-256 hash ledger (`ledger/forecasts.csv`, created with the first forecast) and records the hash of its input snapshot.
- **History cannot be rewritten quietly.** A repository ruleset on `main` blocks force pushes and branch deletion, for everyone including the owner. Each forecast file also records the commit and the GitHub Actions run that produced it, and those run logs live on GitHub's servers.
- **Checked before every push.** `spf verify` re-checks the hash chain, every file and input-snapshot hash, the JSON schemas and the registry. The pipeline runs it with `--since origin/main` before every bot push, which fails if any forecast file was modified or deleted. CI runs the same check on every push and pull request.
- **Frozen recipes.** Configurations and the Claude prompt are pinned by SHA-256 in the registry. A change means a new version (for example `gbm_v2`) that runs next to the old one, at most one per model family every 28 days, announced in advance.
- **No early runs.** Live runs, scheduled or started by hand, only happen when the repository variable `SPF_LIVE` is `true`, which is set at launch. Manual runs default to dry runs that commit nothing.
- **Pre-registration.** The hypotheses and the analysis plan are fixed before the first official forecast. See [PREREGISTRATION.md](PREREGISTRATION.md) and the summary under [Evaluation](#evaluation).
- **Audited every month.** `spf audit` recomputes every score with separate code, makes past forecasts again and compares them. Every deterministic forecast can be reproduced exactly from the repository on an x86 machine with the same processor setting. On other processors, single hours of the tree models can differ by several EUR/MWh. The first audit is in [docs/audit/2026-12.md](docs/audit/2026-12.md).
- **Backtest and live never mix.** Backtest output lives only in `backtest/` and is never shown as a live result. `claude_v1` is never backtested.

## Evaluation

Only on-time forecasts are scored. Every metric is computed per model, zone and day over the day's local hours (23, 24 or 25), then averaged, and always reported with **n**, the number of scored days.

| Metric | Definition |
|---|---|
| MAE | Mean absolute error of the median forecast, EUR/MWh |
| RMSE | Root mean squared error of the median forecast |
| Daily-average error | Absolute difference between the forecast and actual daily mean price |
| Pinball loss | The standard score for quantile forecasts: for quantile q and error e = actual - forecast, max(q·e, (q-1)·e), averaged over P10, P50 and P90 |
| 80% coverage and width | Share of hours whose actual price lies between P10 and P90 (ideal: 80%), and the mean interval width |
| Cheapest-3h regret | If you charged a car in the 3 hours the model said were cheapest: actual price there minus the actual cheapest 3 hours |
| Direction | Whether the forecast got the sign of the change in daily mean price from today to tomorrow right |
| rMAE | Relative MAE: a model's MAE divided by `naive_d7`'s MAE over the same days. Below 1 beats the benchmark. |

**Statistical tests.** Models are compared with the multivariate L1 Diebold-Mariano test from Lago et al. (2021). The daily loss differential is the difference in mean absolute error between two models; the test is one-sided (is model A more accurate than B?) and is reported both in its standard form and with a Newey-West (HAC) variance. No test is computed or shown before day 90. Of all comparisons, only the pre-registered H1 to H5 are used for conclusions, with a Holm correction; every other test is labelled descriptive.

**Checkpoints.** Day 30: first descriptive look, no tests. Day 90: the tests are computed once on days 1 to 90, labelled interim, and not updated. Day 180: primary analysis, the only one that draws conclusions. Day 365: final analysis, shown next to the primary one without replacing it; the experiment runs at least a year.

**Hypotheses**, fixed in [PREREGISTRATION.md](PREREGISTRATION.md) before the first live forecast. Nine amendments of 2026-12-23, written after 20 live days had been seen, clarify how they are evaluated:

| | Statement | Zone |
|---|---|---|
| H1 (primary) | `gbm_v1` has a lower MAE than `naive_sd` | SE3 |
| H2 | `gbm_v1` has a lower MAE than `naive_sd` | SE4 |
| H3 | `lear_v1` has a lower MAE than `naive_sd` | SE3 |
| H4 | `gbm_v1` and `lear_v1` differ in MAE (no direction predicted) | SE3 |
| H5 | `claude_v1` has a higher MAE than `gbm_v1` | SE3 |
| H6 (exploratory) | `gbm_v1`'s 80% interval covers 75% to 85% of hours, from the first calibrated day | SE3 |
| H7 (exploratory) | `gbm_adaptive_v1` and `gbm_v1` differ in MAE | SE3 (amendment 9) |

**Backtest.** Before launch the pipeline was replayed on history to find bugs. That backtest is not a result and is kept apart: [backtest/report.md](backtest/report.md). Monthly reports of the live results are in [reports/monthly/](reports/monthly/).

The full method, in plain language: [METHODOLOGY.md](METHODOLOGY.md). The mathematics, with proofs and worked examples, is in the [report](https://emildavidzzon.github.io/sweden-power-forecast/report.pdf).

Reference: Lago, J., Marcjasz, G., De Schutter, B., and Weron, R. (2021). Forecasting day-ahead electricity prices: A review of state-of-the-art algorithms, best practices and an open-access benchmark. *Applied Energy*, 293, 116983. [doi:10.1016/j.apenergy.2021.116983](https://doi.org/10.1016/j.apenergy.2021.116983)

## Engineering

```
src/spf/            Python package, CLI entry point `spf`
  timeutil.py       delivery days, gate closure, DST, canonical hours
  processor.py      processor and numpy features, recorded in every forecast
  sources/          elprisetjustnu, ENTSO-E, Open-Meteo, external feed
  data/             raw store, validation, processed tables, point-in-time features
  models/           naive, LEAR, GBM, ensemble, Claude, registry, tuning
  pipeline/         backfill, forecast, score, calibration, backtest
  eval/             metrics, phases, hypotheses, Diebold-Mariano, reports, cross-check
  audit/            independent checks and the exact replay
  site/             dashboard data builder
  report/           numbers, tables, figures and texts of the PDF report; linter and build
config/             settings, weather locations, frozen model configs
models/             registry and model cards
prompts/            frozen Claude prompt
schemas/            JSON schemas for forecast and score files
site/               static dashboard (HTML, CSS, JS, vendored uPlot)
tests/              unit and end-to-end tests on recorded data
report/             the report's LaTeX source, dated notes and citation audit
.github/workflows/  forecast, score, site, report, audit, keepalive, CI
backtest/           the pre-launch backtest, never mixed with live results
docs/               audits, backlog, setup, guide to the report's checkpoints
data/raw/           raw API responses, compressed and append-only (data/processed/ is rebuilt)
forecasts/ scores/ ledger/ logs/ reports/   written by the pipeline
```

**Command line** (`uv run spf <command>`):

| Command | What it does |
|---|---|
| `forecast [--date T] [--dry-run]` | The morning job: fetch missing data, build point-in-time features, run every model in isolation, write forecast files and ledger rows |
| `score [--date T] [--dry-run]` | The afternoon job: fetch and validate the truth, score every forecast, update the summary, README leaderboard and monthly report |
| `verify [--since REV]` | Hash chain, file and snapshot hashes, schemas, registry, and (with `--since`) that forecasts were only added |
| `health [--sync-issue]` | Checks that every live model has an `ok`, on-time forecast for tomorrow, and that the truth arrived; opens, updates (only when the problems have changed) or closes the `pipeline-health` issue, and opens dated reminder issues |
| `audit [--replay N\|all]` | Checks the whole record with separate code; with `--replay`, makes past forecasts again and compares them |
| `backtest --end DAY` | The pre-launch backtest; writes only to `backtest/` |
| `backfill --start --end [--only prices\|weather]` | Fetches raw history; resumable, with a saved call budget for Open-Meteo |
| `rebuild`, `coverage` | Rebuild `data/processed/` from `data/raw/`; write the coverage report |
| `report build`, `report lint` | Build the PDF report; check its text (needs `--group report` and a LaTeX installation) |
| `crosscheck` | ENTSO-E vs elprisetjustnu.se on fixed days |
| `site build`, `site serve` | Build `site/data/*.json`; serve the dashboard locally |
| `tune-gbm --round 2` | The last GBM tuning round (target days up to 2025-06-30 only) |

**Workflows:**

| File | Schedule (UTC) | What it does | Permissions |
|---|---|---|---|
| [`forecast.yml`](.github/workflows/forecast.yml) | 06:50, 07:50, 08:50 from the Worker; every hour at :37 from GitHub as backup; when `SPF_LIVE` is `true` | Morning job; verify; commit and push; deploy | `contents: write` |
| [`score.yml`](.github/workflows/score.yml) | 12:35, 14:35, 17:35, 21:35 from the Worker; 12:30, 14:18, 17:44, 21:14 from GitHub as backup; when `SPF_LIVE` is `true` | Afternoon job; verify; push; health issue; deploy | `contents: write`, `issues: write`, `actions: read` |
| [`site.yml`](.github/workflows/site.yml) | After a forecast or score push, or manually | Builds the data files and deploys to GitHub Pages | `pages: write`, `id-token: write` |
| [`report.yml`](.github/workflows/report.yml) | After every score run, and when the report changes | Builds the PDF report and deploys it with the dashboard. If it fails, the last good PDF stays online and an issue is opened | `pages: write`, `id-token: write`, `issues: write` |
| [`audit.yml`](.github/workflows/audit.yml) | 03:26 on the 4th | `spf audit` with a replay of the last 31 delivery days; opens an issue if the record does not hold, the audit does not finish, or GitHub's schedule misses too many mornings; pushes nothing | `contents: read`, `issues: write`, `actions: read` |
| [`keepalive.yml`](.github/workflows/keepalive.yml) | 06:23 on the 1st and 15th | Re-enables the scheduled workflows (GitHub pauses them after 60 inactive days) | `actions: write` |
| [`ci.yml`](.github/workflows/ci.yml) | Every push and pull request, and 05:38 daily | Lint, tests, `spf verify` with the add-only check | `contents: read` |

Forecast and score jobs share one concurrency group, so two jobs never push at once, and a waiting run is never cancelled by a newer one (`queue: max`). Python 3.12 and uv 0.13.7 are pinned locally and in CI.

**Testing.** Tests never touch the network. Parsers are tested on real API responses recorded during development, models on a small simulated market, and every metric and statistical test against values computed by hand. End-to-end dry runs on recorded data cover a normal day and both daylight-saving days. Other tests edit, delete or add forecast files and check that `spf verify` catches it.

**Security.** API keys live only in GitHub Actions secrets and a local, gitignored `.env`. The ENTSO-E token travels in a URL, so the HTTP client's request logging is switched off, stored URLs are rebuilt without it, and error messages never include it. Workflow inputs reach shell steps through environment variables and are format-checked. Each job gets only the permissions it needs. The vendored chart library (uPlot 1.6.32, MIT) was checked against the npm registry's SHA-512 integrity value.

**Cost.** One measured `claude_v1` forecast (a dry run on 2026-12-02) used 9,341 input and 4,346 output tokens: USD 0.062 at list prices. Every real API call, live or test, is logged in [`logs/claude_spend.jsonl`](logs/claude_spend.jsonl), and the model skips itself once the month's total reaches the cap in the repository variable `CLAUDE_MAX_MONTHLY_USD` (15 USD). Everything else runs on free tiers.

## Reproduce it locally

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for you.

```bash
git clone https://github.com/EmilDavidzzon/sweden-power-forecast.git
cd sweden-power-forecast
uv sync
uv run pytest
```

Optional keys go in `.env` (copy [`.env.example`](.env.example)). Without them the pipeline still runs: Claude skips itself and the ENTSO-E cross-check is switched off.

```bash
uv run spf rebuild
uv run spf forecast --dry-run --models naive_d7,naive_sd,lear_v1,gbm_v1,gbm_adaptive_v1,ensemble_v1
uv run spf site build && uv run spf site serve
```

A dry run writes to a temporary directory and commits nothing. Leave `claude_v1` out of dry runs unless you mean to spend money on API calls.

The report needs matplotlib and a LaTeX installation with pdfLaTeX (TeX Live or TinyTeX; the packages are listed in [`report.yml`](.github/workflows/report.yml)):

```bash
uv run --group report spf report build
```

The raw data is committed, so a fresh clone needs only `spf rebuild`. To make past forecasts again and compare them with the committed ones: `uv run spf audit --replay 2`.

## Design decisions

- **An hourly target across the switch to 15-minute prices.** The auction moved to 15-minute periods on 2025-10-01. Forecasting the hourly average keeps the target the same before and after the switch, comparable with the literature, and manageable for the language model.
- **Repeated ENTSO-E prices are filled forward.** ENTSO-E leaves out a period when its price equals the previous one (curve type A03); on 2026-10-25, SE3 had 86 points for 100 periods. A naive parser would silently drop periods, so the parser fills them in and a test checks it.
- **The noise variance in LEAR's AIC is var(y).** Current scikit-learn refuses the AIC when a window has fewer rows than inputs (the 56- and 84-day windows have 107 inputs). Passing the variance of the target explicitly is what older versions, used by Lago et al.'s reference code, did implicitly.
- **One GBM setting, chosen by a fixed rule.** One hyperparameter setting for all zones and quantiles, scored by mean pinball loss on data before the backtest period. Among settings within 1% of the best, the simplest wins. Two rounds, then no more searching. Both tables are in the model card.
- **No fallback model for Claude.** The API can answer with another model when one declines. That is switched off: a silent swap would change the recipe. A refusal is recorded as a failed forecast.
- **Conservative availability times.** Prices count as public at 14:00, an hour after they usually appear; a weather run at 6 hours after its start. Slightly older information is better than a forecast that could have seen the future.
- **Processed data is not committed.** Raw API responses are committed, append-only and compressed. The processed tables are rebuilt from them in seconds, so committing them would only bloat the history.
- **A launch switch.** Scheduled jobs check the repository variable `SPF_LIVE`. Everything could be built, tested and pushed in public without a single forecast appearing before the pre-registration.

## Attribution, licence and author

- Prices: Elpriser tillhandahålls av [Elpriset just nu.se](https://www.elprisetjustnu.se). Cross-checked with the [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/).
- Weather: [Weather data by Open-Meteo.com](https://open-meteo.com/), ECMWF IFS forecasts, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and combined into zone features.
- Population weights: Statistics Sweden (SCB), CC0. Holidays: the `holidays` package, MIT.
- Fonts: Schibsted Grotesk and Newsreader, SIL Open Font License (in `site/assets/fonts/`). Charts: uPlot, MIT.

Code: [MIT licence](LICENSE). Data remain under each source's terms; see [DATA_SOURCES.md](DATA_SOURCES.md).

Made by [Emil Fekete Davidsson](https://emildavidzzon.github.io). The full design is in [SPEC.md](SPEC.md).
