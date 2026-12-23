# Audit and living report: build specification for Claude Code

Repo: `EmilDavidzzon/sweden-power-forecast`. Written 2026-12-23, when 20 delivery days (2026-12-05 to 2026-12-24) had been forecast and scored.

Two jobs:

- **Part A, audit.** Check the experiment end to end, fix what is broken in the pipeline and the documents, and write down what is odd in the models without changing them.
- **Part B, report.** A thesis-style LaTeX report in the repo, with full theory, that rebuilds itself with new results for as long as the experiment runs.

Part A comes first. Three code paths run for the first time around 1 and 2 January 2027 (section 3.2), so Part A has a deadline.

---

## 0. How to work

1. Read this file, `CLAUDE.md`, `PREREGISTRATION.md` and `METHODOLOGY.md` before writing anything. Read other files when you need them. Start in plan mode and show Emil the plan.
2. There are five checkpoints (STOP A to STOP E, section 12). At each one, show what is asked and wait for Emil.
3. Work lean: no re-reading of files you have already read, no polling loops, long jobs in the background, short reports. If usage may run out in the middle of something, commit what works and write the rest as a TODO list in `docs/audit/TODO.md`.
4. Audit fixes go to `main` as small commits with tests. The report is built on a branch `report` with a pull request, merged at STOP E. The bots push to `main` several times a day, so rebase often and never force push.
5. If this file and the code disagree, check the code, say so, and follow what is true. Every number quoted here is from 2026-12-23 and has to be recomputed before it is used anywhere.

## 1. Rules that override everything else

The hard rules in `CLAUDE.md` apply in full. In this job they mean:

1. **No model changes.** No recipe is touched: no code path that affects a forecast, no config, feature, prompt or hyperparameter of a `v1` model. If the audit finds a weakness in a model, it is reported and added to the backlog as a candidate `v2`. It is not fixed.
2. **No dependency drift.** Adding packages for the report (matplotlib and so on) must not change the locked version of any package the models use. Put them in a separate uv dependency group called `report`, which the forecast and score jobs do not install. Prove it twice: diff `uv.lock` and show that no existing package changed version, and replay two past delivery days with exactly zero difference (section 3.3).
3. **`forecasts/`, `ledger/` and existing files in `scores/daily/` are read-only.** If a stored score turns out to be wrong, stop and tell Emil. Do not correct it.
4. **`PREREGISTRATION.md` is append-only.** Only the "Amendments" section may grow, only with text Emil has approved at STOP B.
5. **No significance tests before the pre-registered day.** Do not compute, print, log or mention a test statistic or p-value on live data before day 90 (section 4, item 1). This includes your own scratch work.
6. **Backtest and live never mix.** Every backtest number in the report carries the word "backtest" in the same sentence, caption or table title.
7. **`claude_v1` is never backtested or re-run.** No paid API call without Emil's yes.
8. **The report can never harm the record.** A failed LaTeX build must not block, delay or fail forecasting, scoring or the dashboard.
9. **Nothing invented.** No made-up reference, number, quote or market fact. If something cannot be verified, leave it out or mark it as unverified.

## 2. Already checked on 2026-12-23

These were checked from a fresh public clone. Do not redo them by hand. Turn them into code (section 3.4) so that they can be repeated.

| Check | Result |
|---|---|
| Completeness | 20 delivery days, 7 of 7 models each day, all `ok`, all on time, all scored |
| Hash ledger | 140 rows, every file hash matches |
| Frozen recipes | One `config_sha256` per model over all 20 days |
| Scores | MAE recomputed from the raw price files for every model, zone and day. Largest difference 3e-14 |
| Summary | `scores/summary.json` MAE equals the mean of the recomputed daily values |
| Replay | 2026-12-17 and 2026-12-24 re-run from the repo alone on another x86 machine with AVX-512, like the live runs of those days (`spf rebuild`, then `spf forecast --date T --dry-run` with the six free models): P10, P50 and P90 identical to the committed files, difference exactly 0 |
| Quantile order | P10 <= P50 <= P90 in every row |

The replay result matters for the report. Use this claim: "Every deterministic forecast can be reproduced exactly from the repository on an x86 machine with the same processor setting. On other processors, single hours of the tree models can differ by several EUR/MWh."

Corrected on 2026-12-23, after all 20 days were replayed in a separate Claude session on an Intel Xeon with AVX-512: numpy rounds `** 3` in the `wind3` feature differently with and without AVX-512, and GitHub's runners have both kinds of processor. Recomputing `wind3` from each committed `inputs.parquet` shows which setting the live run had. AVX-512 on: 5, 7, 9, 11, 13, 14, 15, 17, 18, 19, 21, 23 and 24 December. Off: 6, 8, 10, 16, 20 and 22 December. The tree models had no weather on 12 December, so it has no fingerprint; it replays with AVX-512 off. With the right setting, all six models match on all 20 days.

