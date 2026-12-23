# Audit 2026-12-23

**Every integrity check passed.** Made by `spf audit`; see [METHODOLOGY.md](../../METHODOLOGY.md) for the rules. A note is something to know about, not an error in the record.

| Area | Check | Result | Detail |
|---|---|---|---|
| data | Raw price files | ok | 4356 zone-days complete and in order |
| data | ENTSO-E cross-check | ok | 80 scored zone-days agree |
| data | Weather runs | ok | 1013 runs with 17 locations, same variables and units; incomplete before launch: 2026-06-23 |
| data | Planned weather run used | note | 2026-12-11: claude_v1, ensemble_v1, gbm_adaptive_v1, gbm_v1, lear_v1; 2026-12-12: claude_v1, ensemble_v1, gbm_adaptive_v1, gbm_v1, lear_v1 |
| data | Same information at 06:50 and 08:00 UTC | ok | identical features on 400 days |
| forecasts | Ledger, hashes, schemas | ok | 140 files |
| forecasts | Completeness | ok | 20 delivery days, 7 models each |
| forecasts | Frozen recipes | ok | one recipe hash per model |
| forecasts | P10 <= P50 <= P90 | ok | in every hour |
| forecasts | Naive and ensemble arithmetic | ok | 5760 hours recomputed |
| forecasts | Claude: answers, prompts, spending | ok | 20 days agree |
| forecasts | Claude: retries | ok | 2 of 20 forecasts needed a second answer: 2026-12-16 (SE1), 2026-12-21 (SE1) |
| scores | Daily metrics | ok | 5040 values recomputed, largest difference 3e-14, 2 known exceptions left as stored |
| scores | Averages since launch | ok | 164 averages recomputed |
| scores | On time by GitHub's clock | ok | smallest margin 3.1 hours |
| statistics | Test code against statsmodels (made-up data) | ok | 3 series agree |
| statistics | No tests before day 90 | ok | none published |
| operations | No keys in tracked files | ok | 6137 files |
| operations | What started the forecast runs | ok | cf-cron: 18 days, schedule: 2 days |
| forecasts | Replay of 20 delivery days | ok | 120 exact, 0 not testable on this processor, 0 mismatch |

Errors below are forecast minus actual in EUR/MWh, so a negative mean error is a forecast that is too low. A calibrated model has 50% of prices above P50 and 10% beyond each end of its interval. Descriptive only.

## Live: bias and quantile calibration

| model_id | zone | days | mean_error | mae | above_p50 | below_p10 | above_p90 |
|---|---|---|---|---|---|---|---|
| claude_v1 | SE1 | 20 | -13.9 | 32.7 | 57% | 9% | 26% |
| claude_v1 | SE2 | 20 | -16.0 | 35.7 | 60% | 8% | 28% |
| claude_v1 | SE3 | 20 | -7.7 | 27.4 | 56% | 2% | 11% |
| claude_v1 | SE4 | 20 | -11.7 | 31.0 | 63% | 4% | 6% |
| ensemble_v1 | SE1 | 20 | -16.1 | 27.7 | 56% | - | - |
| ensemble_v1 | SE2 | 20 | -19.2 | 28.1 | 59% | - | - |
| ensemble_v1 | SE3 | 20 | 2.9 | 24.0 | 41% | - | - |
| ensemble_v1 | SE4 | 20 | 7.8 | 24.2 | 35% | - | - |
| gbm_adaptive_v1 | SE1 | 20 | -8.7 | 27.9 | 45% | 15% | 26% |
| gbm_adaptive_v1 | SE2 | 20 | -6.7 | 32.1 | 46% | 4% | 32% |
| gbm_adaptive_v1 | SE3 | 20 | 7.6 | 33.3 | 41% | 19% | 16% |
| gbm_adaptive_v1 | SE4 | 20 | 12.7 | 30.0 | 38% | 23% | 9% |
| gbm_v1 | SE1 | 20 | -18.1 | 30.8 | 60% | 4% | 22% |
| gbm_v1 | SE2 | 20 | -22.4 | 30.9 | 69% | 3% | 26% |
| gbm_v1 | SE3 | 20 | -0.0 | 27.7 | 41% | 6% | 18% |
| gbm_v1 | SE4 | 20 | 4.6 | 27.8 | 42% | 6% | 7% |
| lear_v1 | SE1 | 20 | -14.1 | 25.4 | 54% | - | - |
| lear_v1 | SE2 | 20 | -15.9 | 26.9 | 57% | - | - |
| lear_v1 | SE3 | 20 | 5.8 | 23.8 | 43% | - | - |
| lear_v1 | SE4 | 20 | 11.1 | 28.9 | 33% | - | - |
| naive_d7 | SE1 | 20 | -8.4 | 62.3 | 50% | - | - |
| naive_d7 | SE2 | 20 | -11.9 | 68.2 | 51% | - | - |
| naive_d7 | SE3 | 20 | 16.8 | 47.5 | 37% | - | - |
| naive_d7 | SE4 | 20 | 28.6 | 70.3 | 37% | - | - |
| naive_sd | SE1 | 20 | 1.9 | 59.9 | 53% | - | - |
| naive_sd | SE2 | 20 | 0.6 | 63.7 | 53% | - | - |
| naive_sd | SE3 | 20 | 11.5 | 42.3 | 39% | - | - |
| naive_sd | SE4 | 20 | 15.3 | 51.8 | 35% | - | - |

## Live: gbm_v1's ten worst zone-days

