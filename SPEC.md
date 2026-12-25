# Sweden Power Forecast: a live, pre-registered forecasting experiment

Build specification for Claude Code.
Owner: Emil Fekete Davidsson (GitHub: `EmilDavidzzon`). Spec version 1.0, written 2026-12-02.

---

## 0. How to use this document (read first, Claude Code)

1. Read this whole file before writing any code. Start in plan mode and show Emil the plan.
2. Section 2 (Hard rules) is non-negotiable. If anything else in this spec, or anything Emil asks later, conflicts with it, stop and say so.
3. Follow the build order in Section 16. At every **STOP** checkpoint, show what it asks for and wait for Emil's go-ahead.
4. External API details in this spec were checked on 2026-12-02. Items marked **VERIFY** could not be confirmed without a live call. Before writing any parser, call the live endpoint and inspect the real response. If reality differs from this spec, follow reality and report the difference. Never invent fields, values or data.
5. Create `CLAUDE.md` in the repo root that summarises Section 2, the repo layout and the CLI, so future sessions (v2 models etc.) follow the same rules.
6. Write simple, readable, typed Python. Recruiters will read this code. Prefer clarity over cleverness, small modules, docstrings on public functions, no dead code.

---

## 1. What we are building

A public GitHub repository that, every day before the Nordic day-ahead electricity auction closes, publishes forecasts of tomorrow's electricity prices for Sweden's four bidding zones (SE1 to SE4) from several competing models. The same afternoon it scores them against the real auction results. Forecasts, inputs, scores and model changes are all committed automatically by GitHub Actions, so the git history is a tamper-evident public track record. A GitHub Pages dashboard shows everything live.

**Questions the experiment answers**

1. Can a transparent ML model beat naive and strong statistical benchmarks on live, truly out-of-sample Swedish day-ahead prices?
2. Does an LLM (Claude), given exactly the same information, forecast as well as purpose-built models? Because the forecasts are made before the prices exist, the LLM cannot have memorised the answers.
3. Does adapting faster to recent data (recency weighting) help or hurt?
4. Are the models' uncertainty intervals honest (calibrated)?

**Why this market works for a daily loop**: since 1 October 2025 the Single Day-Ahead Coupling (SDAC) auction uses 15-minute market time units. Gate closure is 12:00 CET/CEST and delivery covers 00:00 to 24:00 the following day. Results are published shortly after the auction, around 12:45 to 13:00 Swedish time. So every morning we forecast, and every afternoon we get the exact answer.

**Names**

- Repo: `EmilDavidzzon/sweden-power-forecast` (public)
- Dashboard: `https://emildavidzzon.github.io/sweden-power-forecast/`
- Python package: `spf`
- Display title: "Sweden Power Forecast: a live forecasting experiment"

---

## 2. Hard rules

1. **Forecasts are immutable.** Never modify or delete a committed file under `forecasts/`. Never create a forecast for a delivery day after its gate closure as if it were on time. Never backfill forecasts for past days. A missed day stays missing and is shown as missing.
2. **Point-in-time inputs only.** Every input record carries `available_at_utc` (when it became public). The feature builder asserts `available_at_utc <= issue_time_utc` for every record and raises if not. This applies equally to live runs and backtests.
3. **On time or it does not count.** A forecast counts in official scores only if issued before gate closure (12:00 Europe/Stockholm on the day before delivery). Late forecasts are still stored, flagged `on_time: false`, and excluded from official scoring.
4. **Frozen model versions.** A model version's recipe (code path, config, hyperparameters, feature list, prompt) never changes after its `effective_from` date. Re-fitting parameters every day by a pre-declared rule is allowed, because that rule is part of the recipe. Any recipe change creates a new version id (for example `gbm_v2`) that runs alongside the old one. Old versions keep running unless retired in `models/registry.yaml` (retired versions stop forecasting but their history stays).
5. **Change budget.** At most one new version per model family per 28 days. A new version must be added to `models/registry.yaml` and `CHANGELOG.md` with `effective_from` at least one day after the commit date. It is scored only from `effective_from` onwards.
6. **Backtest and live never mix.** Backtest outputs live only in `backtest/` and are labelled "backtest" everywhere. Dashboard headline numbers are live only.
7. **Claude is live only.** Never backtest the Claude forecaster: its training data may contain historical prices.
8. **No secrets in git.** Keys only in GitHub Actions secrets and a local `.env` (gitignored). Never print keys or full request headers in logs.
9. **Honest reporting.** Show every model, including when sophisticated ones lose. Report `n` (scored days) next to every metric. Do not show significance tests before 30 common scored days. Label everything "interim" until the pre-registered checkpoints in `PREREGISTRATION.md`.
10. **Failure isolation.** One model or data source failing must never stop the others. Every failure is logged and visible on the dashboard.
11. **Pre-registration is append-only.** After launch, `PREREGISTRATION.md` is never edited. Amendments are appended in a dated "Amendments" section that explains what changed and why.

---

## 3. Market facts the code depends on

| Zone | Name | Reference city | ENTSO-E EIC code |
|---|---|---|---|
| SE1 | Luleå | Luleå | `10Y1001A1001A44P` |
| SE2 | Sundsvall | Sundsvall | `10Y1001A1001A45N` |
| SE3 | Stockholm | Stockholm | `10Y1001A1001A46L` |
| SE4 | Malmö | Malmö | `10Y1001A1001A47J` |

