# Methodology

How the experiment works, in plain language. The full design is in [SPEC.md](SPEC.md); the hypotheses and the analysis plan are in [PREREGISTRATION.md](PREREGISTRATION.md). Where this document and the code differ, the code is what ran, and the difference is a bug to report.

## 1. What is forecast

- **Market.** The Nordic day-ahead auction. Bids for every period of tomorrow close at 12:00 Stockholm time (gate closure), and the prices are usually published around 13:00.
- **Zones.** Sweden's four bidding zones: SE1 (Luleå), SE2 (Sundsvall), SE3 (Stockholm) and SE4 (Malmö).
- **Target.** The price of every local delivery hour of tomorrow, in EUR/MWh. Since 2025-10-01 the auction sets 15-minute prices; the target is then the mean of the hour's four quarter-hour prices. Before that it is the hourly price. An hourly target is the same before and after the switch, comparable with the literature, and manageable for the language model.
- **Hours.** A delivery day has 24 local hours, or 23 and 25 on the days clocks change. Models work on 24 canonical hours. On a 23-hour day the missing 02:00 hour is dropped from the output. On a 25-hour day the forecast for 02:00 is used for both 02:00 hours. In training data, the two 02:00 hours of a 25-hour day are averaged; on a 23-hour day the missing hour is filled with the mean of 01:00 and 03:00 for building lagged inputs only, and is never scored.
- **Quantiles.** Every model gives a median forecast, P50. Models with intervals also give P10 and P90, an 80% interval: the price should fall below P10 one hour in ten and above P90 one hour in ten.
- **Unit.** EUR/MWh throughout. True prices are never clipped: they can be negative and can spike far above normal.

Notation: forecasts are issued on day D (Stockholm time) for delivery day T = D + 1.

## 2. When forecasts are made

The morning job runs three times on day D, at 06:50, 07:50 and 08:50 UTC, all before the earliest gate closure (10:00 UTC in summer). A Cloudflare cron calling GitHub's `workflow_dispatch` starts it (the pre-registration calls this the backup trigger). It started the forecasts of 18 of the first 20 delivery days.

GitHub's own schedule is the backup. It did not fire once in the repository's first day (STOP 2), and from 4 to 25 December 2026 it started every run, but 3 to 22 hours late. Its three runs a morning, at 06:42, 07:54 and 08:48 UTC, therefore came in time on one morning only: on 4 December, when a run from the day before arrived 22 hours late. Since 2026-12-25 it is set to start a run every hour, at 37 minutes past. With the delays of December, two or more of these would have started between 06:30 UTC and gate closure on every morning. That is an estimate: the delay of a run at an hour that had none is interpolated from the runs before and after it, and it is least certain for 7 to 9 December, when the delays changed most. The monthly `spf audit` counts the mornings on which a run did start in time, and opens an issue if more than one in five had none.