---

# Part A: the audit

## 3. Findings and checks

### 3.1 Known findings

Confirm each one, then act as described.

**Statistics (highest priority)**

- **F1. Two pre-registered tests are not implemented.** `dm_tests` in `src/spf/pipeline/score.py` only runs the one-sided test "row model is more accurate than the reference". H4 is two-sided. H5 says that `claude_v1` is *worse* than `gbm_v1`, which is the opposite direction from what the code computes for that pair. `dm_test.holm` exists but nothing in the scoring pipeline calls it for H1 to H5.
  *Fix:* a new module `src/spf/eval/hypotheses.py` that evaluates exactly H1 to H7 as registered: the right zone, the right pair, the right direction, two-sided for H4, Holm over H1 to H5, both the standard and the HAC statistic, coverage for H6, exploratory for H7. Unit tests with hand-computed fixtures and synthetic data where the answer is known. It refuses to run on live data before the allowed day.
- **F2. The code would show tests too early.** `MIN_COMMON_DAYS = 30`, and README, METHODOLOGY and SPEC say tests are shown from 30 common days. The pre-registration says "Day 30: first descriptive look, no tests" and "Day 90: tests labelled interim". Unchanged, p-values appear in `scores/summary.json` when day 30 (delivery day 2027-01-03) is scored on 2027-01-02.
  *Fix:* the pre-registration wins. Nothing is computed or shown before day 90. Update the code, the dashboard and the documents.
- **F3. `"interim": True` is hard-coded** in `build_summary`, so the results would still say "interim" after day 180.
  *Fix:* derive the phase from the number of delivery days (section 6.3) in one function that the scoring job, the dashboard and the report all use.
- **F4. The summary runs about 60 tests** (every model against two references, in four zones and in total) without correction. Once tests are allowed, only H1 to H5 are inferential. The rest must be labelled descriptive.

**Operations**

- **F5. Empty commits.** 139 of 232 commits are `score: nothing new`. The only change in them is `generated_at_utc` in `scores/summary.json`.
  *Fix:* do not rewrite the summary when nothing else in it changed. Then nothing is committed and the site is not redeployed. Old commits stay.
- **F6. The backup trigger's token expires on 2027-12-02.** Day 365 is 2027-12-04, and its forecast is made on 2027-12-03. Without a new token, the last two forecasts depend on GitHub's scheduler alone, which has been hours late before.
  *Fix:* `spf health` opens an issue from 2027-11-01 as a reminder. Put the date in `config/settings.yaml`.
- **F7. Claude's model may be retired before day 365.** Anthropic lists `claude-sonnet-5-5` as a legacy model with retirement "not sooner than September 28, 2027". Day 180 (2027-06-02) is safe, day 365 is not. Check https://platform.claude.com/docs/en/about-claude/model-deprecations again.
  *Fix:* document what happens then: `claude_v1` ends on its last working day and keeps its record, H5 is unaffected at day 180, and any successor is a new version. Add a monthly check or a dated reminder issue.

**Documents that no longer match reality**

- **F8.** README status still says "Launching with delivery day 2026-12-05". README, METHODOLOGY and CHANGELOG still contain hidden TODO and DRAFT comments for STOP 2 to STOP 4 (final GBM settings, conformal decision, links to the coverage table, the backtest and the pre-registration). CLAUDE.md still says the backup trigger is "prepared but not deployed", although it is the main scheduler.
  *Fix:* fill them all in and remove the comments. The README status line should update itself with the day number.
- **F9.** Compare every factual statement in README, METHODOLOGY, SPEC, CLAUDE.md and the model cards with the code and configs. Produce a table: statement, document, what the code does, action. SPEC.md is a historical document and is not edited. Deviations from it go in METHODOLOGY.

**Data days with weaker inputs**

- **F10. 2026-12-11 and 2026-12-12.** Issued too early by a late scheduler. The first used a weather run one day older than planned. On the second, both GBMs and `claude_v1` had no weather at all. They are official and stay official. They also enter the CQR calibration window. Quantify their influence (section 4, item 4). First look on 2026-12-23: leaving both out moves `gbm_v1`'s all-zone MAE from 29.3 to 28.5 and does not change the ranking.
- **F11. 2026-12-19.** The weather run was late. The naive models were issued at the first attempt, the other five an hour later with the right run. The rules worked. The naive files say `weather_fallback: true` although naive models use no weather, which is misleading. Fix the flag for future files only.

