# Decisions on the report

Decisions that are hard to undo or that shape the whole report. Each was argued against by a separate agent that had not seen the work before it was final.

## D1. Where the PDF is built

- **A.** A step in `site.yml` after the dashboard data, allowed to fail, with a time limit.
- **B.** An extra job in `site.yml` that deploys the site a second time.
- **C.** A workflow of its own, `report.yml`, started when a Score run has finished or when `report/` changes on `main`. `site.yml` only copies the PDF that is already published.

Choice: **C**. `site.yml` runs inside the Forecast and Score runs, which hold the `pipeline` queue until it is done. In A and B a slow TeX installation would therefore keep the next forecast waiting. In C no forecast, score or dashboard job ever runs LaTeX.

Reverse: delete `report.yml` and the one step in `site.yml`.

## D2. How live text is written

- **A.** Chapter 9 is generated completely by code.
- **B.** Chapter 9 is written by hand with macros for numbers, and short generated sentences that only state facts, switched by phase.
- **C.** Results are only tables and figures, without sentences.

Choice: **B**. The explanations of how to read a table stay the same whatever the numbers are, so a person can write them once. Everything that depends on the numbers is generated and tested on ties, missing models and changed rankings.

Reverse: replace `\input{generated/text-...}` with prose.

## D3. Which numbers stand still

- **A.** Everything follows the data, also the market facts in chapter 2.
- **B.** Chapters 2 and 5 describe a fixed period, 2024-01-01 to 2026-12-04 (the day before launch). The backtest is fixed anyway. Only the title page, the abstract, chapter 9, the conclusion and appendices B, D and H move.

Choice: **B**. Sentences such as "prices are highest in SE4" are written by hand and must stay true. It also keeps the market description to what was known at launch.

Reverse: change `DESCRIPTIVE_END` in `src/spf/report/data.py`.

## D4. Power

- **A.** No power analysis.
- **B.** The smallest detectable difference after 180 days, from the variance of the daily loss differences in the backtest, with the standard and the HAC variance, with and without the strictest Holm step.
- **C.** A block bootstrap of the backtest differences.

Choice: **B**, as the specification asks. It is a formula a reader can check by hand, and showing both variances shows how much the independence assumption matters.

Reverse: remove one table.

## D5. Which statistics appear before day 90

- **A.** Averages only, no measure of uncertainty at all.
- **B.** Averages, their spread over days as a plain figure, and the sensitivity analysis of amendment 4. No interval for any difference between models, and no bootstrap interval for H6 before the checkpoints.
- **C.** Confidence intervals for the averages from the start.

Choice: **B**. A confidence interval for a difference is a test in other clothes, so it waits for day 90. The bootstrap interval of H6 belongs to the checkpoints and is computed with them.

Reverse: call the functions earlier. The lock in `spf.eval.hypotheses` would have to be changed for that, on purpose.

## D6. Title

- **A.** *Forecasting Swedish day-ahead electricity prices in real time: a pre-registered comparison of statistical, machine-learning and language-model forecasts*
- **B.** *Before the auction closes: a live, pre-registered test of electricity price forecasts in Sweden*
- **C.** *Seven forecasters, one auction: a year of pre-registered electricity price forecasts for Sweden*

Choice: **A**, the working title. It says what was done and can be searched for. C promises a year that has not passed yet.

Reverse: `title` in `report/settings.yaml`.