- **The official forecast is the first on-time forecast per model and day, whatever triggered the run** (the Cloudflare cron, GitHub's schedule or a run started by hand). Two rules protect the record. On time: issued strictly before gate closure for T, checked twice. The issue time is taken on GitHub's runner when the forecast is made, and the score job asks the GitHub Actions API when the job that wrote the forecast completed (`completed_at`, a server timestamp); the forecast counts only if that is also before gate closure. Because the job completes after its push, this check is conservative. Every forecast file links its Actions run attempt. First write wins: once a model has a forecast file for T, no later run can replace it; the job never runs that model again for T, and every push is checked to only add files under `forecasts/`. So nobody can rerun to pick a better forecast.
- **Not too early.** A live run issues nothing for T before 06:30 UTC on D, because GitHub can start a scheduled run many hours late, after midnight, before D's weather run exists (see section 11). Such a run logs "too early" and commits nothing. A run that finds a file for every model commits nothing either.
- **Weather is waited for.** Models that use weather (all but the two naive ones) run only once the 00 UTC run of D is available. If it is not, an early attempt leaves them to the next; only the last attempt may fall back to other weather (section 3).
- **Retries.** A model that fails or lacks an input on an early attempt gets no file; the run log (`logs/runs/`) records it and the next attempt retries it. Only the last attempt before gate closure (a run starting at or after 08:45 UTC) writes a file with the failure status. Retrying cannot pick a better forecast, because a model with an `ok` forecast is never rerun.
- **Every file says where it was made:** the processor and the optional CPU features numpy used (files issued from 2026-12-24; section 8 says why).
- **Every file says what started its run:** the GitHub event and actor, plus `source: cf-cron` and the scheduled slot for the Cloudflare cron, or the cron line for GitHub's own schedule.
- **On time or it does not count.** A forecast issued after gate closure is still stored, flagged `on_time: false`, and never scored.
- **Missed days stay missing.** Nothing is backfilled. A model that is still failing, lacking an input or skipped at the last attempt gets a forecast file with that status, so every gap is visible.
- **Failure isolation.** Each model runs on its own. One model or one source failing never stops the others.

## 3. Information set: only what was public at issue time

The main risk in a forecasting backtest is using information that was not yet public. Every input record therefore carries `available_at_utc`, the earliest time it could have been known. The feature builder selects only records available at the issue time, then checks every record it actually used and raises `LeakageError` if one became public later. Live forecasts and the backtest run the same code.

| Input | Counted as public from | Why |
|---|---|---|
| Day-ahead prices of delivery day X | 14:00 Stockholm on X-1 | Usually published 12:45 to 13:00; an hour later is deliberately conservative. |
| ECMWF weather run (Open-Meteo Single Runs archive) | Run start + 6 hours | A 00 UTC global run is usually accessible from 04:00 to 06:00 UTC. |
| Open-Meteo Previous Runs, `_previous_day2` | Valid time - 39 hours | A forecast made at least 48 hours ahead; the 39-hour rule follows from the run timing. Never `_previous_day1`, which for late hours of T was issued after gate closure. |
| Open-Meteo Forecast API (live fallback only) | The time it was fetched | Only used live, on the last attempt, when the archived run is not available. The forecast's issue time is then no earlier than the fetch. |
| Calendar (holidays, weekdays) | Always | Known in advance. |

The weather for T is the newest complete ECMWF run public at issue time: the 00 UTC run of D. Live, if that run is not available, the models wait for it, and only the last attempt of the morning may fall back: to the newest older run stored, then the Previous Runs values, then, as a last resort, the latest Forecast API run. With none of them, a model that uses weather is recorded as `missing_source`. Each forecast file records which source and run it used, and `weather_fallback: true` if that was not the 00 UTC run of D. (The naive models use no weather; their files of 2026-12-19 say `true` because the flag was set for the whole run until 2026-12-23.)

Tests check the rules from both sides: features built at an early issue time must leave out later prices and weather, and a record injected with a late availability time must raise `LeakageError`.

## 4. Data

Sources, licences and attribution are in [DATA_SOURCES.md](DATA_SOURCES.md).

- **Truth.** elprisetjustnu.se is the only source of actual prices and of price inputs; its raw responses are committed. The ENTSO-E Transparency Platform is a daily cross-check only: its day-ahead prices are not on ENTSO-E's list of data open for re-use, so they are fetched for the check and never stored in the repository or used as truth. A scored day is flagged if the two differ by more than 0.01 EUR/MWh (both publish two decimals). If elprisetjustnu.se has no valid prices for a day, that day is not scored. A fixed-day comparison of the two sources is in [reports/crosscheck.md](reports/crosscheck.md).
- **Validation.** Before a zone-day of prices is used, it must have the right number of periods (23, 24 or 25 hours, times four after 2025-10-01), cover the delivery day exactly, have periods of the right length with no duplicates, gaps or overlaps, and contain only finite values. Values outside -1000 to 5000 EUR/MWh count as broken data; they are reported, never clipped. The range is wider than the auction's own limits, -600 and 4000 in December 2026, which move in steps of 100 and 500. Until 2026-12-23 the lower limit was -500, above the auction's; no price had fallen below it. A zone-day that fails is not used.
- **Weather.** Temperature, wind speed at 100 m and 10 m, solar radiation, cloud cover and precipitation for 17 locations from the ECMWF IFS model via Open-Meteo. Each zone's temperature is a population-weighted mean of its main cities (Statistics Sweden, municipal population at the end of 2024). Its wind index is the mean 100 m wind speed at its wind sites, with a cube clipped at 25 m/s as a rough power curve. Solar radiation is used for SE3 and SE4, and wind at Hamburg and Esbjerg for neighbouring markets.
- **Storage.** Raw API responses are stored compressed and append-only in `data/raw/`. Processed tables are rebuilt from them.

## 5. The competitors

Each model has a model card in `models/<id>/README.md`, and its recipe (code path, configuration, features, prompt) is frozen and pinned by SHA-256 in [models/registry.yaml](models/registry.yaml).

- **`naive_d7`**: the same hour one week earlier. It is the denominator of rMAE.
- **`naive_sd`**: the similar-day rule of Lago et al. (2021): yesterday's price for Tuesday to Friday, the price one week earlier for Saturday to Monday.
- **`lear_v1`**: the lasso-estimated autoregressive model (LEAR), the strong statistical benchmark of Lago et al. (2021), adapted. Per zone, one linear model per canonical hour on 107 inputs: the zone's prices for all 24 hours of T-1, T-2, T-3 and T-7, the zone's temperature and wind index for the target hour and their daily means for T, and weekday dummies. Prices are normalised with the calibration window's median and MAD and passed through `asinh`; inputs are standardised. The penalty is chosen by AIC (`LassoLarsIC`), with the noise variance set to the variance of the transformed target, and the lasso is refit with it. Four calibration windows (56, 84, 364 and 728 days) are each used if they start on 2024-03-15 or later and at least 90% of their days have complete inputs; the forecast is the mean over the windows used. Refit for every forecast.
- **`gbm_v1`**: LightGBM quantile regression, one model per zone and quantile (P10, P50, P90), all hours in one model with the hour as a feature. 32 point-in-time features: calendar, the zone's recent prices and their daily statistics, the daily mean price of all four zones yesterday, and the weather for the target hour and day. Trained on all days since 2024-03-15 (the first day with archived point-in-time weather) and refit for every forecast; at least 28 training days are required. Quantiles are sorted so that P10 <= P50 <= P90. Hyperparameters were chosen once, on data up to 2025-06-30 only, by a rule fixed in advance: one setting for all zones and quantiles, the simplest within 1% of the best mean pinball loss, in two rounds and no more. Both tuning tables are in the model card. The final setting is 300 trees, learning rate 0.02, 15 leaves and at least 60 rows per leaf. Conformal calibration of the interval is part of the recipe (section 9).
- **`gbm_adaptive_v1`**: identical to `gbm_v1` in every respect except that each training day is weighted by `0.5 ** (age_days / 60)`, a half-life of 60 days. It is the pre-registered "adjusts itself every day" model.
- **`ensemble_v1`**: the hour-by-hour mean of the `lear_v1` and `gbm_v1` medians. If either member is missing, the ensemble is missing too, rather than silently becoming a single model.
- **`claude_v1`**: Claude Sonnet 5.5 (`claude-sonnet-5-5`) with a frozen prompt, [prompts/claude_v1.md](prompts/claude_v1.md), that contains only data: the last 14 days of hourly prices in all four zones, the weather forecast for T and calendar facts. It never sees another model's forecast and has no tools or web access. The answer is constrained by a JSON schema and then checked in code: the right hours in the right order, finite numbers, P10 <= P50 <= P90, values within -500 to 5000 EUR/MWh (part of the frozen recipe), and a rationale of at most 80 words. One retry is made with the validation error; after that, or after a refusal, the forecast is recorded as failed. A retry is a new draw: the second answer can have other numbers, also where the first had no error. Two of the first 20 forecasts came from a retry (2026-12-16 and 2026-12-21, both because SE1's hours were labelled `00` instead of `00:00`). The API's fallback to another model is switched off, because a silent model swap would change the recipe. The model does not accept sampling settings, so its answers are not deterministic. It is never backtested: its training data may contain historical prices. A monthly cost cap applies; a skipped day is recorded as `skipped_budget`.
- **`external_unagi`**: an unofficial public forecast. It is built but disabled, and not part of the hypotheses (see its model card).