**Model behaviour: report, do not change**

- **F12. `gbm_v1` forecasts too low.** In the backtest the actual price was above its P50 in 56 to 62% of hours, depending on the zone. A calibrated median gives 50%. Its mean error was negative in 15 to 18 of 18 months in every zone, and about -40 EUR/MWh in SE3 in November 2026, when prices jumped. `gbm_adaptive_v1` is much closer (49 to 54%). Explain why: price levels have risen, and an expanding window gives old, cheaper days the same weight as new ones, which pulls the medians in the leaves down. That trees cannot predict beyond the target values they were trained on is a general property, and in November 2026 (backtest) it did matter on the dearest days. The highest price in training was 398 to 738 depending on the zone, and the highest P50 117 to 299. A leaf holds the median of at least 60 hours, so the reachable P50 is much lower than the highest price: 155 to 239 in SE3. On four of the five dearest days there, the highest P50 was 94 to 98% of that limit. It is not the only reason. (Figures corrected 2026-12-23, see `docs/audit/2026-12.md`.) Separate two effects: a median forecast lies below the mean when the distribution is skewed to the right, which is correct behaviour, and a share above P50 that differs from 50% is a calibration error, which is not.
- **F13. The live bias has moved north.** Over the 20 live days `gbm_v1` is about 18 to 22 EUR/MWh too low in SE1 and SE2 and close to unbiased in SE3. Show it. With 20 days, do not draw conclusions.
- **F14. The intervals miss on one side.** Live, prices above P90 are far more common than prices below P10 in SE1 and SE2, for all three interval models. CQR moves both ends by the same amount, so it can fix the total coverage but not the asymmetry. This is a known limit of the method and belongs in the theory and the discussion. An asymmetric version is a backlog item.
- **F15. Claude's retries change the forecast.** On 2026-12-16 and 2026-12-21 the first answer was rejected only because the hours were labelled `"00"` instead of `"00:00"`. The second answer had other numbers (SE1 at 00:00 went from 50 to 70 on the first of those days). The rule was fixed in advance, so the official forecasts are valid, but the report must say that the retry is a new draw. Keep count of retries. A more tolerant parser is a `v2` idea.
- **F16. LEAR's short windows are very sparse.** The backtest report shows about 5 of 107 inputs kept in the 56-day window. Section 7, chapter 4, explains why with a formula.

### 3.2 Three things that run for the first time around New Year

Rehearse each one before 31 December, in a temporary directory, with simulated data where real data does not exist yet. Show the output at STOP A.

1. **Conformal calibration switches on.** The forecast for delivery day 2027-01-02, issued on 2027-01-01 at about 06:50 UTC, is the first with 28 days in the window. Simulate it: check that `q` is applied per zone, that `p10_raw` and `p90_raw` are kept, that P50 is unchanged, that the JSON schema accepts the file, that the ledger and `spf verify` pass, and that the dashboard stops showing the warm-up note and shows the calibrated band. Recompute `q` by hand for one zone.
2. **The first monthly report** (December 2026). Generate it now from the existing days. Check the exclusions section, the wording, and the link from the README.
3. **Day 30.** Delivery day 2027-01-03, scored on 2027-01-02. Check that the phase changes, that the "first descriptive look" text appears, and that no test appears anywhere.

Also rehearse with fixtures: the 23-hour day 2027-03-28 (all models, the Claude validation, scoring, the dashboard) and the first morning in summer time, when gate closure moves to 10:00 UTC.

### 3.3 Checks to run

Data
- Every raw price day against its period count, gaps, duplicates and time zone. The ENTSO-E cross-check on every scored day.
- Weather: run used per day, completeness for all 17 locations, units (m/s, degrees C), no silent change in the archive's variables.
- Point in time: training rows are built for a nominal issue time of 08:00 UTC, live forecasts are issued at about 06:50 UTC. Show that no input becomes available between those two times, so that the information sets are the same.

Forecasts
- **Replay every delivery day to date** for the six deterministic models and require exact equality. Use each file's own `issued_at_utc`. Days before commit `4909c9b` may need the code at their recorded `code_commit`. Run it in the background, since one day takes 3 to 4 minutes. If any day differs, that is a serious finding: stop and report it.
- Naive models against raw prices, exactly. The ensemble against the mean of its two members, exactly.
- `claude_v1`: the forecast file equals the logged response, the logged prompt equals what the template and the stored inputs give, the prompt contains no price for the target day, and the spend ledger matches the token counts.

