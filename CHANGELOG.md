# Changelog

Every model version, data change and rule change of the live experiment, newest first.

**Rules for model versions** (SPEC.md Section 2). A version's recipe never changes after its `effective_from` day. A change is a new version id (for example `gbm_v2`) that runs next to the old one. At most one new version per model family every 28 days. Each new version is added to `models/registry.yaml` and to this file with an `effective_from` at least one day after the commit, and is analysed separately from that day; it never replaces v1 in the pre-registered hypotheses. Retired versions keep their history.

## 2026-12-25: a backup that comes in time

No model version, model configuration, prompt, forecast or stored score was changed, and forecasts are computed exactly as before.

- **GitHub's own schedule starts `forecast.yml` every hour** (at 37 minutes past) instead of at 06:42, 07:54 and 08:48 UTC. It is the backup for the Cloudflare Worker, but from 5 to 25 December it never started a forecast run between 06:30 UTC and gate closure: it started all its runs, 3 to 22 hours late. With those delays, an hourly schedule would have given at least two starts in time every morning (an estimate, METHODOLOGY.md, section 2). A run that comes too early or finds the forecasts made does nothing: no commit, no Claude call, no new dashboard, no issue.
- **A waiting run is no longer cancelled by a newer one** (`queue: max` in `forecast.yml` and `score.yml`). It had not happened, but with more runs it could have hit the Worker's forecast.
- **The monthly audit counts the mornings** on which GitHub's schedule started a run in time, from 27 December. If more than one in five had none, it opens an issue. That is no error in the record, so the audit itself does not fail.

## 2026-12-25: ready to run by itself

No model version, model configuration, prompt, forecast or stored score was changed, and forecasts are computed exactly as before.

- **The health check** now opens the issue when a live model has no forecast that is `ok` and on time, and names the model, its status and its error. Before, a file was enough, and the last attempt of the morning also writes a file for a model that failed. An open issue gets a comment only when its problems have changed. A scoring run that starts after midnight no longer closes an issue about the morning before. Missed days in the dashboard's data follow the same rule.
- **A model can have a last delivery day** (`last_delivery_day` in `models/registry.yaml`). No model has one now. After it the model is not run and not expected, and every forecast on record is still scored. The steps are in [docs/when-a-model-ends.md](docs/when-a-model-ends.md).
- **`/checkpoint 30`, `90`, `180` and `365`** in Claude Code help Emil to write, check and publish the four notes of the report. Four dated reminders open as issues on GitHub.
- **Every GitHub action is pinned to a commit**, the same code that ran before. `keepalive.yml` now covers every workflow with a schedule. The Worker's guide says how to renew its token.
- **The audit** no longer stops with an error on a day when Claude failed in one attempt and answered in a later one. It also repeats two rare kinds of day correctly: when prices were published a day late, and when the weather came from the last fallback. Its verdict on the real record is the same as before.
- **The dashboard** lists missed days, and the badge "Interim" goes away at the primary analysis. The report says when a model has ended. All three were found by simulating the whole year.
- **Corrections in the documents and the report**, found in a last reading. Among them: a scored day is compared with ENTSO-E only if ENTSO-E answers (it did not for SE4 on delivery day 2026-12-26), and the start condition for LEAR's calibration windows was missing from the README and METHODOLOGY.md.

## 2026-12-23: wider price check

No model version, model configuration, prompt, forecast or stored score was changed.

- **A zone-day of prices is now rejected as broken data below -1000 EUR/MWh instead of below -500.** The auction has allowed prices down to -600 since delivery day 2026-05-29, so a real price could have made a day count as missing. It never happened: every stored price passes both the old and the new range, and the processed prices are identical. The upper limit stays at 5000; the auction's maximum is 4000.
- `claude_v1` still checks its own answers against -500 to 5000. That range is in its frozen configuration.
- The figures in finding F12 of [docs/AUDIT_AND_REPORT_SPEC.md](docs/AUDIT_AND_REPORT_SPEC.md) are corrected, as in the audit itself.
- The report says more exactly how the design was made: drafted with Claude, reviewed and approved by Emil before it was registered.

## 2026-12-23: the report

No model version, configuration, prompt, forecast, stored score or existing package version was changed.

