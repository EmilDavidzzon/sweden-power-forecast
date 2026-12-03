# Pre-registration: Sweden Power Forecast

Registered: 2026-12-03, in the commit that adds this line (see `git log -- PREREGISTRATION.md`)
First official delivery day (launch): <!-- TODO launch (build step 14): the first T with official forecasts (see Official forecasts) -->
Predictions written: after seeing the [backtest report](backtest/report.md)

## Primary endpoint

SE3 hourly MAE of `gbm_v1` compared with `naive_sd` over the first 180 delivery days on which both have on-time forecasts.

## Official forecasts

An official forecast is the first on-time forecast per model and delivery day T, whatever triggered the run: GitHub's schedule, the backup trigger (a Cloudflare cron calling GitHub's `workflow_dispatch`) or a person.

- **On time:** issued strictly before gate closure for T (12:00 Europe/Stockholm on T - 1), checked twice: the issue time taken on GitHub's runner when the forecast is made, and GitHub's own record. The score job reads from the GitHub Actions API when the job that wrote the forecast completed (`completed_at`, a server timestamp) and counts the forecast only if that is before gate closure too. The job completes after its push, so this is conservative. Every forecast file links its Actions run attempt.
- **First write wins:** once a model has a forecast file for T, no later run can replace it. The pipeline never runs that model again for T, and every push is checked to only add files under `forecasts/`. Nobody can rerun to pick a better forecast.
- **Retries:** a model that fails or lacks an input on an early attempt is retried by the next attempt that morning. Its failure is recorded only if the last attempt before gate closure also fails. A model with an `ok` forecast is never rerun, so retrying cannot pick a better forecast.
- **Trigger recorded, never decisive:** each forecast file records what started its run (GitHub event and actor; `source: cf-cron` and the scheduled slot for the backup trigger).

## Hypotheses

H1. `gbm_v1` has a lower MAE than `naive_sd` in SE3 (directional, one-sided).

H2. `gbm_v1` has a lower MAE than `naive_sd` in SE4 (directional, one-sided).

H3. `lear_v1` has a lower MAE than `naive_sd` in SE3 (directional, one-sided).

H4. `gbm_v1` vs `lear_v1`, MAE in SE3: no directional prediction (two-sided).

H5. `claude_v1` has a higher MAE than `gbm_v1` in SE3 (directional, one-sided).

H6. `gbm_v1` 80% interval coverage in SE3 is between 75% and 85%.

H6 is evaluated from the first calibrated delivery day (normally day 29) through day 180. `gbm_v1`'s interval is conformally calibrated (CQR, decided at STOP 3) from its own live forecasts, with no adjustment until 28 live days exist, so days 1 to 28 are reported separately as "warm-up, uncalibrated" and never blended into the H6 number.

H7. `gbm_adaptive_v1` vs `gbm_v1`: exploratory, two-sided.

## Tests

Multivariate L1 Diebold-Mariano test (Lago et al. 2021), alpha = 0.05, Holm correction across H1 to H5. H6 and H7 are exploratory. Directional hypotheses use the one-sided test in their stated direction; H4 uses the two-sided test.

## Checkpoints

- Day 30: first descriptive look, no tests.
- Day 90: interim, descriptive plus tests labelled interim.
- Day 180: primary analysis.
- Day 365: final analysis. The experiment runs at least 365 days.

"Day N" counts delivery days from the first official delivery day.

## Exclusions

Late forecasts; days without confirmed auction results; documented source outages. All exclusions are listed in the monthly reports.

## Change rules

New model versions follow the change budget in SPEC.md Section 2. They are analysed separately from their effective date and never replace v1 in H1 to H7.

## What would count as a negative result

If H1 fails at day 180, the conclusion is that this ML setup does not beat a naive benchmark on live Swedish prices, and that will be reported as the headline.

## Amendments

(none)