Scores
- Recompute every metric, not only MAE, with independent code that does not import `spf.eval`: RMSE, daily-mean error, pinball, coverage, width, cheapest-3h regret and hit, direction, rMAE.
- Check the DM and HAC code against an independent implementation (for example statsmodels) on **synthetic or backtest** data only.

Models (tables and figures, no changes)
- Bias, share above P50, share below P10 and above P90, by model, zone and hour of day, for the backtest and live, side by side and clearly labelled.
- Error by price level, by weekday or weekend, and by wind quartile. The ten worst zone-days with the likely cause, only as far as the data supports it.
- Does each model respect the usual order of zone prices? How often does a forecast have SE1 above SE4, compared with reality?
- LEAR: which inputs are kept most often. GBM: gain importance and permutation importance, on backtest data.

Operations and security
- Workflow permissions, pinned actions, secrets, that no token appears in logs or files, the keepalive, issue handling, action versions close to end of life.
- Test coverage of the paths that have never run live.

### 3.4 Deliverables of Part A

1. `uv run spf audit [--replay N|all]`: runs all repeatable checks and writes `reports/audit/YYYY-MM-DD.md` and `.json`. Exit code 1 if an integrity check fails.
2. A workflow `audit.yml`: monthly and manual, `contents: read`, replays the last month and opens a `pipeline-health` issue if anything differs. It pushes nothing.
3. `docs/audit/2026-12.md`: the audit in plain language. One table with id, severity (integrity, statistics, operations, documentation, model behaviour), evidence, what was done, commit. Then "what was checked and found correct". No padding.
4. `docs/backlog.md`: candidate `v2` models with the evidence and an honest guess at the value. At most one new version per family per 28 days, so none can take effect before 2027-01-02. Do not build any.
5. All fixes committed with tests, CI green, CHANGELOG entry.

---

## 4. Pre-registration: clarifications for Emil to decide (STOP B)

Draft these as dated amendments. Each one says what changes, why, and what was already known when it was written. State openly that they were written after 20 or so live days had been seen. Emil approves, edits or rejects each one.

**Decided 2026-12-23:** 1 to 5, 7 and 8 approved, 6 reworded by Emil, and a ninth added (H7 is evaluated in SE3). The texts in PREREGISTRATION.md apply; the list below is the brief they were drafted from.

1. **No tests before day 90.** The registration already says so. The code and documents are corrected to match it (F2).
2. **How H4 and H5 are computed.** H4: two-sided p-value. H5: one-sided, alternative "`gbm_v1` is more accurate than `claude_v1`". Give the formulas.
3. **Main statistic.** SPEC.md section 8, committed before launch, says the standard DM statistic is reported and the Newey-West version is for robustness. Confirm it: conclusions use the standard statistic, the HAC version is always shown next to it, and if the two disagree at 5% the report says that the result is not robust.
4. **Sensitivity analysis.** The main analysis keeps every official day. A secondary analysis leaves out 2026-12-11 and 2026-12-12. It is descriptive and cannot replace the main one.
5. **Sample.** The primary endpoint uses the first 180 delivery days on which both models have on-time forecasts. If days are missing, the analysis moves later and does not use fewer days. "Day N" for the checkpoints still counts calendar delivery days.
6. **Interim looks.** The day 90 tests change nothing: the experiment does not stop early and no conclusion is drawn from them, so no alpha is spent. Conclusions come at day 180.
7. **End of `claude_v1`.** If the model is retired before day 365, its analysis uses the days it existed, and the number of days is reported.
8. **Uncertainty for H6.** Supplement, not registered: a bootstrap interval for the coverage that resamples whole days, because the hours of one day are not independent.

If Emil finds that any of these changes a decision rule and does not only clarify it, it must be labelled as a change.

---

# Part B: the living report

## 5. What it is

A report in LaTeX that reads like a master's thesis: a market chapter, a literature review, full theory with derivations, data, design, models, a backtest chapter, live results, discussion and limitations. It lives in the repo, and the results parts update themselves as days are scored.

- Working title: *Forecasting Swedish day-ahead electricity prices in real time: a pre-registered comparison of statistical, machine-learning and language-model forecasts*. Suggest two alternatives at STOP C.
- Author: Emil Fekete Davidsson.
- Reader: someone with a master's degree in economics, statistics or data science who knows nothing about electricity markets. A recruiter should get the point from the abstract and the first two pages. A quant should find every formula needed to rebuild the models.
- Emil has to be able to defend every page. So the theory explains intuition before algebra, defines each symbol when it first appears, and works through a small numerical example wherever a method is not obvious.
- Length: whatever the content needs. Expect 12,000 to 16,000 words in the body, plus appendices. Do not pad.

