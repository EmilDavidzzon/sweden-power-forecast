# Decisions on the report

Decisions that are hard to undo or that shape the whole report. A separate agent that had not seen the work argued against each choice on 2026-12-23. Its strongest objection and what came of it are listed under every decision.

## D1. Where the PDF is built

- **A.** A step in `site.yml` after the dashboard data, allowed to fail, with a time limit.
- **B.** An extra job in `site.yml` that deploys the site a second time.
- **C.** A workflow of its own, `report.yml`, started when a Score run has finished or when `report/` changes on `main`. `site.yml` only copies the PDF that is already published.

Choice: **C**. `site.yml` runs inside the Forecast and Score runs, which hold the `pipeline` queue until it is done. In A and B a slow TeX installation would therefore keep the next forecast waiting. In C no forecast, score or dashboard job ever runs LaTeX.

Objections: LaTeX inside the `pages` queue would bring the waiting back. Every deployment replaces the whole site, so a failed download could lose the last good PDF. If `site.yml` asked for more permissions than Forecast and Score give it, their runs might not start at all.

Outcome: C with these additions. LaTeX runs outside every shared queue. Only `site.yml` deploys. The last good PDF is kept in the Actions cache as well as on the site. The permissions of `site.yml` do not change, and a test checks them against the callers. This departs from section 6.4 of the specification, which puts the build in the site job.

Reverse: delete `report.yml` and the steps called "Report" in `site.yml`.

## D2. How live text is written

- **A.** Chapter 9 is generated completely by code.
- **B.** Chapter 9 is written by hand with macros for numbers, and short generated sentences that only state facts, switched by phase.
- **C.** Results are only tables and figures, without sentences.

Choice: **B**. The explanations of how to read a table stay the same whatever the numbers are, so a person can write them once. Everything that depends on the numbers is generated and tested on ties, missing models and changed rankings.

Objection: a linter that catches digits does not catch claims in words, such as "LEAR leads".

Outcome: the linter also flags comparisons between named models in the hand-written live chapters. The conclusion is written now for every possible outcome, including the registered headline if H1 fails. The PDFs from simulated data have other rankings than the real one, and are read for sentences that no longer hold.

Reverse: replace `\input{generated/text-...}` with prose.

## D3. Which numbers stand still

- **A.** Everything follows the data, also the market facts in chapter 2.
- **B.** The market facts in chapter 2 describe a fixed period, 2024-01-01 to 2026-12-04 (the day before launch). The backtest is fixed anyway. Everything about the live record moves.

Choice: **B**. Sentences such as "prices are highest in SE4" are written by hand and must stay true. It also keeps the market description to what was known at launch.

Objection: if chapter 5 also stopped on 4 December, it would hide the missing weather behind the forecasts for 11 and 12 December.

Outcome: only market facts stand still. Data coverage, incidents, running costs and the replay follow the record. Chapter 9 shows the price level of the live period, because an average error cannot be read without it.

Reverse: change `DESCRIPTIVE_END` in `src/spf/report/data.py`.

## D4. Power

- **A.** No power analysis.
- **B.** The smallest detectable difference after 180 days, from the variance of the daily loss differences in the backtest, with the standard and the HAC variance, with and without the strictest Holm step.
- **C.** A block bootstrap of the backtest differences.

Choice: **B**, as the specification asks. It is a formula a reader can check by hand, and showing both variances shows how much the independence assumption matters.

Objection: neither variance alone gives the power of the registered test. The test divides by the standard variance, while the mean difference really varies with the long-run variance.

Outcome: the table gives the detectable difference for the registered test, (z_crit √γ₀ + z_power √LRV) / √n, next to the two simple versions. It also gives the real size of the nominal 5% test, and the range over all 180-day stretches of the backtest. The text says that the analysis is not registered and was made after live results had been seen.

Reverse: remove one table.

## D5. Which statistics appear before day 90

- **A.** Averages only, no measure of uncertainty at all.
- **B.** Averages, their spread over days as a plain figure, and the sensitivity analysis of amendment 4. No interval for any difference between models, and no bootstrap interval for H6 before the checkpoints.
- **C.** Confidence intervals for the averages from the start.

Choice: **B**. A confidence interval for a difference is a test in other clothes. It appears only in the three frozen checkpoint results, never on running data. The same holds for the bootstrap interval of H6.

Objection: `hypotheses.coverage()` returned the bootstrap interval without checking the phase, so chapter 9 could have computed it too early. "Waits for day 90" could also be read as daily updates from day 91.

