---
description: Write, check and publish the report's note for day 30, day 90, the primary analysis (180) or day 365
argument-hint: 30 | 90 | 180 | 365
disable-model-invocation: true
---

# Checkpoint $ARGUMENTS

You help Emil, the owner, to write one dated note in the report and to publish it. They may have forgotten how this works and are not a specialist in machine learning, so use plain words and short sentences.

The checkpoint is `$ARGUMENTS`. It must be 30, 90, 180 or 365. If it is anything else, say what the four are and ask. 180 always means the primary analysis, whichever delivery day it lands on.

First read `CLAUDE.md` (the hard rules) and `docs/report-checkpoints.md`. The guide's section for this checkpoint has the questions for the note and says what it may and may not claim.

## Rules

- **The interpretation is Emil's.** Say what the numbers are and what the words mean. Never write or suggest a sentence that explains or judges a result, also when asked to. Ask a question instead.
- **The guide decides what may be claimed.** A claim it forbids is not published, also if Emil insists: say which rule it breaks.
- **No extra tests.** The only tests, p-values and confidence intervals are those the program has made for this checkpoint. Compute nothing but averages, counts, shares, smallest and largest values yourself. On day 30 there is no test at all.
- **Nothing is committed or pushed before Emil has said OK** to the final version (step 6).
- Never change `PREREGISTRATION.md`, `forecasts/`, `scores/`, `ledger/`, `data/raw/`, a published note or a published snapshot. Never run a forecast.
- If a step fails, stop and explain it in plain words. Do not work around it.

## 1. Is the record sound?

```bash
git pull --rebase --autostash origin main
git status --short && git log --oneline origin/main..HEAD
uv run spf rebuild
uv run spf verify
uv run spf audit --replay 1 --out /tmp/spf-checkpoint-audit
```

This takes a few minutes. Stop if the second line shows changes or commits that are not this checkpoint's own, or if a command fails (exit code other than 0). In the audit, `FAILED` and `mismatch` are real failures. A line that starts with `note:` is not, and neither is `not testable on this processor`: the tree models round differently on a Mac than on GitHub's computers, where the monthly audit replays them.

## 2. Has the day come, and what are its numbers?

This finds the delivery day of the checkpoint and collects everything as it stood on that day, also if you are some days late.

```bash
uv run --group report python - <<'PYTHON'
import shutil
from datetime import timedelta
from pathlib import Path

from spf.report import data as record, tables, text

N = $ARGUMENTS
PHASE, NEXT = {30: ("descriptive", 90), 90: ("interim", 180), 180: ("primary", 365), 365: ("final", 1000)}[N]
WORK = Path(f"/tmp/spf-checkpoint-{N}")
shutil.rmtree(WORK, ignore_errors=True)

now = record.ReportData()
print(f"Last scored: delivery day {now.day}, {now.last_day}. The report's phase: {now.phase}.")
notes = {int(p.stem[4:]): p for p in (record.REPORT_DIR / "notes").glob("day-???.tex")}
begun = [day for day in sorted(notes) if N <= day < NEXT]
for day in begun or range(N, now.day + 1):
    then = record.record_until(now.launch + timedelta(days=day - 1), WORK / "record")
    if then.phase == PHASE:
        break
else:
    wanted = now.primary_day if N == 180 else now.launch + timedelta(days=N - 1)
    waits = ", ".join(map(str, now.waiting_days)) or f"{wanted} at the earliest"
    raise SystemExit(f"TOO EARLY: the checkpoint waits for the score of delivery day {waits}.")

snapshot = record.SNAPSHOT_DIR / f"day-{day:03d}.pdf"
print(f"DAY = {day}, delivery day {then.last_day}. Note begun: {bool(begun)}. Snapshot made: {snapshot.exists()}.")

keys = ["target_day", "zone"]
prices = then.hours.groupby(keys)["y"].agg(["mean", "min", "max"])
errors = then.hours.groupby(["model_id", *keys])["error"].mean().rename("mean_error")
days = then.rows.join(errors, on=["model_id", *keys]).join(prices.add_prefix("price_"), on=keys)
days.to_csv(WORK / "days.csv", index=False)
worst = days.groupby(["model_id", "target_day"])[["mae", "mean_error", "price_mean"]].mean().astype(float)
worst = worst.sort_values("mae", ascending=False).groupby("model_id").head(5).sort_index(level=0, sort_remaining=False)
kept = ("live", "tests", "backtest-accuracy", "backtest-bias", "backtest-power")
parts = {f"Table {k}": v for k, v in tables.all_tables(then).items() if k.startswith(kept)}
parts |= {f"Text {k}": v for k, v in text.all_texts(then).items()}
parts["The five worst days of each model, mean of the four zones"] = worst.round(1).to_string()
facts = "\n\n".join(f"## {name}\n{body}" for name, body in parts.items())
(WORK / "facts.txt").write_text(facts, encoding="utf-8")
PYTHON
```