## 6. How it updates itself

### 6.1 Structure

```
report/
  main.tex  preamble.tex  references.bib  Makefile  .gitignore
  chapters/      01-introduction.tex ... 11-conclusion.tex, appendix-*.tex   (written by hand)
  notes/         day-020.tex, day-030.tex ...   dated interpretations (section 6.5)
  generated/     numbers.tex, phase.tex, tab-*.tex, fig-*.pdf   (made by code, gitignored)
  snapshots/     day-030.pdf ... with their frozen numbers   (committed at checkpoints)
  citation_audit.md
src/spf/report/  data.py  figures.py  tables.py  phase.py  lint.py  build.py
```

Emil's other project `EmilDavidzzon/favar-text-factor` has a LaTeX report rebuilt by GitHub Actions. Look at its `report/` folder and `daily.yml` for the preamble, the TeX packages and the build. Reuse what works.

Commands: `uv run --group report spf report data`, `spf report build`, `spf report lint`, `spf report snapshot --day N`.

### 6.2 Numbers

- No live number is ever typed into a chapter. Every one is a LaTeX macro in `generated/numbers.tex`, made from `scores/`, `forecasts/`, `ledger/`, `logs/` and `backtest/report.json`. Give macros readable names, for example `\LiveMaeGbmSEthree`.
- `spf report lint` fails if a chapter that contains live results has a bare digit outside a macro, label, citation, year or a line marked `% static-ok`. It also fails on undefined macros, undefined references and citations, leftover TODO markers outside `notes/`, and em dashes.
- Text built from templates may only state facts: which model has the lowest error, in how many zones, over how many days. It never explains and never uses words like "significant", "proves" or "outperforms" before the phase allows it. Test the templates on made-up data: ties, one day, missing models, changed rankings, a model that has ended.

### 6.3 Phases

One function gives the phase from the delivery-day count and controls the abstract, chapter 9 and the conclusion:

| Phase | Days | What the report shows |
|---|---|---|
| `start` | 1 to 29 | Descriptive tables. "Too early to compare models." |
| `descriptive` | 30 to 89 | Adds figures over time and the first dated interpretation. No tests. |
| `interim` | from day 90 | Adds H1 to H7 and the descriptive tests on days 1 to 90, labelled interim, no conclusions. Not updated before `primary` |
| `primary` | from the 180th common day | The registered analysis, frozen at that day, with the only conclusions on H1 to H5, plus ongoing averages shown separately |
| `final` | from day 365 | The tests once more on days 1 to 365, next to the primary conclusions, which they do not replace |

Tests exist for three fixed ranges of days (`interim`, `primary`, `final`), in `tests` in `scores/summary.json`. At each of the three, the result is committed as a snapshot and never recomputed with later data. No other test statistic is computed on live data, in text, figures or tables. Build the PDF for all five phases with simulated data in the tests and look at each one.

### 6.4 Build and publish

- Published at `https://emildavidzzon.github.io/sweden-power-forecast/report.pdf`, linked from the dashboard and the README.
- The site build makes the report after the dashboard data, only when there is a new scored day or a change in `report/`. Otherwise it reuses the published PDF. If the build fails, the site is deployed with the last good PDF and a `pipeline-health` issue is opened. The dashboard is never blocked.
- The daily PDF and `generated/` are not committed. Snapshots at days 30, 90, 180 and 365 are committed and tagged (`report-day-030`).
- The front page shows the day number, the last scored day, the phase, the commit and the build time. Fix PDF metadata so that the same inputs give the same file as far as LaTeX allows.
- CI builds the report on pull requests that touch `report/` or `src/spf/report/`.

### 6.5 Interpretation is dated and belongs to Emil

Automatic text cannot interpret, and interpretation written today can be wrong in March. So:

- Each interpretation is a file in `report/notes/`, with its own date, day number and frozen numbers. The PDF prints them in order under "Written on day N, using the data available then". Old notes are never edited, only followed by new ones.
- Claude Code writes a draft for each note, marked in the source and visibly in the PDF as "Draft, to be rewritten by the author". Emil rewrites it in his own words, and the mark is removed when he says so.
- Start with `day-020` (or the current day): what the first weeks look like, the two degraded days, and why nothing can be concluded yet.
- `docs/report-checkpoints.md` is a short guide for days 30, 90, 180 and 365: which command to run, which questions the note should answer, what may and may not be claimed.

## 7. Contents

Front matter: title page with status box, abstract, a half-page "How to read this report" (what is fixed, what updates, what the phases mean), contents, lists of figures and tables, abbreviations, notation.

