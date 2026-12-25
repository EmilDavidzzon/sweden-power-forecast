# Checkpoints for the report

The numbers, tables and figures of the report update themselves after every scored day. The interpretation does not. This guide says what to do on days 30, 90, 180 and 365.

**The short way:** open Claude Code in this repository and type `/checkpoint 30`, `/checkpoint 90`, `/checkpoint 180` (the primary analysis, whichever day it lands on) or `/checkpoint 365`. It does everything below except the thinking: it shows you the numbers and the questions, waits for your text, checks it, and publishes it when you say OK. If you stop half-way, type the same thing again another day.

| Checkpoint | Delivery day | Scored at the earliest | Phase of the report |
|---|---|---|---|
| Day 30 | 3 January 2027 | 2 January 2027 | descriptive |
| Day 90 | 4 March 2027 | 3 March 2027 | interim |
| Primary | the 180th day on which `gbm_v1` and `naive_sd` are both scored in SE3, 2 June 2027 if no day is missed | the day before | primary |
| Day 365 | 4 December 2027 | the day before | final |

**Too early.** The commands refuse and write nothing. A delivery day is scored the afternoon before.

**Some days late.** That is fine. Use the checkpoint's own day: day 30 written on day 34 is still `--day 30`. The numbers are those of day 30, later days do not enter, and what you may say follows from the checkpoint, not from today.

**A day was missed.** The primary analysis moves one day for each missed day. Days 30, 90 and 365 do not, because they count delivery days, with two exceptions. If the checkpoint's own day has no score, use the next day that has one. If a day inside the range is missing, the tests wait for it as long as it may still be scored, up to nine days, and the report stays in the phase before. The day to use is then the first one on which the report shows the checkpoint. `/checkpoint` finds the right day by itself.

## The same every time

1. `git pull`, then `uv run spf rebuild`, `uv run spf verify` and `uv run spf audit --replay 1 --out /tmp/spf-checkpoint-audit`. Stop if one of them fails. "Not testable on this processor" is a note and not a failure: a Mac rounds differently from GitHub's computers.
2. `uv run --group report spf report note --day N` creates `report/notes/day-NNN.tex` and a file with the numbers of that day. The numbers are frozen: the note will always show what you saw. The command never replaces a note.
3. Write the note in your own words. Use the macros from the numbers file (`\LiveMaeGbmSEthree` and so on). A line with a typed number, or one that compares two models, needs `% static-ok` at the end, and it is your job to check it. Refer to sections only, not to tables or figures: some of them exist only in some phases, and the note is not changed later.
4. When the note is yours, remove the line `% draft: true` and set `% written:` to today's date.
5. Update the sentence on the notes in `report/chapters/12-acknowledgements.tex`, so that it says truthfully what an AI helped with.
6. `uv run --group report spf report lint`, `uv run --group report pytest tests/test_report_*.py` and `uv run --group report spf report build --strict`, then read the PDF in `report/out/`.
7. Commit and push to `main`, but not between 06:30 and 09:00 or between 12:20 and 13:00 UTC. The report is built and published by itself.
8. On days 90, 180 and 365 also run `uv run --group report spf report snapshot --day N`, commit and push again. It stores the PDF, the numbers and the test results of that day in `report/snapshots/`, and refuses to replace an older snapshot. It comes after the first push so that the title page names a public commit.
9. Check that the workflow "Report" is green and that the public PDF has the note, then close the reminder on GitHub.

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

Before this checkpoint, check whether the provider still offers the model behind `claude_v1`. It is promised until 28 September 2027 at the earliest. If it is withdrawn, the days after that are missing for Claude and H5 at day 365 covers only the days it was scored. It must not be replaced by a newer model under the same name. What to do is in [when-a-model-ends.md](when-a-model-ends.md).

## Switching off the draft label

`draft: true` in `report/settings.yaml` puts "Draft, not yet reviewed by the author" on the title page and beside the link on the dashboard. Set it to `false` when you have read the whole report and stand behind it, as was done on 25 December 2026. The labels on single notes are separate (step 4 above).