- **Delivery day** is defined in `Europe/Stockholm` local time.
- **Gate closure (GCT)**: 12:00 Europe/Stockholm on the day before delivery. That is 11:00 UTC in winter (CET) and 10:00 UTC in summer (CEST). Always compute with `zoneinfo`; never hard-code offsets.
- **Resolution**: 15-minute prices for delivery days from 2025-10-01; hourly prices before that.
- **DST**: delivery days have 92, 96 or 100 quarter-hours (23, 24 or 25 hours). Past transitions to test: 2026-03-29 (23 h), 2026-10-25 (25 h). Upcoming: 2027-03-28 (23 h), 2027-10-31 (25 h).
- Prices can be **negative** and can **spike** to several hundred EUR/MWh. Never clip truth.
- **Unit**: EUR/MWh everywhere internally and on the dashboard. Keep SEK values from sources in raw data.

Notation used below: forecasts are issued on day **D** (local) for delivery day **T = D + 1**. At issue time the prices for day D are already known (they were published on D-1 around 13:00).

---

## 4. Forecast target

- **Official target**: the hourly average price per zone for each local delivery hour of T. From 2025-10-01 that is the mean of the four quarter-hour prices; before that, the hourly price. So each zone has 23, 24 or 25 target values per day.
  - Why hourly: consistent across the 15-minute switch, comparable with the literature (Lago et al. 2021) and with the external reference forecast, and manageable for the LLM.
- **Canonical hours**: internally, models work on 24 canonical hours. On a 23-hour day, canonical hour 2 does not exist and is dropped from the output. On a 25-hour day, the forecast for canonical hour 2 is used for both 02:00 hours. In training data, average the two 02:00 hours of a 25-hour day into canonical hour 2, and on a 23-hour day fill canonical hour 2 with the mean of hours 1 and 3 (for lag construction only; never as a truth value to score).
- Each model outputs **P50** per hour and zone. Models marked "intervals" also output **P10** and **P90** (an 80% interval).
- Quarter-hour forecasts are a v2 backlog item (Section 5.6).

---

## 5. Data sources

### 5.1 Prices, primary: elprisetjustnu.se (no key)

- URL pattern: `https://www.elprisetjustnu.se/api/v1/prices/{YYYY}/{MM}-{DD}_{ZONE}.json`
  Example: `https://www.elprisetjustnu.se/api/v1/prices/2025/10-01_SE3.json` (known to serve quarter-hour prices from 2025-10-01).
- Expected response (**VERIFY**): a JSON list of objects with `SEK_per_kWh`, `EUR_per_kWh`, `EXR`, `time_start`, `time_end`, timestamps in ISO 8601 with local offset.
- Tomorrow's file appears after the auction, around 13:00 Swedish time. Before that it is presumably a 404 (**VERIFY**, and handle any non-200 as "not yet available").
- History start date: **VERIFY** (believed to be late 2022). Use ENTSO-E for anything older or missing.
- Conversion: `EUR_per_kWh * 1000` gives EUR/MWh. **VERIFY** on at least five days that this matches ENTSO-E within 0.01 EUR/MWh.
- Be polite: at most 2 requests per second, cache every raw response, send a `User-Agent` containing the repo URL.
- Check the site for usage terms and attribution wording and follow them (put it in `DATA_SOURCES.md` and the dashboard footer).

### 5.2 Prices, secondary: ENTSO-E Transparency Platform (free token)

- Endpoint: `https://web-api.tp.entsoe.eu/api`, token in the `securityToken` query parameter, XML responses.
- Day-ahead prices: `documentType=A44`, `in_Domain` and `out_Domain` = the zone's EIC code, `periodStart`/`periodEnd` as `yyyyMMddHHmm` in UTC. The `entsoe-py` package (`EntsoePandasClient.query_day_ahead_prices`) is acceptable; a small own parser is also fine.
- Uses: (a) backfill history efficiently; (b) daily cross-check of truth; (c) fallback truth if elprisetjustnu fails.
- The token can take several working days to be approved. **The pipeline must work without it**: enable ENTSO-E features only if `ENTSOE_API_TOKEN` is set, and say so in the run log.

### 5.3 Weather forecasts: Open-Meteo (no key)

Free use is non-commercial, up to 10,000 calls per day, and requires attribution (data licensed CC BY 4.0). This project is non-commercial. Put the attribution in `DATA_SOURCES.md` and the dashboard footer.

Point-in-time correctness is the whole game here. Training features must be what a forecaster could actually have seen on the morning of D.

- **Primary, for training and live: Single Runs API**
  - Endpoint: `https://single-runs-api.open-meteo.com/v1/forecast`, same parameters as the Forecast API plus `run=YYYY-MM-DDTHH:MM` (UTC initialisation time, no seconds).
  - Model: ECMWF IFS HRES 9 km (**VERIFY** the exact `models=` value). Archived from 2024-03-14, four runs per day.
  - Use the **00 UTC run of day D** for target day T. A 00 UTC global run is typically accessible from about 04:00 to 06:00 UTC. Set `available_at_utc = run_init + 6 h` (conservative).
- **Fallback 1: Previous Runs API**
  - Endpoint: `https://previous-runs-api.open-meteo.com/v1/forecast`. Variables take a lead-time suffix, for example `temperature_2m_previous_day2`. Most models archived from January 2024.
  - Use only the `_previous_day2` suffix (forecast made at least 48 h before valid time). This is older information than the live forecaster has, so it is conservative and never looks ahead. **Never use `_previous_day1` for training**: for late hours of T it was issued after gate closure.