**1. Introduction.** The question and why day-ahead prices suit a daily live test. Why a live record is stronger evidence than a backtest: look-ahead bias, repeated tuning on the same test period, selective reporting. The research questions, taken from the pre-registration. What the report contributes and what it does not. Outline.

**2. The market.** The European day-ahead auction and the clearing algorithm. Bidding zones and why Sweden has had four since November 2011. Merit order and marginal pricing, with a worked example with a few plants. What drives prices in the north (hydro, wind, exports) and in the south (nuclear, transmission from the north, continental coupling). Bottlenecks and price differences. Flow-based capacity calculation in the Nordics. The change to 15-minute periods on 1 October 2025. Negative prices and spikes. Then stylised facts from the repo's own data from 2024: level by zone, daily and weekly shape, volatility, skewness, autocorrelation, zone spreads. Every institutional fact needs a primary source (Svenska kraftnät, Energimarknadsinspektionen, Nord Pool, ENTSO-E, EU regulation).

**3. Related work.** Organised by question, not paper by paper: (a) statistical and machine-learning price forecasting and the call for common benchmarks, (b) probabilistic price forecasting, (c) calibration windows, transformations and forecast combination, (d) language models as forecasters and the problem that they may have seen the answers in training, (e) evaluation and pre-registration in forecasting. End with the gap this project fills, stated modestly.

**4. Theory.** The longest chapter. For each topic: intuition, definition, result, derivation or proof, consequence for this project.
- *Forecasting as a decision under loss.* Information set $\mathcal{F}_{\text{issue}}$ and what "point in time" means formally. Proof that the conditional median minimises expected absolute error, and that the pinball loss gives the quantile. Why that means P50 is judged with MAE, and why a mean error different from zero is not a mistake in itself for a skewed distribution. Proper scoring rules. Pinball loss as an approximation of CRPS.
- *Price series.* Seasonality, spikes, mean reversion, changing regimes. Why a logarithm fails when prices can be negative. The asinh transformation with median and MAD, its behaviour near zero and in the tails, and what happens to a forecast when it is transformed back.
- *Naive benchmarks and rMAE.* Definition, why a relative measure is needed, how it depends on the benchmark's own bad days.
- *Regularised regression and LEAR.* From autoregression to 107 inputs with 56 observations. The lasso, its geometry, soft thresholding in the orthonormal case, bias and variance, LARS, choosing the penalty by AIC, degrees of freedom. Then the project's special case. With noise variance set to $\mathrm{var}(y)$ the criterion is $\mathrm{RSS}/\mathrm{var}(y) + 2\,\mathrm{df}$ up to a constant, so one more input pays off only if it raises $R^2$ by more than $2/n$: about 3.6 percentage points at $n = 56$ and 0.3 at $n = 728$. Check this derivation against the scikit-learn source, then use it to explain F16. Averaging over calibration windows.
- *Trees and gradient boosting.* Regression trees, boosting as functional gradient descent, the quantile gradient, what LightGBM changes (histograms, leaf-wise growth), the role of each hyperparameter used. Why a tree ensemble cannot extrapolate in levels, with a small figure. Say that this is a general property and that it was not what limited `gbm_v1` in November 2026 (F12): its forecasts stayed far below the highest prices it was trained on. Recency weights: for weights $0.5^{a/60}$ the effective sample size $(\sum w)^2/\sum w^2$ tends to about $2 \cdot 60/\ln 2 \approx 173$ days. Verify it. Quantile crossing and sorting.
- *Combining forecasts.* The error decomposition for an average of two forecasts, the role of the correlation between errors, why equal weights are hard to beat.
- *Language models as forecasters.* What the model receives and what it does with it, as far as that can be known. Why a backtest would be invalid: formalise training-data contamination as conditioning on information from after the issue time. Sampling variation, and what follows from having one draw per day.
- *Conformal prediction.* Exchangeability. Split conformal prediction with the coverage theorem and its proof. CQR and its proof. Then the honest part: price errors over time are not exchangeable, the 24 hours of a day are dependent, and the window rolls, so the guarantee does not apply here and coverage is an empirical question, which is what H6 tests. Why symmetric CQR cannot repair one-sided misses (F14). Related work on adaptive versions.
- *Comparing forecasts.* The Diebold-Mariano test: assumptions, statistic, asymptotics. The multivariate version of Lago et al. (2021). HAC variance and the bandwidth rule used. One-sided and two-sided p-values. Small-sample correction (Harvey, Leybourne and Newbold) and whether it is used here. How the null differs from Giacomini and White. What it means that the models are re-estimated every day. Multiple testing: the family-wise error rate, Holm's procedure and a proof. Repeated looks at the data.
- *Power.* The smallest difference that can be detected after 180 days, from the variance of daily loss differentials **in the backtest**, for H1 to H4, with and without the strictest Holm step. State clearly that there is no such number for H5.