- **A PDF report** with theory, proofs, models, backtest and live results is published next to the dashboard. `report.yml` rebuilds it after every score run that adds something. It runs on its own: if it fails, the forecasts, the scores and the dashboard go on, the last good PDF stays online and an issue is opened.
- **Amendment 4** (comparisons without 11 and 12 December) and **amendment 8** (bootstrap interval for H6, from day 90 only) are implemented in `spf.eval.supplements`.
- **Dashboard:** a section for the three test checkpoints, which until day 90 only says when the first look comes, and a link to the report.
- New dependency group `report` (matplotlib), installed only by `report.yml`.

## 2026-12-23: nine amendments to the pre-registration

Approved by Emil and appended to [PREREGISTRATION.md](PREREGISTRATION.md) after 20 live days had been seen; each one says what was known. Nothing above "Amendments" was changed, and no model version, forecast or stored score.

- They settle: no tests before day 90 (1), the formulas for H1 to H5 (2), the deciding statistic (3), an extra analysis without 11 and 12 December (4), which days are used (5), interim and final analysis (6), an early end of `claude_v1` (7), a bootstrap interval for H6 (8) and the zone of H7 (9).
- **Code changed to match amendment 6.** Tests are computed at three checkpoints, each on a fixed range of days: day 90 (days 1 to 90), the primary analysis and day 365. Before, H1 to H7 and the descriptive tests would have been updated every day from day 90. The day 365 results no longer mark hypotheses as supported; they are labelled as not replacing the primary conclusions.
- Numbers 4 and 8 belong to the report and came with it (see above).

## 2026-12-23: audit fixes

No model version changed: same recipes, configurations, prompts and locked packages. No forecast file and no stored score was changed. The audit is in [docs/audit/2026-12.md](docs/audit/2026-12.md).

**Statistics**

- No test is computed or shown before day 90, as pre-registered. The code would have shown tests from 30 common days, first on 2027-01-02. None had been computed on live data.
- H1 to H7 are evaluated exactly as registered: H4 two-sided, H5 in the direction "`claude_v1` is worse", Holm over H1 to H5. Before, only one-sided tests against two references existed, without correction. All other comparisons are now labelled descriptive.
- One function sets the phase (start, descriptive, interim, primary, final) for scoring, dashboard, README and reports. Before, the scores said "interim" for ever and the dashboard's label would have disappeared at day 30.

**Scores**

- When two blocks of three hours have the same forecast mean, the earliest is now picked, as documented. A rounding error could pick the later one. **Known exception:** `claude_v1`, SE1, 2026-12-11 is stored with regret 0.00 and a hit; the rule gives 1.93 and a miss. It is left as stored.

**Operations**

- A score run that finds nothing new no longer commits or redeploys the site.
- The monthly report waits until every day of the month is scored or past the retry window, and lists all missing days and days with weaker inputs.
- Dated reminder issues: Claude's model may be retired (from 2027-08-01), and the backup trigger's token expires (from 2027-11-01). Issues no longer close each other.
- New forecast files record the processor and the CPU features numpy used. Files of naive models no longer say `weather_fallback: true`.
- The 00 UTC weather runs of 2026-12-10 and 2026-12-11, never stored, are blocked in `config/settings.yaml`: fetching them now would change later training data.
- `spf audit` and a monthly `audit.yml` check the whole record and repeat past forecasts.

## 2026-12-11: pipeline fix after forecasts issued too early

No model version changed: same recipes, configurations and prompts. No forecast file was changed.

**Incident.** GitHub's scheduler started forecast runs 15 to 17 hours late, after midnight in Stockholm. The job then forecast the *next* delivery day, hours before that day's 00 UTC weather run existed, and first write wins, so the morning runs had nothing left to do. Two delivery days are affected:

| Delivery day | Models | Issued (UTC) | Weather used |
|---|---|---|---|
| 2026-12-11 | all seven | 2026-12-09 23:43 | the 00 UTC run of 2026-12-09, a day older than planned |
| 2026-12-12 | `naive_d7`, `naive_sd`, `gbm_v1`, `gbm_adaptive_v1`, `claude_v1` | 2026-12-10 23:33 | none (`weather_source: missing`); the naive models use none anyway |
| 2026-12-12 | `lear_v1`, `ensemble_v1` | 2026-12-11 00:46 | Open-Meteo Forecast API; the ensemble averages this LEAR forecast with the weather-less `gbm_v1` |