## 6. Scoring

Every afternoon the truth for each forecast day is fetched, validated and compared with every forecast file. A forecast is scored officially only if it was issued on time, its forecast job completed before gate closure by GitHub's record (section 2), it has status `ok`, and its model was effective for that day (a new version counts from its `effective_from` date). If GitHub cannot be asked, the day waits for the next score run. The dashboard shows direction as n/a for the two naive models: they copy earlier prices, so the sign of their predicted change follows from the rule.

Per model, zone and delivery day, over the day's local hours:

| Metric | Definition |
|---|---|
| MAE | Mean absolute error of P50 |
| RMSE | Root mean squared error of P50 |
| Daily-average error | Absolute difference between the forecast and the actual daily mean |
| Pinball loss | For quantile q and error e = actual - forecast, max(q·e, (q-1)·e), averaged over hours and over P10, P50 and P90 |
| 80% coverage and width | Share of hours with the actual price inside [P10, P90] (ideal 80%), and the mean width |
| Cheapest-3h regret and hit | The model picks the 3 consecutive hours with the lowest forecast mean; regret is the actual mean there minus the actual mean of the truly cheapest 3 hours. Hit: whether it picked the right block. Of two equal blocks the earliest counts. |
| Direction | Whether the forecast got the sign of (mean of T minus actual mean of D) right |