- **Fallback 2 (live only): Forecast API** `https://api.open-meteo.com/v1/forecast` with the same model. Record `weather_source: forecast_api_latest` and any run information the response exposes.
- **VERIFY at STOP 1** that Single Runs and Previous Runs work without a key on the free tier. If either does not, tell Emil before choosing an alternative.
- Variables (**VERIFY** names against the Forecast API docs): `temperature_2m`, `wind_speed_100m`, `wind_speed_10m`, `shortwave_radiation`, `cloud_cover`, `precipitation`.
- Request all locations in one call using comma-separated latitude/longitude lists.
- Every forecast records `weather_source` and `weather_run_init_utc`.

**Locations** (`config/locations.yaml`; coordinates are approximate, verify and adjust):

| Zone/area | Location | Approx lat, lon | Role |
|---|---|---|---|
| SE1 | Luleå | 65.58, 22.15 | load, temp |
| SE1 | Kiruna | 67.86, 20.23 | temp |
| SE1 | Piteå inland (Markbygden wind area) | 65.45, 20.90 | wind |
| SE2 | Sundsvall | 62.39, 17.31 | load, temp |
| SE2 | Östersund | 63.18, 14.64 | temp, wind |
| SE2 | Jämtland/Västernorrland wind belt | 63.00, 16.00 | wind |
| SE3 | Stockholm | 59.33, 18.07 | load, temp |
| SE3 | Göteborg | 57.71, 11.97 | load, temp, wind |
| SE3 | Uppsala | 59.86, 17.64 | load, temp |
| SE3 | Västerås | 59.61, 16.55 | load, temp |
| SE4 | Malmö | 55.60, 13.00 | load, temp, solar |
| SE4 | Kristianstad | 56.03, 14.16 | wind, solar |
| SE4 | Kalmar | 56.66, 16.36 | wind, solar |
| DE | Hamburg | 53.55, 9.99 | wind (neighbour) |
| DK1 | Esbjerg | 55.48, 8.45 | wind (neighbour) |
| NO1 | Oslo | 59.91, 10.75 | temp (neighbour) |
| FI | Helsinki | 60.17, 24.94 | temp (neighbour) |

Load-weighted temperature per zone = population-weighted mean of that zone's `load` locations (put rough population weights in the config and document the source).

### 5.4 Calendar

- `holidays` package, country Sweden. Derived flags: public holiday, bridge day ("klämdag": a weekday between a holiday and a weekend), day before a holiday, Midsummer Eve and Christmas Eve (treat as holiday-like even if not official public holidays; document the choice).

### 5.5 External reference forecast (optional, unofficial)

- `https://catch.unagieel.net/v1/forecast/{ZONE}.json`: a free, no-key, hourly 7-day forecast for SE1 to SE4 with 80% intervals, shared by a hobbyist on the Home Assistant community forum in July 2026. Field names are undocumented: inspect at STOP 1.
- Snapshot once per zone during the morning forecast job (before GCT), store the raw response, and extract only the forecast values for T (the file also contains settled prices; never use those as a forecast).
- Model id `external_unagi`, labelled on the dashboard: "Unofficial reference. Method unknown. Snapshot time is ours, not theirs." Link to the source.
- If the endpoint is down or its schema changes, record it as missing and carry on. One request per zone per day.

### 5.6 Backlog (not in v1; candidates for v2+ versions)

ENTSO-E day-ahead total load forecast (A65) and wind/solar forecast (A69): check publication times against GCT before using. Weekly hydro reservoir levels (A72). Generation unavailability (nuclear outages). Neighbouring zone prices for day D. Gas and carbon prices (no free API identified yet). Quarter-hour forecasts. Hourly EUR/SEK is not needed (prices are in EUR).

---

## 6. Competitors (model registry v1)

| id | Family | What it is | Intervals |
|---|---|---|---|
| `naive_d7` | naive | Same local hour, 7 days before T. Used as the rMAE denominator. | no |
| `naive_sd` | naive | Similar-day rule (Lago et al. 2021): if T is Tue to Fri, use day D (= T-1); if T is Sat, Sun or Mon, use T-7. | no |
| `lear_v1` | statistical | LEAR (lasso-estimated autoregressive), the strong statistical benchmark from Lago et al. 2021, adapted. | no |
| `gbm_v1` | ML | LightGBM quantile regression. | yes |
| `gbm_adaptive_v1` | ML | Same as `gbm_v1` but with exponential recency weights. This is the pre-registered "adjusts itself every day" model. | yes |
| `ensemble_v1` | combination | Mean of `lear_v1` and `gbm_v1` P50. Missing if either input is missing (no silent degradation). | no |
| `claude_v1` | LLM | Claude Sonnet 5.5 with the same information set. Live only. | yes |
| `external_unagi` | external | Unofficial public forecast snapshot (5.5). | yes, if provided |

`models/registry.yaml` holds, per id: `family`, `version`, `status` (active or retired), `effective_from`, `config_path`, `config_sha256`, `description`, `has_intervals` and, for a model that has ended, `last_delivery_day`. Each model also gets a model card at `models/<id>/README.md` (what it is, inputs, training rule, known weaknesses).

### 6.1 `lear_v1`

- Per zone, 24 separate linear models (one per canonical hour).
- Price transform: normalise by the calibration window's median and MAD, then apply `asinh` (variance-stabilising). Invert after prediction.
- Inputs: the zone's transformed prices for all 24 canonical hours on T-1, T-2, T-3 and T-7 (96 inputs); for the target hour, the zone's load-weighted temperature and wind index forecast for T; the same weather variables' daily means for T; weekday dummies (7).
- Estimation: pick the penalty with `LassoLarsIC(criterion="aic")` on the calibration window, then refit `Lasso` with that alpha. Standardise inputs.
- Calibration windows: 56, 84, 364 and 728 days. Use only windows fully covered by point-in-time data. Final P50 = mean across the available windows.
- Refit daily.