**5. Data.** Sources, licences, coverage, validation, the DST bug in the price source and how it was handled, the cross-check, weather locations and weights, the availability table, descriptive statistics.

**6. Design of the experiment.** The daily timeline as a figure. Gate closure and the two on-time checks. First write wins. The hash chain with a formula, and what it does and does not prove: it makes changes visible, and it does not by itself prove when a file was made. That comes from GitHub's own run records. Frozen recipes and versions. The pre-registration and its amendments. Threats to validity, each with the countermeasure and what remains.

**7. The models as implemented.** Exact equations, inputs, settings and refit rule for all seven, matching the code line by line. A table of the 32 GBM features and one of the 107 LEAR inputs, both generated from the configs. The tuning procedure and its result. What differs from the LEAR in Lago et al. (2021) and why. The Claude prompt, the validation and the retry rule. Runtime and cost.

**8. Backtest.** What it is for and why it is not a result. Setup, accuracy by zone and month, shift test, LEAR windows, interval calibration, the bias in F12. How it compares with the Nord Pool results in Lago et al. (2021), and why the comparison is loose.

**9. Live results.** Fully automatic, by phase. Status and completeness. Accuracy by model and zone with the number of days. Error over time. Error by hour. Calibration of the quantiles. Interval coverage with the warm-up marked. Cheapest three hours in words a household understands. Claude next to the trained models, with its retries and cost. The registered hypotheses, when the phase allows. The sensitivity analysis. Every incident and exclusion.

**10. Discussion.** Emil's dated notes. Below them a fixed part: what the design can and cannot show, how results should be read if the models differ little, limits (one market, one year, no outage, load or fuel data, public weather only, one language model with one prompt).

**11. Conclusion.** Depends on the phase. Before day 180 it says in a few sentences that there is no conclusion yet and when there will be one.

**Appendices.** A: the pre-registration word for word with amendments. B: incident log and audit summary. C: tuning grids. D: full results by zone and month. E: the Claude prompt and one full example with its answer. F: how to reproduce a forecast, with the replay result. G: data sources and licences. H: software versions. I: proofs that would interrupt the main text.

Acknowledgements must include a true statement of AI use: Claude Code wrote the code and first drafts of the text under Emil's direction, and `claude_v1`, one of the models tested, is made by the same company as that tool. Say that this is a conflict of interest to be aware of, and which safeguards limit it (frozen prompt, same scoring code for all models, pre-registered direction).

## 8. Figures and tables

- Vector PDF from matplotlib, one shared style, the dashboard's model colours, readable in greyscale (line styles or markers as well as colour), text in the document's font size, units on every axis, and captions that can be understood on their own and give the number of days. Diagrams in TikZ.
- Required figures: the daily timeline, the system and data flow, merit order example, price history by zone, daily profiles, price distribution with skewness, pinball loss, asinh against log, soft thresholding, tree extrapolation, a CQR illustration, rolling MAE, error by hour, quantile calibration, coverage over time, and forecast against outcome for three days chosen by a fixed rule (latest, best and worst day of the ensemble) so that nobody can pick favourites.
- Tables with `booktabs`, numbers aligned, units in the header, the number of days in every results table. Bold for the lowest error is allowed only with a note that it does not mean significant.

## 9. References

Every reference is verified before it is used. For each: check the metadata (Crossref, publisher or arXiv), open a readable version, confirm that it supports the sentence it is attached to, and log it in `report/citation_audit.md` with the link, what was read (full text, working paper or abstract only) and the claim. If only the abstract could be read, the sentence claims no more than the abstract. Anything that cannot be verified is left out. List the papers behind paywalls so that Emil can fetch them through the Bocconi library.

Starting points. **These are from memory and unverified: titles, years and details may be wrong.** Expect 35 to 55 references in the end.