One stored score breaks the tie rule. For `claude_v1`, SE1, 2026-12-11, two blocks had the same forecast mean and a rounding error in the 16th digit picked the later one: regret 0.00 and a hit are stored, the rule gives 1.93 and a miss. Stored scores are never changed, so it stays; blocks are compared after rounding since 2026-12-23.

Daily values are averaged, so every scored day counts equally, and every number is reported with **n**, the number of scored days. Aggregates are kept since launch, for the last 30 days and per calendar month, per zone and for all four zones (days on which all four were scored, zones averaged first).

- **rMAE** is a model's MAE divided by `naive_d7`'s MAE on the same days (Lago et al. 2021). Below 1 beats the benchmark.
- **Common days.** Any comparison between two models uses only days on which both were scored.

## 7. Statistical comparisons

Models are compared with the multivariate L1 Diebold-Mariano test of Lago et al. (2021). For models A and B, the daily loss differential is `d_t = mean_h |e_A,t,h| - mean_h |e_B,t,h|`, a mean over the day's hours so that 23- and 25-hour days are comparable. The test is one-sided: the alternative is that A is more accurate than B. The standard statistic uses the sample variance of `d_t`; a robust version uses a Newey-West (HAC) long-run variance with lag `floor(4 (n/100)^(2/9))`. Conclusions use the standard statistic, and the robust one is always shown next to it: if only one of them is below 0.05 after the Holm correction, the result is called not robust.

What is shown follows the delivery day, counted from the first official one (`spf.eval.phase`):

| Phase | From | What is shown |
|---|---|---|
| Start | day 1 | Descriptive numbers, "too early to compare" |
| Descriptive | day 30 | First descriptive look, no tests |
| Interim | day 90 | H1 to H7 and descriptive tests on days 1 to 90, labelled interim |
| Primary | the 180th day on which both `gbm_v1` and `naive_sd` are scored in SE3 | Primary analysis on the days up to then; the only one that draws conclusions |
| Final | day 365 | The tests once more on days 1 to 365, next to the primary conclusions, which they do not replace |

- **No test is computed before day 90**, not even in a log. The code refuses (`spf.eval.hypotheses`).
- **Tests are computed at three checkpoints only:** day 90, the primary analysis and day 365. Each has a fixed range of days, for H1 to H7 and for the descriptive tests alike, so its results do not change when later days are scored. A checkpoint waits while a day in its range may still be scored late (up to a week).
- **Conclusions are drawn once,** in the primary analysis. If days are missing it comes later; it never uses fewer than 180 days. H2 to H5 use every day up to its last day on which both their models are scored.
- **Only H1 to H5 are inferential.** Each is tested in the zone and direction registered (H4 two-sided), with a Holm correction over the five. H6 is the interval's coverage and H7, in SE3, is exploratory.
- **All other comparisons are descriptive:** every model against `naive_sd` and `gbm_v1`, per zone and in total, without correction. They support no conclusion.
- **Clarified after launch.** Nine amendments of 2026-12-23 in [PREREGISTRATION.md](PREREGISTRATION.md) settle these points. They were written after 20 live days had been seen, and each one says what was known.
- **Without the two degraded days (amendment 4).** The report repeats the comparisons of H1 to H5 without 11 and 12 December 2026. Before day 90 it shows errors only. It is descriptive and cannot replace the main analysis.
- **Bootstrap interval for H6 (amendment 8).** Whole days are drawn with replacement 10,000 times with a fixed seed, and the 2.5% and 97.5% quantiles of the coverage are shown from day 90. The interval ignores dependence between days and decides nothing.
- **Deviation from SPEC.md.** SPEC.md and earlier versions of this document allowed tests from 30 common days. The pre-registration is stricter and wins; no test had been computed on live data when this was corrected on 2026-12-23.

