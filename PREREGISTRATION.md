# Pre-registration: Sweden Power Forecast

Registered: 2026-12-03, commit `cc55e8d`
First official delivery day (launch): 2026-12-05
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

### Amendments of 2026-12-23

Approved by Emil on 2026-12-23, in the commit that adds them.

Written after the first 20 delivery days (5 to 24 December 2026) had been scored and every model's errors on them had been seen. No test statistic or p-value had been computed on live data.

The quoted text is the amendment. Below it are the reason, what was already known when it was written, and its type:

- *Clarifies:* the registration already says it, or it follows directly.
- *Fills a gap:* the registration left a choice open, and the choice was made now, after live results had been seen.
- *Adds:* a supplementary analysis that decides nothing.

None of them replaces a registered rule with another one. Numbers 5 and 6 come closest.

**Known for all nine.** Live MAE in EUR/MWh after 20 days, over the hours of each day and then over days:

| | `gbm_v1` | `gbm_adaptive_v1` | `lear_v1` | `claude_v1` | `naive_sd` |
|---|---|---|---|---|---|
| SE3 | 27.7 | 33.3 | 23.8 | 27.4 | 42.3 |
| SE4 | 27.8 | 30.0 | 28.9 | 31.0 | 51.8 |

So far H1, H2 and H3 point in the registered direction. H5 does not: `claude_v1` is slightly better than `gbm_v1` in SE3. The backtest, with its tests, was known before the registration.

#### 1. No tests before day 90

> **1. No tests before day 90.** No significance test is computed, shown or logged on live data before delivery day 90 (2027-03-04) has been scored. Day 30 is descriptive only.

- **Reason:** SPEC.md, README and METHODOLOGY said tests are shown from 30 common days, and the code followed them. The registration says "Day 30: first descriptive look, no tests". The code and documents were corrected on 2026-12-23.
- **Already known:** the live MAE above. No test had been computed, because fewer than 30 days existed.
- **Type: clarifies.**

#### 2. How the tests are computed

> **2. How H1 to H5 are computed.** For models A and B, d_t is A's mean absolute error over the hours of day t minus B's. With n common days, mean d̄ and γ₀ = (1/n) Σ (d_t − d̄)², the statistic is DM = d̄ / √(γ₀ / n). Φ is the standard normal distribution function.
>
> - H1, H2, H3: A is the first model named, B is `naive_sd`. One-sided, p = Φ(DM).
> - H4: A is `gbm_v1`, B is `lear_v1`. Two-sided, p = 2 (1 − Φ(|DM|)).
> - H5: A is `gbm_v1`, B is `claude_v1`. One-sided with the alternative that `gbm_v1` is more accurate, p = Φ(DM). This is the registered statement that `claude_v1` has the higher MAE.
>
> The Holm correction always covers five p-values. A hypothesis that cannot be tested counts as p = 1.

- **Reason:** until 2026-12-23 the code had only one-sided tests of each model against `naive_sd` and `gbm_v1`. H4 had no two-sided test, and H5 would have been tested in the opposite direction.
- **Already known:** the live MAE above. In H4's pair `lear_v1` is ahead, and H5 currently points the wrong way. The directions are those registered on 2026-12-03.
- **Type: clarifies.** The last sentence **fills a gap**: it is the strict choice, since a missing model cannot make the correction milder.

#### 3. Main statistic

> **3. Main statistic.** Conclusions on H1 to H5 use the standard statistic in amendment 2. The version with a Newey-West (HAC) variance, lag ⌊4 (n/100)^(2/9)⌋, is always shown next to it. If only one of the two is below 0.05 after the Holm correction, the report says that the result is not robust. The conclusion still follows the standard statistic.

- **Reason:** the registration names the test but not which variance decides. SPEC.md section 8, committed on 2026-12-02 before launch, says "Report the standard DM statistic and, as robustness, a Newey-West (HAC) version". The standard version can be too certain if good and bad days come in runs, so the disagreement must be visible.
- **Already known:** the live MAE above, but not which statistic would favour which model. In the backtest both versions gave p < 0.0001 for the pairs in H1 to H4. H5 has never been backtested.
- **Type: fills a gap**, in the way SPEC.md said before launch. The "not robust" label is new and decides nothing.

#### 4. Sensitivity analysis without 11 and 12 December

> **4. Sensitivity analysis.** The main analysis keeps every official day. A secondary analysis repeats the MAE comparisons of H1 to H5 without 2026-12-11 and 2026-12-12, when forecasts were issued too early with older, substitute or no weather. The two days are not replaced, and no forecast or interval is recomputed. The secondary analysis is descriptive, has no p-values and cannot replace the main one.

- **Reason:** the two days are official under first write wins, but they do not show the models as designed. A reader should see how much they matter.
- **Already known:** their effect so far. In SE3, leaving them out changes the MAE of `gbm_v1` from 27.7 to 28.5, `lear_v1` from 23.8 to 24.6, `claude_v1` from 27.4 to 28.2 and `naive_sd` from 42.3 to 43.9. No pair in H1 to H5 changes order.
- **Type: adds.**