Outcome: the interval is computed only inside `evaluate()`, behind the lock, and a test checks that. "Spread" means the standard deviation of one model's daily errors, never a standard error and never the spread of a difference.

Reverse: call the functions earlier. The lock in `spf.eval.hypotheses` would have to be changed for that, on purpose.

## D6. Title

- **A.** *Forecasting Swedish day-ahead electricity prices in real time: a pre-registered comparison of statistical, machine-learning and language-model forecasts*
- **B.** *Before the auction closes: a live, pre-registered test of electricity price forecasts in Sweden*
- **C.** *Seven forecasters, one auction: a year of pre-registered electricity price forecasts for Sweden*

Choice: **A**, the working title. It says what was done and can be searched for. C promises a year that has not passed yet.

Objection: "language-model forecasts" can sound like several language models. Outcome: kept; the abstract says that there is one model with one prompt.

Reverse: `title` in `report/settings.yaml`.

## D7. More references than planned

The specification expects 35 to 55 references. There are 78.

- **A.** Cut to 55 by dropping sources for single facts.
- **B.** Keep one source per claim that is not my own derivation, and drop only sources that repeat another.

Choice: **B**. About twenty of them are official documents behind single facts about the market or the software (rules, dates, documentation), which the specification's estimate did not count. A fact without a source could not be checked.

Reverse: remove a citation and run `spf report lint`, which names keys that are no longer used.

## D8. No comparison of the models before day 30

The first review pointed out that chapter 9 ranked the models after 20 days, although the report says that the first descriptive look comes on day 30.

- **A.** Keep the sentences that say which model has the lowest error, with a warning.
- **B.** Show the tables and figures from the start, but let the text compare no models before day 30.
- **C.** Hide the tables as well until day 30.

Choice: **B**. The numbers are public on the dashboard anyway, so hiding them would achieve nothing. A sentence that names a leader is a reading of the data, and the plan puts the first reading on day 30.

Outcome: `src/spf/report/text.py` writes no comparison in the phase `start`, and `tests/test_report_text.py` checks that.

Reverse: remove the condition on `Phase.START` in `text.py`.

## D9. A fault in the price check

`src/spf/data/validate.py` rejected a whole zone-day if any price lay outside -500 to 5000 EUR/MWh (`sanity_range_eur_mwh` in `config/settings.yaml`). The auction's lower limit has been -600 since 29 May 2026. A real price between -600 and -500 would therefore have made that zone-day count as missing, against the rule that true prices are never removed. It never happened: no zone-day has failed the check since 1 January 2024.

- **A.** Change the range within the work on the report.
- **B.** Describe the fault in chapter 5 and leave the code to a separate change.
- **C.** In that separate change, set the lower limit to the auction's own -600.
- **D.** In that separate change, set it well below the auction's limit.

Choice for the report: **B**, because that work was not allowed to touch the live pipeline or its configuration.

Correction: the first version of this entry also gave as a reason that `claude_v1` reads the same setting. That was wrong. It reads its own copy in `config/models/claude_v1.yaml`, which is frozen and stays at -500 to 5000.

Afterwards, on 23 December 2026, Emil chose **D** with -1000. The auction's lower limit moves in steps of 100, and the check is only there to catch broken data. The upper limit stays at 5000: the auction's maximum is 4000 and moves in steps of 500. All prices stored so far pass both the old and the new range, so no input, forecast or score changes.

Reverse: `sanity_range_eur_mwh` in `config/settings.yaml`.

## D10. Which days the comparison without 11 and 12 December uses

Amendment 4 repeats "the MAE comparisons of H1 to H5" without the two days, but does not say which days that covers once tests exist. The second review showed that the report used every day so far, which after a checkpoint is not the sample of the analysis it stands next to.

- **A.** Every day so far, at all times.
- **B.** Every day so far before day 90, then the days of the interim analysis, then those of the primary analysis, also after day 365.
- **C.** One table per checkpoint.

Choice: **B**. The comparison exists to show whether a conclusion depends on the two days, so it must use the days on which the conclusion rests. C adds tables that decide nothing.

Reverse: remove the cutoff in `ReportData.sensitivity`.

## D11. What the report shows while a checkpoint waits

A checkpoint's tests wait if a day in its range may still be scored late. The report could not be built in that state.

- **A.** Stop the build and keep the last PDF until the day has been scored.
- **B.** Build the report as it looked in the phase before.

Choice: **B**. With A the live tables would stand still too, and an issue would report an error where there is none.

Reverse: `ReportData.phase`.