- Price forecasting: Weron (2014, review); Lago, De Ridder and De Schutter (2018); Lago, Marcjasz, De Schutter and Weron (2021); Uniejewski, Nowotarski and Weron (2016); Uniejewski, Weron and Ziel (2018, variance stabilising transformations); Ziel and Weron (2018); Marcjasz, Serafin and Weron (2018, calibration windows); Hubicka, Marcjasz and Weron (2019); Nowotarski and Weron (2018, probabilistic review).
- Methods: Tibshirani (1996); Efron et al. (2004); Zou, Hastie and Tibshirani (2007); Friedman (2001); Ke et al. (2017); Koenker and Bassett (1978); Bates and Granger (1969); Timmermann (2006).
- Evaluation: Diebold and Mariano (1995); Harvey, Leybourne and Newbold (1997); Giacomini and White (2006); Newey and West (1987); Diebold (2015); Holm (1979); Gneiting and Raftery (2007); Gneiting (2011).
- Conformal: Vovk, Gammerman and Shafer (2005); Romano, Patterson and Candès (2019); Gibbs and Candès (2021); Kath and Ziel (2021, power markets).
- Language models and forecasting: Gruver et al. (2023); Tan et al. (2024); Halawi et al. (2024); Karger et al. (ForecastBench); Sarkar and Vafa (2024, look-ahead bias); Lopez-Lira, Tang and Zhu (2025, memorisation).
- Pre-registration: Nosek et al. (2018).
- Swedish and Nordic market: search for primary sources and recent work on bidding zones, flow-based coupling and the merit-order effect.

## 10. How it should read

- British or American spelling, one of them, throughout. Plain academic English. "I" for choices Emil made, no "we".
- Say the thing, then stop. No summary at the end of each section, no "in conclusion" outside the conclusion, no announcement of what a paragraph is about to do.
- Avoid the marks of machine-written text: "delve", "crucial", "pivotal", "landscape", "leverage", "underscore", "showcase", "robust" outside its statistical meaning; "not only X but also Y"; groups of three out of habit; sentences ending in "-ing" clauses that comment on their own importance; "it is worth noting". No em dashes. Vary sentence length.
- Name sources. Never "studies show".
- State weaknesses where they matter, in the same place as the claim, and not only in the limitations chapter.
- Prose in the main text. Lists only for things that really are lists.
- After a full draft, read it once from start to finish only for repetition, contradictions and notation, and fix what you find.

## 11. Tests

- Unit tests for the phase function, macros, tables, text templates and `hypotheses.py`.
- The linter fails on a planted bare number, a planted undefined macro and a planted early p-value.
- The PDF builds with simulated data in all five phases, without LaTeX errors, undefined references or badly overfull boxes. Turn pages into images and look at them.
- A broken `.tex` file does not stop the site from deploying: test it on the branch with a dry run.
- The formulas in chapter 7 agree with the code: for LEAR, GBM weights, CQR, DM and Holm, a small numerical example in the text is computed by a test that calls the real functions.

## 12. Order of work

1. Plan. Then confirm the findings in 3.1 and run the rehearsals in 3.2.
2. `spf audit`, the replay of all days in the background, all checks in 3.3.
3. Fix F1 to F9 and F11, with tests.
   **STOP A, before 31 December:** the audit table, the replay result, the three rehearsals, the bias tables, and anything unexpected.
4. **STOP B:** the draft amendments. Emil decides on each. Commit only what he approves.
5. Report infrastructure: dependency group, macros, phases, linter, build, skeleton with chapters 5 to 9 filled from data, figures.
   **STOP C:** the PDF with automatic results and empty theory chapters, and one page per phase from simulated data. Title options.
6. Literature: collect and verify first, then write chapters 2 and 3. Then chapter 4, one topic at a time. Then 1, 5, 6, 7, 8, 10, 11 and the appendices.
   **STOP D:** the full draft, the citation audit, the list of paywalled papers, and the note Emil has to rewrite.
7. Publishing: site build, fallback, links, CI, snapshot command, checkpoint guide.
   **STOP E:** merge, confirm the live PDF address, confirm that the next forecast and score runs are unaffected.

If usage runs short, the order of value is: 3.2, F1 and F2, the rest of Part A, steps 5 and 7, then the theory chapters.

## 13. Done when

- [ ] Every finding is confirmed or refuted with evidence, fixed or put in the backlog, and listed in `docs/audit/2026-12.md`.
- [ ] All deterministic forecasts to date replay exactly, or every exception is explained.
- [ ] H1 to H7 are implemented exactly as registered, tested on synthetic data, and locked until day 90.
- [ ] The conformal switch, the first monthly report and day 30 have been rehearsed.
- [ ] No model recipe, forecast, ledger row, stored daily score or locked dependency changed.
- [ ] The report builds in every phase and publishes itself, and a failed build does not affect the dashboard.
- [ ] No live number is typed by hand anywhere in the report.
- [ ] Every reference is in the citation audit with what was read.
- [ ] README, METHODOLOGY, CLAUDE.md and CHANGELOG match the code, with no TODO or DRAFT comments left.
- [ ] Emil has a checkpoint guide and knows which notes are his to write.