Prices were complete in all of them. **They stay in the official record**: they were issued on time, and under first write wins no forecast is replaced, rerun or excluded. The 00 UTC runs of 2026-12-10 and 2026-12-11 were never fetched, so these two days also keep substitute weather in the training data.

**Changes**

- A live run issues no forecast for T before 06:30 UTC on T - 1. An earlier run logs "too early", exits cleanly and commits nothing.
- Models that use weather wait for the 00 UTC run of T - 1. Only the last attempt (from 08:45 UTC) may fall back to older weather, and every forecast file now records it (`inputs.weather_fallback`).
- With no weather at all, those models are recorded as `missing_source` instead of forecasting without it.
- The fallback now works. The Forecast API response was always stamped later than the run's issue time, so the point-in-time check rejected it in the run that fetched it; the issue time now moves to the fetch. The Previous Runs fallback is now fetched live, and a failing weather source no longer stops the job.
- Health check: no more false alarms from runs between midnight in Stockholm and midnight UTC, and a GitHub API error is retried instead of failing the score run and blocking the dashboard.

## 2026-12-03: v1.0.0, launch

- **Date:** 2026-12-03
- **First official delivery day:** 2026-12-05
- **Tag and commit:** `v1.0.0`, `2879db0`
- **Pre-registration:** [PREREGISTRATION.md](PREREGISTRATION.md), committed before the first live forecast.

### Competitors

All take `effective_from` = the first official delivery day. Configurations are pinned by SHA-256 in [models/registry.yaml](models/registry.yaml); the model cards are in `models/<id>/README.md`.

| Model | Family | What it is | Intervals | Status |
|---|---|---|---|---|
| `naive_d7` | naive | Same hour seven days earlier; the rMAE denominator | no | active |
| `naive_sd` | naive | Similar-day rule (Lago et al. 2021) | no | active |
| `lear_v1` | statistical | LEAR, calibration windows 56, 84, 364 and 728 days | no | active |
| `gbm_v1` | machine learning | LightGBM quantile regression, 32 features, expanding window; conformal (CQR) intervals after a 28-day live warm-up | yes | active |
| `gbm_adaptive_v1` | machine learning | `gbm_v1` with recency weights, half-life 60 days; same conformal intervals | yes | active |
| `ensemble_v1` | combination | Mean of the `lear_v1` and `gbm_v1` medians | no | active |
| `claude_v1` | large language model | Claude Sonnet 5.5 (`claude-sonnet-5-5`), frozen prompt `prompts/claude_v1.md`, live only | yes | active |
| `external_unagi` | external | Unofficial public forecast snapshot | yes | disabled (no permission to republish) |

### Data

- Prices: elprisetjustnu.se (truth, inputs and the committed history from 2024-01-01); ENTSO-E Transparency Platform as a daily cross-check only, never stored.
- Weather: Open-Meteo, ECMWF IFS 00 UTC runs from the Single Runs archive (from 2024-03-14), with Previous Runs and the live Forecast API as fallbacks.
- Point-in-time rules and sources: [METHODOLOGY.md](METHODOLOGY.md), [DATA_SOURCES.md](DATA_SOURCES.md).

### Operations

- `forecast.yml` at 06:42, 07:54 and 08:48 UTC; `score.yml` at 12:30, 14:18, 17:44 and 21:14 UTC; a backup trigger (`ops/dispatch-worker/`, Cloudflare cron calling `workflow_dispatch`) at 06:50, 07:50, 08:50 and 12:35, 14:35, 17:35, 21:35 UTC; `site.yml` deploys the dashboard; `keepalive.yml` keeps the schedules enabled; `ci.yml` runs lint, tests and `spf verify`.
- Scheduled runs switched on by the repository variable `SPF_LIVE=true` at launch.
- Official forecast: the first on-time forecast per model and delivery day, whatever triggered the run. First write wins; a model that is not `ok` is written only by the last attempt (from 08:45 UTC), earlier attempts retry it. Every forecast file records its trigger.
- On time is also checked on GitHub's side: the score job counts a forecast only if the Actions API says its forecast job completed before gate closure.
- Claude spend cap: `CLAUDE_MAX_MONTHLY_USD` = 15.