| zone | target_day | mae | mean_error | actual | day_before |
|---|---|---|---|---|---|
| SE2 | 2026-12-14 | 129.7 | -129.7 | 209.9 | 108.2 |
| SE1 | 2026-12-14 | 126.9 | -126.9 | 199.4 | 95.9 |
| SE3 | 2026-12-14 | 75.7 | -75.7 | 230.7 | 145.1 |
| SE3 | 2026-12-09 | 72.5 | -70.8 | 188.3 | 132.1 |
| SE2 | 2026-12-20 | 68.2 | -68.2 | 102.0 | 39.5 |
| SE1 | 2026-12-17 | 64.8 | -64.8 | 142.2 | 69.9 |
| SE2 | 2026-12-11 | 64.5 | -64.5 | 113.0 | 52.0 |
| SE4 | 2026-12-08 | 63.8 | -18.9 | 226.5 | 262.8 |
| SE1 | 2026-12-11 | 61.9 | -61.9 | 110.6 | 45.7 |
| SE2 | 2026-12-17 | 59.5 | -59.5 | 153.3 | 78.8 |

## Backtest: bias and quantile calibration (raw intervals)

| model_id | zone | days | mean_error | mae | above_p50 | below_p10 | above_p90 |
|---|---|---|---|---|---|---|---|
| ensemble_v1 | SE1 | 521 | -7.5 | 15.3 | 52% | - | - |
| ensemble_v1 | SE2 | 521 | -8.6 | 15.4 | 54% | - | - |
| ensemble_v1 | SE3 | 521 | -9.0 | 20.7 | 60% | - | - |
| ensemble_v1 | SE4 | 521 | -9.8 | 25.4 | 60% | - | - |
| gbm_adaptive_v1 | SE1 | 521 | -3.3 | 16.5 | 49% | 17% | 21% |
| gbm_adaptive_v1 | SE2 | 521 | -5.1 | 15.6 | 51% | 16% | 22% |
| gbm_adaptive_v1 | SE3 | 521 | -4.5 | 21.0 | 53% | 16% | 20% |
| gbm_adaptive_v1 | SE4 | 521 | -5.8 | 25.4 | 54% | 15% | 22% |
| gbm_v1 | SE1 | 521 | -8.5 | 16.6 | 56% | 10% | 21% |
| gbm_v1 | SE2 | 521 | -9.5 | 16.5 | 60% | 8% | 22% |
| gbm_v1 | SE3 | 521 | -11.3 | 22.6 | 62% | 10% | 23% |
| gbm_v1 | SE4 | 521 | -11.9 | 27.3 | 61% | 9% | 22% |
| lear_v1 | SE1 | 521 | -6.5 | 15.3 | 49% | - | - |
| lear_v1 | SE2 | 521 | -7.8 | 15.7 | 50% | - | - |
| lear_v1 | SE3 | 521 | -6.8 | 20.6 | 56% | - | - |
| lear_v1 | SE4 | 521 | -7.7 | 26.0 | 58% | - | - |
| naive_d7 | SE1 | 521 | -0.7 | 29.8 | 51% | - | - |
| naive_d7 | SE2 | 521 | -0.7 | 31.1 | 50% | - | - |
| naive_d7 | SE3 | 521 | -2.0 | 38.2 | 52% | - | - |
| naive_d7 | SE4 | 521 | -2.5 | 46.5 | 53% | - | - |
| naive_sd | SE1 | 521 | -0.1 | 22.9 | 51% | - | - |
| naive_sd | SE2 | 521 | 0.1 | 24.3 | 50% | - | - |
| naive_sd | SE3 | 521 | -0.2 | 30.7 | 52% | - | - |
| naive_sd | SE4 | 521 | 0.3 | 38.3 | 51% | - | - |

## Backtest: months with a negative mean error

| model_id | zone | negative | months | worst |
|---|---|---|---|---|
| ensemble_v1 | SE1 | 15 | 18 | -22.2 |
| ensemble_v1 | SE2 | 16 | 18 | -25.1 |
| ensemble_v1 | SE3 | 17 | 18 | -36.4 |
| ensemble_v1 | SE4 | 15 | 18 | -33.7 |
| gbm_adaptive_v1 | SE1 | 16 | 18 | -11.2 |
| gbm_adaptive_v1 | SE2 | 15 | 18 | -19.0 |
| gbm_adaptive_v1 | SE3 | 16 | 18 | -18.1 |
| gbm_adaptive_v1 | SE4 | 15 | 18 | -26.0 |
| gbm_v1 | SE1 | 15 | 18 | -23.2 |
| gbm_v1 | SE2 | 17 | 18 | -23.5 |
| gbm_v1 | SE3 | 18 | 18 | -39.9 |
| gbm_v1 | SE4 | 18 | 18 | -34.8 |
| lear_v1 | SE1 | 14 | 18 | -21.2 |
| lear_v1 | SE2 | 16 | 18 | -26.7 |
| lear_v1 | SE3 | 14 | 18 | -32.9 |
| lear_v1 | SE4 | 13 | 18 | -36.8 |
| naive_d7 | SE1 | 9 | 18 | -23.7 |
| naive_d7 | SE2 | 8 | 18 | -22.7 |
| naive_d7 | SE3 | 10 | 18 | -28.7 |
| naive_d7 | SE4 | 10 | 18 | -19.3 |
| naive_sd | SE1 | 8 | 18 | -8.5 |
| naive_sd | SE2 | 8 | 18 | -8.4 |
| naive_sd | SE3 | 11 | 18 | -9.2 |
| naive_sd | SE4 | 11 | 18 | -19.6 |