## 8. Integrity of the record

- **Immutable forecasts.** Files under `forecasts/` are only ever added. Each is chained into a SHA-256 hash ledger, `ledger/forecasts.csv`, and records the hash of its input snapshot, the code commit and the GitHub Actions run that made it.
- **Checked before every push.** `spf verify` re-checks the hash chain, every file and snapshot hash, the JSON schemas and the registry, and fails if any forecast file was modified or deleted. The pipeline runs it before every push; CI runs it on every push and pull request.
- **History cannot be rewritten quietly.** A repository ruleset on `main` blocks force pushes and branch deletion for everyone, the owner included.
- **Frozen versions and a change budget.** A recipe never changes after its `effective_from` date. A change is a new version (for example `gbm_v2`) that runs next to the old one, at most one per model family every 28 days, announced in [CHANGELOG.md](CHANGELOG.md) at least a day ahead. New versions never replace v1 in the pre-registered hypotheses.
- **Exact replay, with one condition.** Every deterministic forecast can be reproduced exactly from the repository on an x86 machine with the same processor setting. On other processors, single hours of the tree models can differ by several EUR/MWh. The reason is one feature, the cubed wind index: numpy rounds `x ** 3` differently in the last binary digit with and without AVX-512, and that digit can flip a split in a tree. GitHub's runners have both kinds of processor. The committed input snapshot shows which one a live run had, and `spf audit --replay` repeats the day with the same setting. The feature stays as it is, because changing it would change the recipe.
- **Everything is shown.** Every model, every failure and every missed day appears on the dashboard and in the score files.

## 9. The backtest: a sanity check, not a result

Before launch, the pipeline is replayed on history to find bugs, not to claim performance. Its output lives only in `backtest/` and is never shown as a live result. `claude_v1` is never backtested.

- **Method.** Walk-forward from 2025-07-01 to the day before launch. For each target day, features are built at a simulated issue time of 08:00 UTC on the day before, with the point-in-time assertions on, and every model is rebuilt from its registry entry and refit through the same function the live job uses. Refit is daily, as live; days are spread over worker processes, which gives identical results.
- **Shift test.** The last 13 weeks are run again with every weather input, training rows included, taken from the forecast that was public one day earlier. Accuracy should drop a little. A large drop would mean the backtest depends on weather timing that live runs might not get.
- **Alarm.** If the backtest looks better than the Nord Pool results in Lago et al. (2021), that is treated as a possible leak to investigate before launch.
- **Diagnostics before the recipes freeze.** Each LEAR calibration window on its own (inputs kept by the lasso, and its MAE next to the combined forecast); GBM interval coverage and width per zone and month; and conformalized quantile regression (Romano et al. 2019) for the GBM intervals, with two ways to start it at launch. The results are in [backtest/report.md](backtest/report.md); the decisions taken at STOP 3 (2026-12-03) are below.
- **Conformal intervals (option A).** Both GBMs calibrate their P10-P90 interval with CQR from launch, using only their own on-time live forecasts over the trailing 56 days; P50 is unchanged. Nothing is adjusted until 28 such days exist, so roughly the first 28 delivery days are a warm-up with the models' own intervals, marked on the dashboard and reported separately. Option B, seeding the window with 56 regenerated pre-launch days, was not adopted because it would feed backtest output into live forecasts. Each calibrated file keeps the raw interval and records the days used and the adjustment, so every interval can be recomputed. `claude_v1`'s intervals are its own output and are never calibrated. LEAR is unchanged: its 56- and 84-day windows keep very few inputs (as in the reference implementation), but the combination still beats them.
- **Deviation: daily refit.** SPEC.md asks for a weekly refit if the backtest takes longer than about 60 minutes. It took 112 minutes (94 for the main run, 18 for the shift test); the daily refit was kept because it is exactly the live code path. The main run started at commit `4805a18` and its output was written at `7d6be4a`; between the two only the live retry and trigger logic changed (`git diff 4805a18 7d6be4a -- src/spf/models src/spf/data src/spf/pipeline/backtest.py` is empty).