#### 5. Which days are used

> **5. Sample.** The primary analysis uses the first 180 delivery days that are scored for both `gbm_v1` and `naive_sd` in SE3, that is, days with both forecasts on time and a confirmed auction result. If days are missing, the analysis moves later. It never uses fewer days.
>
> H2 to H5 are analysed at the same time. Each uses every day up to that last day on which both its models are scored, and its number of days is reported.
>
> "Day N" for the other checkpoints, and day 180 as the last day of H6, counts calendar delivery days from 2026-12-05.

- **Reason:** two registered sentences differ as soon as a day is missing. The primary endpoint uses "the first 180 delivery days on which both have on-time forecasts", while "Day 180: primary analysis" counts calendar days. The endpoint's definition should win. The registration gives no sample for H2 to H5.
- **Already known:** no day is missing so far, so both readings give 2027-06-02 today. The live MAE above.
- **Type: clarifies** the primary endpoint, but close to a change, because the primary analysis may come after calendar day 180. **Fills a gap** for H2 to H5.

#### 6. Interim look and final analysis

> **6. Interim look and final analysis.** Significance tests on live data are computed three times: once at day 90 (interim), once in the primary analysis, and once at day 365 (final). The interim tests use delivery days 1 to 90 and are not updated before the primary analysis. No conclusion is drawn from them. The experiment does not stop early, and no hypothesis or analysis rule changes because of them, so no alpha is spent on them.
>
> Conclusions on H1 to H5 are drawn once, in the primary analysis. The final analysis at day 365 (2027-12-04) repeats the tests on all days up to then. It is reported next to the primary conclusions and does not replace them.

- **Reason:** day 90 is registered as one checkpoint, and daily updates would mean about 90 looks at the p-values. The registration calls day 180 "primary" and day 365 "final", but does not say what happens if they disagree.
- **Already known:** the live MAE above. No test had been computed on live data.
- **Type: clarifies** the interim look. The last paragraph **fills a gap** and is close to a change, because "final analysis" could be read as the one that decides. The registration supports day 180: "If H1 fails at day 180, the conclusion is …".

#### 7. If `claude_v1` ends early

> **7. End of `claude_v1`.** If Anthropic retires `claude-sonnet-5-5` before day 365, `claude_v1` ends on its last working day and keeps its record. Its analyses use the days on which it was scored, and the number of days is reported. Missing days are not filled in. A successor is a new version, analysed separately, and never part of H5.

- **Reason:** the registration does not say what happens if a model stops existing.
- **Already known:** on 2026-12-23 Anthropic listed the retirement as "not sooner than September 28, 2027". That is after day 180 (2027-06-02) and before day 365 (2027-12-04). The live MAE above.
- **Type: fills a gap.** The change rules already say that new versions never replace `v1`.

#### 8. Uncertainty for H6

> **8. Uncertainty for H6 (supplement, not registered).** H6's coverage is the mean over days of the share of hours inside the interval. Next to it the report shows a 95% bootstrap interval: whole delivery days are drawn with replacement 10,000 times with a fixed seed, and the 2.5% and 97.5% quantiles of the mean coverage are reported. H6 is still judged only by whether the coverage itself is between 75% and 85%.

- **Reason:** the hours of one day are not independent, so an interval that treats them as independent would be too narrow. Drawing whole days handles that. It does not handle dependence between days, and the report will say so.
- **Already known:** the uncalibrated warm-up coverage of `gbm_v1` in SE3, 75.8% over 20 days, which is not part of H6. In the backtest, coverage in SE3 was 68% before and 79% after calibration. No calibrated live day exists yet; the first is 2027-01-02.
- **Type: adds.** The first sentence **clarifies**: every other metric is averaged over days in the same way.

#### 9. The zone of H7

> **9. Zone of H7.** H7 was registered without a zone. It is evaluated in SE3, the zone of the primary endpoint. The other zones and the average of all four are shown as descriptive results. H7 stays exploratory, two-sided and outside the Holm correction.

- **Reason:** without a zone, one could pick the zone with the clearest result. SE3 is where H1, H3, H4, H5 and H6 are evaluated.
- **Already known, and it matters here:** the live MAE of both models in every zone. The zones disagree, so the choice affects the answer:

| | SE1 | SE2 | SE3 | SE4 |
|---|---|---|---|---|
| `gbm_adaptive_v1` | 27.9 | 32.1 | 33.3 | 30.0 |
| `gbm_v1` | 30.8 | 30.9 | 27.7 | 27.8 |

In the backtest `gbm_adaptive_v1` had the lower MAE in all four zones.

- **Type: fills a gap**, chosen after results were seen. The amendment says so, and all zones are shown.