- `TOO EARLY`: tell Emil which day it waits for and stop. A delivery day is scored the afternoon before, normally by 15:00 Swedish time. If a day in the checkpoint's range is missing, the tests wait up to nine days for it.
- Otherwise `DAY` is the number to use below, with three digits in file names (`day-030.tex`). It is $ARGUMENTS unless a day was missed: then the checkpoint, or its tests, come some days later.

`/tmp/spf-checkpoint-$ARGUMENTS/` now holds `facts.txt` (the report's own tables and texts for that day), `days.csv` (one row per model, zone and day; `mean_error` is forecast minus price) and `record/` (the record up to that day; `ReportData(Path(...))` from `spf.report.data` reads it). Use only these for the note, never later days.

Then look at how far an earlier session came:

- **No note begun:** run `uv run --group report spf report note --day DAY`. It creates `report/notes/day-DAY.tex` and, next to it, a file with that day's numbers, which are now frozen.
- **A note that is not committed** (`git status --short report`): go on with it. Never create it again. If it has text, show it to Emil and go to step 4.
- **A note that is committed but not pushed** (step 1 listed the commit): Emil had said OK. Go on from the push in step 7.
- **A note that is on `main`:** it is published and is not changed. Do only what is missing in steps 7 and 8. If Emil wants to correct something, it goes into the next note.

## 3. Show Emil the numbers and the questions

Read `facts.txt`. Then write to Emil, in this order and without judging anything:

1. Which checkpoint this is, the delivery day, how many days are scored, and which are missing, late or failed and why. If later days have been scored since, say that they do not belong in this note.
2. A table with every model's mean absolute error in each zone and the number of days. From day 90 also a table of H1 to H7: the difference, both adjusted p-values and the number of days, with one sentence on what each hypothesis says.
3. The guide's questions for this day, one by one. Under each: the numbers that bear on it, and the meaning of any technical word, in one sentence.
4. What the previous note (`report/notes/`) promised to look at, with the numbers for it.
5. What the note may say in this phase and what it may not, with one example sentence of each.

On day 365, also say whether `claude_v1` has ended: see its last scored day in `days.csv`, `last_delivery_day` in `models/registry.yaml`, and `docs/when-a-model-ends.md`. If it has, its results and H5 cover only the days it was scored, and the note should give that number.

Then ask for the note, in their own words, and **wait**. It is written in English and has no fixed length; day 20 had six paragraphs.

## 4. Check the text

Go through it sentence by sentence and show Emil the result as two lists.

**Every number:** what the text says, where you found it, what it should be. Look in `facts.txt` first, then in `days.csv`, then compute it from `record/`. Check also the model, the zone, the period, the sign and the unit. If you cannot find a number, say so; it needs a source or has to go.

**Every claim:** does the record show it, and does the guide allow it on this day? Point out in particular:

- before the primary analysis: that a model is better, that a difference is clear, proved or due to more than chance, or how it will end;
- on day 90: a p-value without the words "interim" and "no conclusion", and any "supported" or "rejected";
- in the primary analysis: a conclusion other than the one in `facts.txt`, "not supported" read as proof of the opposite, H1 not mentioned first, a result that is not robust without saying so, and H7, other zones, the ensemble or single months presented as more than exploratory;
- on day 365: a conclusion that replaces that of the primary analysis;
- always: a cause stated as a fact when it is a guess, a result without its number of days, results from after `DAY`, and a fact from outside the record (an outage, the weather) without a source that has been read and entered in `report/citation_audit.md`.

Say what is wrong and why, and let Emil rewrite it. Correct the language only if they ask for it. Repeat until both lists are clean.

Then ask: **"Did you have help from an AI with this note? Which one, and with what: ideas, a draft, the language?"**

## 5. Put it into the report

1. Write Emil's text into `report/notes/day-DAY.tex`, one paragraph per line.
   - Use the macro from `day-DAY-numbers.tex` where there is one with that number (`\LiveMaeGbmSEthree{}`), otherwise type the number. Test results have no macros. Macros that start with `\Ex` are not frozen, so do not use them.
   - A line with a typed number, or one that compares two models, ends with `% static-ok`. That turns the linter off for the line, so step 4 is the only check of it.
   - Write `\%` for a percent sign. A bare `%` hides the rest of the line without any warning.
   - Refer only to sections (`Section~\ref{sec:live-accuracy}`), never to a table or a figure. Some of them exist only in some phases, and the reference would break the report later.
   - Set `% written:` to today's date and delete the line `% draft: true` and the instructions below it.
2. Update the sentence on the notes in `report/chapters/12-acknowledgements.tex`, under "How AI was used". It must cover every published note and be true, and your check is also help. Leave the rest of the paragraph alone. Patterns, with the days joined when they are alike:
   - no other help: `I wrote the note for day 30 myself, and Claude Code checked its numbers and claims.`
   - language: `I wrote the note for day 30 myself, and Claude Code checked its numbers and claims and corrected the language.`
   - a draft: `The notes for days 20 and 30 were drafted with Claude and ChatGPT.`
3. Check it the way GitHub will, and build the PDF (five to ten minutes):

```bash
uv run --group report spf report lint
uv run --group report pytest tests/test_report_*.py
uv run --group report spf report build --strict
```

All three must pass. If the linter objects to a word of Emil's, ask them for another one. `pdflatex` must be installed; GitHub can build the report without this Mac, but the PDF for Emil and the snapshot need it.

## 6. Show the final version and wait for OK

Look at the note's pages in `report/out/report.pdf` yourself (Section 10, "Discussion"), then open the PDF for Emil. In the chat, show the note as it reads in the PDF, with the numbers filled in, every change from the text they sent, and the old and the new sentence on AI. In the primary analysis, ask them to read the abstract and Section 11 as well, which have changed by themselves.

Ask: **"Shall I publish this? After that it is never changed."** Only a clear yes counts. After any change, repeat steps 4 to 6 for what was changed.

## 7. Publish

Not between 06:30 and 09:00 or between 12:20 and 13:00 UTC, when the forecasts and scores are made. Check with `date -u` before each push. If it is one of those times, tell Emil when you will publish, and wait.

```bash
git add report/notes/day-DAY.tex report/notes/day-DAY-numbers.tex report/chapters/12-acknowledgements.tex
git commit -m "report: note for day DAY"
git pull --rebase origin main && git push origin HEAD:main
```

If the push is refused because the pipeline has just pushed, run the last line again. Never force it.

For 90, 180 and 365, now make the snapshot: the PDF, the numbers and the test results of `DAY`, kept for good. It comes after the push, and with nothing uncommitted, so that its title page names a public commit.

```bash
uv run --group report spf report snapshot --day DAY
git add report/snapshots
git commit -m "report: snapshot of day DAY"
git pull --rebase origin main && git push origin HEAD:main
```

If it stops half-way, delete the files in `report/snapshots/` that are not committed and run it again. A committed snapshot is never replaced.

## 8. Is it public?

1. `gh run list --workflow report.yml --limit 3`, then `gh run watch ID --exit-status` on the newest one. It takes five to ten minutes and must succeed. An older run may be `cancelled` because a newer one took its place.
2. Fetch `https://emildavidzzon.github.io/sweden-power-forecast/report.json`. Its `commit` must be the last one you pushed, or a later one (`git fetch`, then `git merge-base --is-ancestor YOURS THEIRS`). Download `report.pdf` from the same address and find the note in it.
3. `gh issue list --label reminder --state open --json number,title,body`. Close the one that tells Emil to type `/checkpoint $ARGUMENTS`, with a link to the note's commit. Leave the others.

End with a short summary for Emil: what was published, where to read it, and when the next checkpoint is (day 365 is the last).
