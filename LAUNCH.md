# Launch runbook

> **This is how the launch on 4 December 2026 was done.** Since 25 December 2026 GitHub's own schedule starts the forecast job every hour instead of at 06:42, 07:54 and 08:48 UTC; see [METHODOLOGY.md](METHODOLOGY.md), section 2.

Launch day, step by step: SPEC.md build step 14. Run the commands from the repository root, in order. After each step, check the result before going on. If a check fails, stop and use [If something goes wrong](#if-something-goes-wrong).

## Progress

Launch plan: E = 2026-12-03, D0 = 2026-12-04, T0 = 2026-12-05 (first official delivery day).

- [x] 0. Before launch day: run 2026-12-03.
- [x] 1. Evening E (2026-12-03, after 12:00 UTC): flip the switch
- [x] 2. Morning D0 (2026-12-04): check the first forecasts
- [x] 3. Morning D0, before 12:30 UTC: record the first official delivery day
- [ ] 4. Afternoon D0: check the first score
- [ ] 5. The next mornings

## Names used below

- **T0**: the planned first official delivery day.
- **D0 = T0 - 1**: launch morning. The first morning run on D0 (GitHub's schedule at 06:42 UTC or the backup trigger at 06:50) makes the first forecasts, for T0.
- **E = D0 - 1**: the evening before, when the switch is flipped.

Example: T0 = 2026-12-10, D0 = 2026-12-09, E = 2026-12-08. Replace `T0` in the commands with the real date.

## What happens, and when

| When (UTC) | What | Who |
|---|---|---|
| E, afternoon or evening | Launch commit (models effective from T0), tag `v1.0.0`, `SPF_LIVE=true` | you |
| E, 17:35 / 17:44 and 21:35 / 21:14 | First live scoring runs. Nothing to score; they write an empty `scores/summary.json`, the README leaderboard turns to "No scored days yet." and the dashboard leaves the placeholder. | bot |
| D0, 06:42 / 06:50 (then 07:54 / 07:50, 08:48 / 08:50) | First live forecasts, for T0 | bot |
| D0, before 12:30 | Record the first official delivery day | you |
| D0, 12:30 / 12:35 (then 14:18 / 14:35, 17:44 / 17:35, 21:14 / 21:35) | T0 scored: its prices are published around 12:00 UTC on D0 | bot |
| T0, 06:42 / 06:50 | Second day: forecasts for T0 + 1 | bot |

Times are GitHub's own schedule / the backup trigger (`ops/dispatch-worker/`). Both start the same idempotent jobs; whichever runs first writes the forecasts, and the other finds nothing left to do. GitHub often starts scheduled runs 5 to 20 minutes late, and in the repository's first day it started none at all.

## 0. Before launch day

**Status: done 2026-12-03** (run by Emil).

All of these must be true. Each was a checkpoint; this is the final check.

- STOP 2 approved: `data/raw/` and `data/COVERAGE.md` committed, `.github/workflows/probe.yml` removed.
- Backup trigger deployed (`ops/dispatch-worker/README.md`, steps A to C): its dispatches show as skipped `workflow_dispatch` runs while `SPF_LIVE` is off.
- STOP 3 approved: backtest report committed; the conformal calibration decision made and, if adopted, in the frozen GBM configs and registry hashes.
- STOP 4 done: `PREREGISTRATION.md`, drafted with Claude and reviewed and approved by Emil, committed to `main`, with no TODO left except the two launch fill-ins (registered commit, first official delivery day). README TODOs for STOP 2 to STOP 4 filled in.

Then check the repository and GitHub settings:

```bash
git switch main && git pull --ff-only && git status --short
```

Expect no output from `git status --short` except untracked local files you know about.

```bash
uv sync --locked && uv run ruff check . && uv run ruff format --check . && uv run pytest -q && uv run spf verify
```

Expect all tests passing and `verify: ok`.

```bash
gh secret list && gh variable list
```

Expect `ANTHROPIC_API_KEY` and `ENTSOE_API_TOKEN` among the secrets, `CLAUDE_MAX_MONTHLY_USD 15` among the variables, and no `SPF_LIVE` (or `SPF_LIVE false`).

```bash
gh api repos/EmilDavidzzon/sweden-power-forecast/actions/permissions/workflow --jq .default_workflow_permissions
gh api repos/EmilDavidzzon/sweden-power-forecast/pages --jq .build_type
gh api repos/EmilDavidzzon/sweden-power-forecast/rules/branches/main --jq '[.[].type] | sort'
gh workflow list --all
```

Expect `write`, `workflow`, `["deletion","non_fast_forward"]`, and Forecast, Score, Site, Keepalive and CI listed as `active`, with no Probe.

Finally, a dry run of both jobs on GitHub with the free models (a Claude dry run costs real money and counts against the monthly cap: only with Emil's go-ahead):

```bash
gh workflow run forecast.yml -f dry_run=true -f models=naive_d7,naive_sd,lear_v1,gbm_v1,gbm_adaptive_v1,ensemble_v1
gh run watch "$(gh run list --workflow forecast.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

Expect a green run whose log ends with `forecast: <tomorrow> (6/6 models)`.

```bash
gh workflow run score.yml -f dry_run=true
gh run watch "$(gh run list --workflow score.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

Expect a green run. Neither commits anything (only a Claude call would add a line to `logs/claude_spend.jsonl`).

## 1. Evening E: flip the switch

Do this after the day's prices are out (after about 12:00 UTC) and before 06:42 UTC on D0.

**1b. Make every active model effective from T0.** The disabled external feed has a different comment and is left alone.

```bash
sed -i '' 's/effective_from: null  # set at launch (build step 14)/effective_from: T0/' models/registry.yaml
grep -n "effective_from:" models/registry.yaml
```

Expect seven lines with `effective_from: T0` and one (`external_unagi`) still `null`. (`sed -i ''` is the macOS form; on Linux use `sed -i`.)

**1c. Fill in the launch date** in `CHANGELOG.md` (the v1.0.0 date: E) and the README status line ("Launching with delivery day T0"). Leave the first official delivery day open: it is only known after D0's run.

**1d. Check, commit and push.**

```bash
uv run pytest -q && uv run spf verify
git add models/registry.yaml CHANGELOG.md README.md
git commit -m "launch: v1.0.0, every active model effective from T0"
git push origin main
```

Expect the push to succeed and CI to go green:

```bash
gh run watch "$(gh run list --workflow ci.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

**1e. Tag the release.**

```bash
git tag -a v1.0.0 -m "Sweden Power Forecast v1.0.0: launch, first delivery day T0"
git push origin v1.0.0
```

**1f. Turn on the schedules.** From now on GitHub's schedule and the backup trigger both start live runs.

```bash
gh variable set SPF_LIVE --body true && gh variable list
```

Expect `SPF_LIVE true`.

**1g. Optional: deploy the dashboard now** instead of waiting for the evening scoring run.

```bash
gh workflow run site.yml
```

Expect the dashboard to leave the "Launching soon" placeholder, show "On track" and "Day 1 is delivery day T0", and "No forecasts yet".

Do **not** start a live forecast run by hand on evening E, or on any afternoon or evening. Its target would be tomorrow, whose gate closure has already passed: it would write late forecasts that can never be deleted, and they would stay in the record for good.

## 2. Morning D0: the first forecasts

The first attempts start at 06:42 UTC (GitHub) and 06:50 (backup trigger). Later attempts only run models that have no file for T0 yet: a model that failed or lacked an input on an earlier attempt is retried, and only the last attempt (from 08:45 UTC) writes a file with a failure status.

```bash
gh run list --workflow forecast.yml --limit 6
```

Expect a run with event `schedule` or `workflow_dispatch` (the backup trigger) and status `completed success`; a second run that found nothing to do is fine. Then pull and check what was committed:

```bash
git pull --ff-only
ls forecasts/T0/
for f in forecasts/T0/*.json; do jq -r '[.model_id, .status, .on_time, .issued_at_utc, .inputs.weather_source, .trigger.event, .trigger.source // "-"] | @tsv' "$f"; done
```

Expect seven model files plus `inputs.parquet`. Every file `on_time` `true` with an issue time before gate closure (11:00 UTC in winter). Every status `ok`; any other status is a finding (see below). The weather source should be `single_run`. The trigger columns show which run wrote each file (`schedule`, or `workflow_dispatch` with `cf-cron` for the backup trigger); either counts. A model that a later attempt filled has a later issue time; `logs/runs/` lists what the earlier attempt left to retry.

```bash
uv run spf verify && tail -n 7 ledger/forecasts.csv && jq '{model, cost_usd}' logs/claude/T0.json
```

Expect `verify: ok`, seven ledger rows for T0, and the Claude call's cost (a few US cents). The dashboard should now show tomorrow's forecasts.

After 09:15 UTC:

```bash
uv run spf health && gh issue list --label pipeline-health
```

Expect `health: ok` and no open issue.

## 3. Morning D0: record the first official delivery day

The first official delivery day is the first T with official forecasts: the first on-time forecast per model and T, whatever triggered the run. If step 2 passed, it is T0. This is the one fill-in allowed after the pre-registration is committed, and it must land before the first scored day (before 12:30 UTC on D0).

1. In `PREREGISTRATION.md`: replace the "Registered" TODO with the date and short SHA of the commit that added its final version (`git log --format='%h %ad' --date=short -1 -- PREREGISTRATION.md` shows the latest one), and the "First official delivery day" TODO with T0. Remove the comments that are TODOs; keep everything else unchanged.
2. In `CHANGELOG.md`: fill in the first official delivery day and the launch commit SHA.
3. Commit and push. The bot may have pushed since your last pull:

```bash
git add PREREGISTRATION.md CHANGELOG.md
git commit -m "docs: first official delivery day T0"
git pull --rebase origin main && git push origin main
```

## 4. Afternoon D0: the first score

```bash
gh run list --workflow score.yml --limit 3
git pull --ff-only && ls scores/daily/ && jq '.models | map_values(.scored)' scores/daily/T0.json
```

Expect `scores/daily/T0.json` with every model `true`. If T0's prices were not yet out at the first scoring run, a later one scores it. Then check the README leaderboard (n = 1 day per model, "Interim" in the heading) and the dashboard.

## 5. The next mornings

- T0, from 06:42 UTC: forecasts for T0 + 1, same checks as step 2. Repeat for a few days.
- After a week: `missed_days` in the dashboard's `data/status.json` is empty, no health issue was opened.
- The first monthly report appears in `reports/monthly/` after the first full month.

## If something goes wrong

**Never**, whatever happens: edit or delete a file under `forecasts/`, force push or rewrite history (the ruleset refuses anyway), backfill a missed day, present a late forecast as on time, or change a frozen config in place. A missed day stays missing; that is part of the record.

| Symptom | What to do |
|---|---|
| No forecast run by 07:30 UTC | Wait: the 07:50 / 07:54 and 08:48 / 08:50 attempts follow, and GitHub cron is often late. Check `gh variable list` (`SPF_LIVE true`), `gh workflow list --all` (Forecast `active`) and the Worker's Logs tab on Cloudflare (status 204). If nothing has run by 09:00 UTC, start it by hand: `gh workflow run forecast.yml -f dry_run=false`. A run started by hand counts like any other if its forecasts are issued before gate closure (11:00 UTC in winter, 10:00 in summer). Never start one after gate closure: its forecasts would be late for good. If T0 got no forecasts on time, record T0 + 1 as the first official delivery day in step 3. |
| A run failed before the Forecast step (checkout, install) | Usually transient. The next attempt retries automatically. `gh run view <run id> --log-failed` shows why. |
| The Forecast step failed for the whole job | A pipeline bug, since each model runs in isolation. Read `gh run view <run id> --log-failed`. A fix that does not touch any model's recipe (config, model code, features, prompt) can be pushed before the next attempt. A fix that does touch a recipe means a new version under the change rules, so the affected model stays missing for now. |
| "Commit, verify and push" failed | `spf verify` printed the problem in the log. Do not work around it. That run's forecasts are lost (the runner is gone), and the next attempt makes them again if gate closure has not passed. If verify keeps failing, stop and investigate before the next morning. |
| A model is missing after an early attempt | Expected if it failed or lacked an input: the early attempt only logs it (`logs/runs/`, field `deferred`) and the next attempt retries it. Nothing to do. |
| A model has status `missing_source` | An input was still missing at the last attempt (for example the weather run was late, or a price day failed validation). The reason is in the file's `error` field and in `logs/runs/`. That model's T0 stays missing. Check the inputs before the next morning. |
| A model has status `failed` | It failed on every attempt up to the last one, so it is probably a bug, not a blip. Its T0 stays failed. Fixing model code changes its recipe: that is a new version (for example `lear_v2`) under the change budget, announced in `CHANGELOG.md`. |
| `claude_v1` is `skipped_no_key` or `skipped_budget` | Check `gh secret list` (`ANTHROPIC_API_KEY`) and `gh variable list` (`CLAUDE_MAX_MONTHLY_USD 15`), and `logs/claude_spend.jsonl` for this month's spend. |
| A forecast file has `on_time: false` | It was issued after gate closure: stored, never scored. Find out why the run was late. |
| The dashboard did not update | `gh workflow run site.yml`. Deployment does not affect the record. |
| A `pipeline-health` issue opened | GitHub e-mails it to the watchers. Read it: it names each model without an `ok`, on-time forecast, with its status and error, or the missing price. If Claude's error says that the credit balance is too low, add credit in the Claude Console. A failed forecast stays failed, so leave the issue open: it closes itself once the next day's forecasts are fine, and gets a comment only if the problems change. |
| Abort before any live forecast exists | `gh variable set SPF_LIVE --body false`. Every live run stops, scheduled, by hand or from the backup trigger. Once a live forecast is committed, it stays. |