## 10. Known limitations

- One market, one year at minimum: results may not carry over to other markets or periods.
- The inputs are prices, weather and the calendar. Hydro reservoir levels, nuclear outages, load and wind forecasts from the system operators, fuel and carbon prices, and neighbouring zones' prices for the same day are not used (backlog items for later versions).
- The availability rules are deliberately conservative, so the models see slightly older information than they could.
- Hourly forecasts only: quarter-hour forecasts are a backlog item.
- The tree models tend to forecast too low when prices rise, and an interval that is calibrated by moving both ends equally cannot fix misses on one side only. Evidence and possible successors are in [docs/audit/2026-12.md](docs/audit/2026-12.md) and [docs/backlog.md](docs/backlog.md).
- **`claude_v1` may end before day 365.** Anthropic lists `claude-sonnet-5-5` with retirement "not sooner than September 28, 2027" (checked 2026-12-23); day 180 is 2027-06-02 and day 365 is 2027-12-04. If the model is retired, `claude_v1` ends on its last working day and keeps its record, later days are missing and never filled in, and any successor is a new version (`claude_v2`) analysed separately. The day-180 analysis of H5 is not affected. Its last delivery day is then set in `models/registry.yaml` (`last_delivery_day`): no forecast is made or expected after it, and every forecast already made is still scored. The steps are in [docs/when-a-model-ends.md](docs/when-a-model-ends.md).
- `claude_v1` is not deterministic and cannot be backtested, so its live record is the only evidence about it.

## 11. Incidents

**Forecasts issued too early: delivery days 2026-12-11 and 2026-12-12.** GitHub started scheduled forecast runs 15 to 17 hours late, after midnight in Stockholm, so they forecast the next delivery day before its 00 UTC weather run existed.

- **2026-12-11:** all seven forecasts were issued at 2026-12-09 23:43 UTC with the 00 UTC weather run of 2026-12-09, a day older than planned.
- **2026-12-12:** `naive_d7`, `naive_sd`, `gbm_v1`, `gbm_adaptive_v1` and `claude_v1` were issued at 2026-12-10 23:33 UTC with no weather at all (`weather_source: missing`; the naive models use none). `lear_v1` and `ensemble_v1` followed at 2026-12-11 00:46 UTC with weather from the Forecast API; the ensemble includes the weather-less `gbm_v1`.

The prices they used were complete. All of them were on time, so under first write wins they stay in the official record and are scored like any other day: nothing was rerun, replaced or excluded. Since 2026-12-11 a run before 06:30 UTC on D issues nothing, and models that use weather wait for it (section 2). Details are in [CHANGELOG.md](CHANGELOG.md).

The 00 UTC weather runs of 2026-12-10 and 2026-12-11 were never stored and must not be fetched afterwards: they would replace the substitute weather in later training data, and the forecasts made since could no longer be reproduced. `spf backfill` and the forecast job skip them, and `spf verify` fails if one appears.

## 12. The report

The [PDF report](https://emildavidzzon.github.io/sweden-power-forecast/report.pdf) derives the methods and shows the results. Every number in it that can change is read from the committed files when the PDF is built (`src/spf/report/`), and a linter stops typed numbers, comparisons of models and p-values where the phase does not allow them. Interpretations are dated notes in `report/notes/`, each with the numbers it was written with. [`report/citation_audit.md`](report/citation_audit.md) says what was read of every source.

## Reference

Lago, J., Marcjasz, G., De Schutter, B., and Weron, R. (2021). Forecasting day-ahead electricity prices: A review of state-of-the-art algorithms, best practices and an open-access benchmark. *Applied Energy*, 293, 116983. [doi:10.1016/j.apenergy.2021.116983](https://doi.org/10.1016/j.apenergy.2021.116983)

Romano, Y., Patterson, E., and Candès, E. (2019). Conformalized quantile regression. *Advances in Neural Information Processing Systems*, 32.
