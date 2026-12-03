# Changelog

Every model version, data change and rule change of the live experiment, newest first.

**Rules for model versions** (SPEC.md Section 2). A version's recipe never changes after its `effective_from` day. A change is a new version id (for example `gbm_v2`) that runs next to the old one. At most one new version per model family every 28 days. Each new version is added to `models/registry.yaml` and to this file with an `effective_from` at least one day after the commit, and is analysed separately from that day; it never replaces v1 in the pre-registered hypotheses. Retired versions keep their history.

<!-- DRAFT (build step 13). TODO at launch (step 14): set the date, the first official delivery day, the tag and the code commit. -->

## v1.0.0: launch (unreleased)

- **Date:** <!-- TODO launch: YYYY-MM-DD -->
- **First official delivery day:** <!-- TODO launch: the first T whose forecast the scheduled run produced on time. Recorded here and in PREREGISTRATION.md; this one fill-in is allowed before the first scored day. -->
- **Tag and commit:** `v1.0.0`, <!-- TODO launch: commit SHA -->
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
