# Checkpoints for the report

The numbers, tables and figures of the report update themselves after every scored day. The interpretation does not. This guide says what to do on days 30, 90, 180 and 365.

| Checkpoint | Delivery day | Scored at the earliest | Phase of the report |
|---|---|---|---|
| Day 30 | 3 January 2027 | 2 January 2027 | descriptive |
| Day 90 | 4 March 2027 | 3 March 2027 | interim |
| Primary | the 180th day on which `gbm_v1` and `naive_sd` are both scored in SE3, 2 June 2027 if no day is missed | the day before | primary |
| Day 365 | 4 December 2027 | the day before | final |

If a day is missed, the primary analysis moves. Days 30, 90 and 365 do not, because they count delivery days. While a day inside a checkpoint's range may still be scored late, the tests wait for it and the report stays in the phase before.

## The same every time

1. `git pull`, then `uv run spf rebuild`, `uv run spf verify` and `uv run spf audit --replay 1`. Stop if one of them fails.
2. `uv run --group report spf report note --day N` creates `report/notes/day-NNN.tex` and a file with the numbers of that day. The numbers are frozen: the note will always show what you saw.
3. Write the note in your own words. Use the macros from the numbers file (`\LiveMaeGbmSEthree` and so on). A line with a typed number needs `% static-ok` at the end, and it is your job to check it.
4. Remove the line `% draft: true` when the note is yours.
5. `uv run --group report spf report lint` and `uv run --group report spf report build`, then read the PDF.
6. On days 90, 180 and 365 also run `uv run --group report spf report snapshot --day N`. It stores the PDF, the numbers and the test results of that day in `report/snapshots/`, and refuses to replace an older snapshot.
7. Commit and push to `main`. The report is built and published by itself.

Never change an old note. If it was wrong, say so in the next one. Never change `PREREGISTRATION.md` except by adding a dated amendment, and never after having seen the test it concerns.

## Day 30: description

Questions for the note:

- Which days had the largest errors, and what was special about them?
- Do the models forecast too low or too high on average, and is it the same in all zones?
- Has the calibration of the intervals started (delivery day 2 January 2027)? Two calibrated days say nothing yet about how well it works.
- Were days missed or late, and why?

You may give averages and say which is lowest. You may not say that a model is better, that a difference is clear or significant, or how it will end. No test is computed, not even privately.

## Day 90: interim look

Tests are computed for the first time, on delivery days 1 to 90, and are fixed after that. Table and dashboard show them with the label "interim".

Questions for the note:

- What are the differences in MAE, and how do they compare with the backtest?
- Do the registered test and the HAC version agree? If not, days are correlated and the result is weaker than it looks.
- Is anything wrong with the data or the program that must be corrected before the primary analysis?

You may report the p-values with the words "interim" and "no conclusion". You may not say that a hypothesis is supported or rejected, change a hypothesis, stop early because the result looks good, or run further tests.

## Primary analysis: 180 common days

This is the only analysis that draws conclusions. Section 11 and the abstract change by themselves.

Questions for the note:

- H1 first, whatever it says: the difference and the adjusted p-value.
- Then H2 to H5 in order, each with "supported" or "not supported". "Not supported" does not mean that the opposite is true. Compare with the smallest difference that the experiment could detect (section 4.10).
- H6: the coverage and the bootstrap interval.
- Do the conclusions hold without 11 and 12 December, and with the HAC variance? If not, say so in the same paragraph.
- How large is the difference in practice, in EUR/MWh and in cost?

You may draw the conclusions that the pre-registered rule gives, and no others. H7, the other zones, the ensemble and the results per month are exploratory and must be called that. You may not generalise to other markets, years, prompts or language models.

## Day 365: the full year

The tests are repeated on delivery days 1 to 365. They are reported beside the primary analysis and do not replace it.

Questions for the note:

- Do the primary conclusions still hold? If the two disagree, report both. The conclusion of the primary analysis stands, and the disagreement is a finding.
- How did the models do in each season?
- What would you do differently, and which ideas deserve a new model version and a new registration?

Before this checkpoint, check whether the provider still offers the model behind `claude_v1`. It is promised until 28 September 2027 at the earliest. If it is withdrawn, the days after that are missing for Claude and H5 at day 365 covers only the days it was scored. It must not be replaced by a newer model under the same name.

## Switching off the draft label

`draft: true` in `report/settings.yaml` puts "Draft, not yet reviewed by the author" on the title page and beside the link on the dashboard. Set it to `false` when you have read the whole report and stand behind it, as was done on 25 December 2026. The labels on single notes are separate (step 4 above).