### 6.2 `gbm_v1`

- LightGBM, `objective="quantile"`, one model per zone per quantile (alpha 0.1, 0.5, 0.9), all hours in one model with canonical hour as a feature. Fixed seed.
- Training window: expanding, starting from the first date with point-in-time weather (2024-03-14 with Single Runs). Refit daily.
- Hyperparameters: fixed in `config/models/gbm_v1.yaml`. Tune once using only data that ends on 2025-06-30 (time-series cross-validation inside that period). Never tune on the backtest window. Document the procedure in the model card.
- After prediction, sort quantiles so that P10 <= P50 <= P90.
- Features (all point-in-time):
  - Calendar: canonical hour, weekday, holiday flags (5.4), day-of-year sin/cos, month.
  - Own-zone prices: same hour on T-1, T-2, T-7; daily mean, min, max, std on T-1 and T-7.
  - Cross-zone: daily mean price of all four zones on T-1 (captures spreads and coupling).
  - Weather for the target hour: zone load-weighted temperature; zone wind index (mean `wind_speed_100m` of the zone's wind sites, plus its cube clipped at 25 m/s as a crude power-curve proxy); `shortwave_radiation` for SE3 and SE4; neighbour wind (Hamburg, Esbjerg).
  - Weather daily aggregates for T: mean temperature and mean wind index per zone.
- Missing feature values: LightGBM handles NaN; log the share of missing per feature per run.

### 6.3 `gbm_adaptive_v1`

Identical to `gbm_v1` (same features, same hyperparameters, same seed), but each training row gets weight `0.5 ** (age_days / 60)` (half-life 60 days). Everything else is shared code; only the weight differs.

### 6.4 `ensemble_v1`

P50 = arithmetic mean of `lear_v1` and `gbm_v1` P50 per hour and zone.

### 6.5 `claude_v1`

- Model id pinned: `claude-sonnet-5-5`. If this model is ever retired, that is a new version (`claude_v2`), never a silent swap.
- Anthropic Python SDK. Use **structured outputs** with `output_config={"format": {"type": "json_schema", "schema": ...}}`. Check the current docs at `https://platform.claude.com/docs/en/build-with-claude/structured-outputs` before coding. Do not force a tool call with `tool_choice` (forced tool use returns an error on Sonnet 5.5). The response may contain thinking blocks: read the JSON from the text block, do not assume `content[0]`.
- JSON Schema features such as fixed array lengths may not be enforced by structured outputs. Validate in code: correct number of hours per zone (23/24/25), all numbers finite, P10 <= P50 <= P90, values within a sanity range (-500 to 5000 EUR/MWh). On failure, retry once with the validation error appended to the prompt. If it fails again, mark the forecast failed.
- Prompt: a frozen file `prompts/claude_v1.md` (its SHA-256 goes in the registry). The prompt explains the task and the output format and contains only data:
  - hourly prices for all four zones from T-14 to T-1 (T-1 = D, known at issue time),
  - the hourly weather summary per zone for T (temperature, wind index, solar),
  - calendar facts for T and the previous days.
  - It must NOT include other models' forecasts (independence), no web access, no tools.
- Output: for each zone, a list of `{hour_local, p10, p50, p90}` plus a `rationale` string of at most 80 words.
- Log per day to `logs/claude/{T}.json`: full prompt text, model id, response JSON, token usage, estimated cost in USD, latency. Never log the API key.
- Cost guard: env var `CLAUDE_MAX_MONTHLY_USD` (default 10). Sum logged costs for the current month; skip with status `skipped_budget` if exceeded.
- If `ANTHROPIC_API_KEY` is not set, status `skipped_no_key` (so forks of the repo still run).
- Expected cost: roughly 10 to 15 thousand input tokens and about 3 thousand output tokens per day, around USD 0.05 per day at Sonnet 5.5 list prices ($2 input / $10 output per million tokens). Report the actual monthly cost on the dashboard.

---

## 7. Daily operations (GitHub Actions)

Cron times are UTC. The cron only wakes the job; all date logic uses `zoneinfo` and is idempotent, so running a job twice is harmless. Avoid scheduling on the hour (scheduled runs can be delayed at busy times).

### 7.1 `forecast.yml`

Schedules: the Cloudflare Worker (`ops/dispatch-worker/`) starts it through `workflow_dispatch` at 06:50, 07:50 and 08:50 UTC (three attempts, all before the earliest GCT of 10:00 UTC in summer). GitHub's own schedule is the backup: `37 * * * *`, every hour, because GitHub starts scheduled runs 3 to 22 hours late (since 2026-12-25; before that `42 6`, `54 7` and `48 8`). `spf audit` counts the mornings on which one of its runs started between 06:30 UTC and GCT. By hand: `workflow_dispatch` with inputs `date` (optional) and `dry_run` (boolean).

Steps (`uv run spf forecast`):
1. Compute D (today in Europe/Stockholm), T = D + 1, GCT, issue time = now.
2. If it is before 06:30 UTC on D (live runs only), or if every active model already has a forecast file for T, write nothing and exit successfully. The workflow then commits nothing and deploys nothing.
3. If now >= GCT: write forecasts anyway but flag `on_time: false`, and log a "late" event (they will not be scored officially).
4. Ingest: make sure prices up to and including D are stored (fetch if missing); fetch the weather run; snapshot the external forecast.
5. Build the feature snapshot with availability assertions. Save `forecasts/{T}/inputs.parquet` and its SHA-256.
6. Run every active model that has no file for T yet. Catch and log failures per model.
7. Write `forecasts/{T}/{model_id}.json`, append to the ledger, commit `forecast: {T} ({n_ok}/{n_active} models)`, push (with `git pull --rebase` and up to 3 retries).
8. Call the site workflow to rebuild and deploy.

### 7.2 `score.yml`

Schedules: the Cloudflare Worker at 12:35, 14:35, 17:35 and 21:35 UTC, and GitHub's own `30 12 * * *`, `18 14 * * *`, `44 17 * * *`, `14 21 * * *`. Also `workflow_dispatch`.

Steps (`uv run spf score`):
1. For each delivery day with forecasts but no score (look back 7 days): fetch truth from elprisetjustnu (fallback ENTSO-E), validate the number of periods, and cross-check against ENTSO-E if the token is set (flag differences above 0.01 EUR/MWh).
2. Compute daily scores (Section 8), update summaries, rolling metrics and statistical tests.
3. If a calendar month just ended, generate `reports/monthly/{YYYY-MM}.md`.
4. Update the README leaderboard between `<!-- LEADERBOARD:START -->` and `<!-- LEADERBOARD:END -->`.
5. Health check (Section 7.5).
6. Commit `score: {T}`, push, deploy the site.

### 7.3 `site.yml`

Reusable workflow (`workflow_call`) plus `workflow_dispatch`. Builds `site/` (including `site/data/*.json`) and deploys with `actions/upload-pages-artifact` and `actions/deploy-pages` (permissions `pages: write`, `id-token: write`). Pages source must be set to "GitHub Actions". Deployment must be explicit because pushes made with `GITHUB_TOKEN` do not trigger other workflows or a Pages build.

### 7.4 `ci.yml` (on push and pull request)

- `ruff check`, `ruff format --check`, `pytest`.
- Validate every forecast and score file against its JSON schema.
- Immutability check: for every commit in the push range, `git diff --name-status` on `forecasts/` may contain only added (`A`) files. Any `M` or `D` fails the build.
- Ledger chain verification (Section 10.3).

### 7.5 Health monitoring and `keepalive.yml`

- Health check (in `spf score` and as `spf health`): if a live model has no forecast for tomorrow with status `ok` and issued on time after the last forecast attempt, or tomorrow's truth is still missing at the 21:13 UTC run, open or update a GitHub issue labelled `pipeline-health` (permission `issues: write`). It names each model with its status and error. GitHub then emails Emil. An open issue gets a comment only when the problems have changed, and it is closed automatically once healthy. Dated reminders in `config/settings.yaml` open issues of their own.
- `keepalive.yml`: runs on the 1st and 15th of each month and calls `gh workflow enable` for every workflow with a schedule: `forecast.yml`, `score.yml`, `audit.yml`, `ci.yml` and `keepalive.yml` itself (permission `actions: write`). GitHub disables scheduled workflows in public repos after 60 days without repository activity, and it is unclear whether bot commits count, so do not rely on them.

### 7.6 Workflow conventions

- One shared concurrency group `pipeline` for `forecast.yml` and `score.yml` with `cancel-in-progress: false`, so they never push at the same time, and `queue: max`, so a new run never cancels one that waits. `site.yml` has its own group `pages`.
- Explicit `permissions` per job (least privilege). `timeout-minutes: 30`.
- Python 3.12 via `astral-sh/setup-uv` with caching. Every action is pinned to a commit, with its release in a comment.
- Secrets: `ANTHROPIC_API_KEY`, `ENTSOE_API_TOKEN` (optional).
- Each forecast and score file stores `code_commit` (`GITHUB_SHA`) and `github_run_url`, so anyone can match a file to the server-side run log.

---

## 8. Scoring and statistics

Only on-time forecasts count. Per model, zone and delivery day:

- **MAE** and **RMSE** over the day's hours.
- **Daily-average error**: |predicted daily mean minus actual daily mean|.
- **Pinball loss**, averaged over P10/P50/P90 (models with intervals).
- **80% interval coverage** (share of hours with truth inside [P10, P90]) and mean interval width.
- **Cheapest 3-hour window regret**: the model picks the contiguous 3-hour block with the lowest predicted mean; regret = actual mean price in that block minus the actual mean of the truly cheapest block (EUR/MWh). Also record a hit flag. This is the "if you charged your car when the model said" metric.
- **Direction**: whether the sign of (predicted daily mean of T minus actual daily mean of D) matches the actual sign.

Aggregates: since launch, rolling 30 days, per calendar month; per zone and an all-zone average.

- **rMAE** = model MAE / `naive_d7` MAE over the same days (definition from Lago et al. 2021, where the naive forecast is built on the evaluation data).
- Model comparisons use **common days only** (both models on time), and always report `n`.
- **Diebold-Mariano test, multivariate L1 version** (Lago et al. 2021): daily loss differential `d_t = mean_h |e_A,t,h| - mean_h |e_B,t,h|` (mean, so DST days are comparable). One-sided test that A is better than B. Report the standard DM statistic and, as robustness, a Newey-West (HAC) version. Pairs: every model vs `naive_sd`, and every model vs `gbm_v1`.
- Show tests only from 30 common days. Formal conclusions only at the pre-registered checkpoints, with Holm correction across the pre-registered hypothesis family.
- Every metric and the DM test get unit tests with hand-computed fixtures.

---

## 9. Repository layout

```
sweden-power-forecast/
  README.md                 portfolio-quality front page, auto-updated leaderboard
  CLAUDE.md                 rules and layout for future Claude Code sessions
  SPEC.md                   this file
  PREREGISTRATION.md        hypotheses and analysis plan (append-only after launch)
  METHODOLOGY.md            data, models, scoring, integrity, in plain language
  DATA_SOURCES.md           every source, endpoint, licence, attribution
  CHANGELOG.md              every model version and pipeline change, dated
  LICENSE                   MIT for code (data follows each source's terms)
  pyproject.toml, uv.lock
  .env.example              variable names only
  config/
    settings.yaml           zones, timezone, cron intent, budget, paths
    locations.yaml
    models/*.yaml           one per model version
  models/
    registry.yaml
    <model_id>/README.md    model cards
  prompts/claude_v1.md
  src/spf/
    cli.py                  entry point: spf <command>
    timeutil.py             delivery day, GCT, DST, canonical hours
    sources/                elpris.py, entsoe.py, openmeteo.py, external.py
    data/                   store.py, validate.py, features.py
    models/                 base.py, naive.py, lear.py, gbm.py, ensemble.py, claude.py
    pipeline/               forecast.py, score.py, backfill.py, backtest.py
    eval/                   metrics.py, dm_test.py, reports.py
    site/build.py
    ledger.py
    health.py
  data/
    raw/                    immutable raw API responses (gzip JSON), by source and date
    processed/              rebuildable parquet tables (prices_hourly, weather_features)
  forecasts/{T}/            {model_id}.json and inputs.parquet (immutable)
  scores/daily/{T}.json
  scores/summary.json
  ledger/forecasts.csv
  logs/claude/{T}.json
  logs/runs/{YYYY-MM}.jsonl one line per job run
  backtest/                 backtest outputs and report (clearly labelled)
  reports/monthly/
  site/                     static dashboard source; site/data/ is generated
  tests/
  .github/workflows/        forecast.yml, score.yml, site.yml, ci.yml, keepalive.yml
```

**CLI** (`uv run spf ...`): `backfill --start --end`, `forecast [--date] [--dry-run]`, `score [--date] [--dry-run]`, `backtest --start --end`, `site build`, `site serve`, `verify` (ledger + immutability + schemas), `health`.

`--dry-run` runs everything but writes to a temporary directory and never commits.

---

## 10. File formats

### 10.1 Forecast file `forecasts/{T}/{model_id}.json`

```json
{
  "schema_version": 1,
  "model_id": "gbm_v1",
  "target_date": "2026-12-09",
  "issued_at_utc": "2026-12-08T06:44:12Z",
  "gate_closure_utc": "2026-12-08T11:00:00Z",
  "on_time": true,
  "status": "ok",
  "code_commit": "<sha>",
  "github_run_url": "https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/<id>",
  "config_sha256": "<sha256>",
  "inputs": {
    "prices_through": "2026-12-08",
    "weather_source": "single_runs_ecmwf_ifs",
    "weather_run_init_utc": "2026-12-08T00:00Z",
    "input_snapshot_sha256": "<sha256>"
  },
  "unit": "EUR/MWh",
  "zones": {
    "SE3": [
      {"hour_start_utc": "2026-12-08T23:00:00Z", "hour_local": "00:00", "p10": 41.2, "p50": 55.0, "p90": 78.9}
    ]
  },
  "notes": null
}
```

`status` is one of `ok`, `failed`, `skipped_no_key`, `skipped_budget`, `missing_source`. Failed models still get a file (with `zones: {}` and an `error` field) so the record shows the failure.

### 10.2 Score file `scores/daily/{T}.json`

Truth per zone and hour (with source and cross-check result), then per model and zone: all metrics from Section 8, `on_time`, and `scored: true/false` with a reason.

### 10.3 Ledger `ledger/forecasts.csv`

Columns: `target_date, model_id, path, sha256, issued_at_utc, on_time, prev_chain_hash, chain_hash`, where `chain_hash = sha256(prev_chain_hash + sha256 + path)`. `spf verify` recomputes the chain and every file hash.

### 10.4 Site data `site/data/*.json`

`latest.json` (tomorrow's forecasts and truth if available), `leaderboard.json`, `timeseries.json` (rolling metrics), `registry.json`, `status.json` (last runs, failures, missed days, Claude cost this month). Keep the total under 1 MB.

---

## 11. Dashboard (GitHub Pages)

Static site, no build step, plain HTML/CSS/JS. One small charting library loaded from a pinned version or vendored into `site/assets/`. It must match the visual identity of Emil's portfolio (`emildavidzzon.github.io`) and Emil.ai:

- Background ("paper") `#f2f4f1`, text ("ink") `#18202b`.
- Fonts: Schibsted Grotesk (UI and headings) and Newsreader (serif body text).
- `claude_v1` is drawn in the Emil.ai Sonnet colour `#a26f0c`. Naive models in greys. Choose the other model colours to be colour-blind-safe with sufficient contrast on `#f2f4f1`, and use them consistently everywhere.

Sections, top to bottom:

1. **Header**: title, one sentence on what this is, a status pill (last successful run, "on track" or "issue open"), and "Day N of the experiment".
2. **Tomorrow**: zone tabs (SE3 default). Chart of each model's P50 for T, with the `gbm_v1` P10 to P90 band. After the auction, the actual price line is overlaid. Below it, a small table of each model's predicted daily mean vs actual.
3. **Leaderboard**: since launch and last 30 days, per zone and all zones. Columns: MAE, rMAE, coverage, cheapest-window regret, n days. Sortable. "Interim" badge until the first pre-registered checkpoint.
4. **Error over time**: rolling 30-day MAE per model, with vertical markers where new model versions went live.
5. **The four zones**: actual daily average prices SE1 to SE4 over the experiment, to show why zones matter.
6. **Claude's note**: the latest `claude_v1` rationale (clearly labelled as model output).
7. **How it works and the rules**: plain-language explanation of point-in-time data, gate closure, immutability, versioning; links to `PREREGISTRATION.md`, `METHODOLOGY.md`, the ledger, `CHANGELOG.md` and the Actions run history.
8. **Footer**: data attribution (elprisetjustnu.se, ENTSO-E, Open-Meteo CC BY 4.0, the external forecast), a link back to the portfolio site, last updated time.

Requirements: mobile-first and responsive; accessible (semantic HTML, aria labels on charts, table fallbacks, tabular numerals); fast (under 1 MB total); readable by someone who knows nothing about electricity markets (a short "what am I looking at" line per section).

---

## 12. Backfill and backtest (pre-launch sanity check, not a result)

- **Backfill**: prices for all zones from 2024-01-01 to today (ENTSO-E if the token exists, otherwise elprisetjustnu at a polite rate); weather from 2024-03-14 (Single Runs, 00 UTC run of each day) or January 2024 (Previous Runs `_previous_day2`). Store raw responses and build processed tables. Produce a coverage table (days per source, per zone, gaps).
- **Backtest**: walk-forward from 2025-07-01 to the day before launch, using exactly the live code path with a simulated issue time of 08:00 UTC on each D and availability assertions switched on. All models except `claude_v1` and `external_unagi`. Daily refit if the full run takes under about 60 minutes locally; otherwise weekly refit, documented in the report as a deviation from live.
- Output `backtest/report.md` plus JSON: the Section 8 metrics per model and zone, monthly breakdown, DM tests, and a plain statement that this is a backtest.
- **Leakage audit**: (a) a unit test that builds features for a date and proves no input has `available_at_utc` after the issue time; (b) a "shift test" that re-runs a short backtest with all weather features lagged one extra day and reports how much accuracy changes. If results look better than the Nord Pool results in Lago et al. 2021, treat that as an alarm and investigate before launch.

---

## 13. Pre-registration (draft for Emil to finalise)

Create `PREREGISTRATION.md` from the template below. Emil must review and edit it at STOP 4; the hypotheses are his. It is committed before the first live forecast and is append-only afterwards.

```
# Pre-registration: Sweden Power Forecast
Registered: <date, commit SHA>
First official delivery day (launch): <date>

## Primary endpoint
SE3 hourly MAE of gbm_v1 compared with naive_sd over the first 180 delivery days
on which both have on-time forecasts.

## Hypotheses (directional unless stated)
H1  gbm_v1 has lower MAE than naive_sd in SE3.
H2  gbm_v1 has lower MAE than naive_sd in SE4.
H3  lear_v1 has lower MAE than naive_sd in SE3.
H4  gbm_v1 vs lear_v1 in SE3: no directional prediction (two-sided).
H5  claude_v1 has higher MAE than gbm_v1 in SE3.   <- Emil: keep or flip, your call
H6  gbm_v1 80% interval coverage in SE3 is between 75% and 85%.
H7  gbm_adaptive_v1 vs gbm_v1: exploratory, two-sided.

## Tests
Multivariate L1 Diebold-Mariano test (Lago et al. 2021), alpha = 0.05,
Holm correction across H1 to H5. H6 and H7 are exploratory.

## Checkpoints
Day 30: first descriptive look, no tests.
Day 90: interim, descriptive plus tests labelled interim.
Day 180: primary analysis.
Day 365: final analysis. The experiment runs at least 365 days.

## Exclusions
Late forecasts; days without confirmed auction results; documented source outages.
All exclusions are listed in the monthly reports.

## Change rules
New model versions follow the change budget in SPEC.md Section 2. They are
analysed separately from their effective date and never replace v1 in H1 to H7.

## What would count as a negative result
If H1 fails at day 180, the conclusion is that this ML setup does not beat a
naive benchmark on live Swedish prices, and that will be reported as the headline.

## Amendments
(none)
```

---

## 14. Testing

- `timeutil`: delivery day boundaries, GCT in winter and summer, DST days (23 and 25 hours) for 2026 and 2027, canonical hour mapping both ways.
- Sources: parsers tested against recorded real responses saved at STOP 1 as fixtures (no network in tests).
- Validation: wrong period counts, NaN, duplicates, out-of-range values.
- Features: the time-travel test (Section 12) and point-in-time assertions.
- Models: naive rules on hand-made data (including the Monday/weekend rule); LEAR and GBM smoke tests on small synthetic data; quantile ordering; deterministic output with fixed seeds.
- Claude: response parsing and validation with a mocked client, including malformed output, wrong hour counts and the retry path. No real API calls in tests.
- Scoring: every metric and the DM test against hand-computed fixtures.
- Ledger and immutability: tampering with a forecast file must make `spf verify` fail.
- End to end: `spf forecast --dry-run` and `spf score --dry-run` on recorded fixtures for one normal day and one DST day.

Target: all tests pass in CI in under 3 minutes.

---

## 15. Documentation and portfolio

**README.md** (this is the first thing recruiters see):
1. Title and a one-sentence pitch; link to the live dashboard at the top.
2. A small auto-updated status line and the leaderboard table between the markers.
3. "What this is" in four sentences, for a non-expert.
4. "Why it is credible": forecasts made before the auction, committed by GitHub Actions, immutable, pre-registered, all failures shown.
5. How it works: a simple diagram (Mermaid) of the daily cycle (morning forecast, 12:00 gate closure, ~13:00 results, afternoon scoring, dashboard).
6. The competitors table.
7. Results so far (live) and a clearly separate "Backtest" link.
8. Reproduce it locally (uv commands).
9. Data sources and attribution; licence.
10. Author: Emil Fekete Davidsson, link to `https://emildavidzzon.github.io`.

**METHODOLOGY.md**: the full method in plain language, with the literature reference:
Lago, J., Marcjasz, G., De Schutter, B., and Weron, R. (2021). Forecasting day-ahead electricity prices: A review of state-of-the-art algorithms, best practices and an open-access benchmark. *Applied Energy*, 293, 116983. https://doi.org/10.1016/j.apenergy.2021.116983

**Portfolio snippet**: at the end of the build, output an HTML block that matches the existing project markup on `emildavidzzon.github.io` (do not edit that repo; just print the snippet for Emil):

```html
<article class="project">
  <h3>Sweden Power Forecast</h3>
  <p class="role">A live, pre-registered forecasting experiment on Swedish electricity prices</p>
  <p class="text">Every morning before the Nordic day-ahead auction closes, seven models, including
  a gradient-boosted model, a lasso benchmark from the literature and Claude, forecast tomorrow's prices
  in SE1 to SE4. Every afternoon they are scored against the real auction results.
  Forecasts are committed by GitHub Actions and can never be edited, so the track record is public and tamper-evident.</p>
  <ul class="links">
    <li><a href="https://emildavidzzon.github.io/sweden-power-forecast/">Live dashboard</a></li>
    <li><a href="https://github.com/EmilDavidzzon/sweden-power-forecast">Code and full history</a></li>
  </ul>
  <p class="stack">Python, LightGBM, scikit-learn, Claude API, GitHub Actions, GitHub Pages.</p>
</article>
```

(Update the model count and wording to match what was actually built.)

---

## 16. Build order with checkpoints

1. **Scaffold**: uv project, layout from Section 9, `CLAUDE.md`, `.env.example`, `.gitignore`, config files, `ci.yml`, `timeutil.py` with its tests.
2. **Sources**: implement each source and call it live. Save real responses as test fixtures.
   **STOP 1**: show for each source the URL called, a short sample, the actual field names, every difference from this spec, whether the Open-Meteo Single Runs and Previous Runs APIs work on the free tier, the elprisetjustnu history start date, the EUR cross-check result if ENTSO-E is available, and what the external forecast JSON looks like.
3. **Storage, validation, backfill** (Section 12).
   **STOP 2**: show the coverage table and any gaps.
4. **Features** with availability assertions and the time-travel test.
5. **Models**: naive, LEAR, GBM (tuned on data ending 2025-06-30), adaptive GBM, ensemble; registry and model cards.
6. **Scoring and statistics** with fixture tests.
7. **Backtest and leakage audit**.
   **STOP 3**: show `backtest/report.md`, the shift-test result, and anything that looks suspicious.
8. **Claude forecaster**: implement with mocked tests, then make one real call for a dry-run date. Show the parsed output, the rationale and the actual cost.
9. **External reference snapshot.**
10. **Ledger, immutability check, health issue logic.**
11. **Dashboard**: build `site/`, run `spf site serve`, check it on desktop and mobile widths.
12. **Workflows**: all five. Run `spf forecast --dry-run` and `spf score --dry-run` end to end locally.
13. **Docs**: README, METHODOLOGY, DATA_SOURCES, CHANGELOG (`v1.0.0`), PREREGISTRATION draft.
    **STOP 4**: Emil reviews and edits `PREREGISTRATION.md` and confirms the GitHub settings (secrets, workflow permissions, Pages source). Do not continue until he says go.
14. **Launch**: commit, push, tag `v1.0.0`, run `forecast.yml` via `workflow_dispatch`, confirm the files, ledger and dashboard. The first official delivery day is the first T whose forecast was produced on time by the scheduled run; record it in `PREREGISTRATION.md` and `CHANGELOG.md` (this one fill-in before the first scored day is allowed).
    **STOP 5**: show the live dashboard URL, the first forecast commit and its Actions run.
15. **Portfolio snippet** (Section 15).

---

## 17. Definition of done

- [ ] All five workflows exist, run green, and use least-privilege permissions.
- [ ] A scheduled morning run produces on-time forecasts for all active models and commits them.
- [ ] A scheduled afternoon run scores them, updates the README leaderboard and redeploys the dashboard.
- [ ] `spf verify` passes; tampering with any forecast file makes CI fail.
- [ ] Point-in-time assertions are active in both live and backtest code paths; the time-travel test passes.
- [ ] Backtest report exists and is clearly separated from live results.
- [ ] Claude forecaster works, validates its output, logs cost, respects the budget and skips cleanly without a key.
- [ ] The pipeline works without the ENTSO-E token.
- [ ] Health issues open and close automatically; keepalive workflow present.
- [ ] Dashboard matches the portfolio's visual identity, works on mobile, shows status, missed days and attribution.
- [ ] README, METHODOLOGY, DATA_SOURCES, CHANGELOG, PREREGISTRATION and model cards are written and accurate.
- [ ] `CLAUDE.md` captures the hard rules for future sessions.
- [ ] Tests pass in CI in under 3 minutes; no secrets anywhere in the history.
