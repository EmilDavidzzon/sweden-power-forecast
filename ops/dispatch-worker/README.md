# The Worker that starts the jobs (deployed 2026-12-03)

A Cloudflare Worker that starts `forecast.yml` and `score.yml` through GitHub's `workflow_dispatch` API on its own cron schedule. GitHub's scheduler fired no run at all in the repository's first day (0 of 36 probe slots on 2026-12-03), so at STOP 2 this became the primary scheduler, with GitHub's own cron kept as a second, independent trigger. GitHub does start its runs now, but 3 to 22 hours late (4 to 25 December 2026). Since 2026-12-25 its schedule therefore starts the forecast job every hour, so that some of the late runs still arrive between 06:30 UTC and gate closure if this Worker stops.

## What it does

| Cron (UTC) | Workflow | GitHub's own attempts |
|---|---|---|
| `50 6,7,8 * * *` (06:50, 07:50, 08:50) | `forecast.yml` | every hour at :37 |
| `35 12,14,17,21 * * *` (12:35, 14:35, 17:35, 21:35) | `score.yml` | 12:30, 14:18, 17:44, 21:14 |

Every forecast dispatch is before the earliest gate closure (10:00 UTC in summer). Each call is `POST /repos/EmilDavidzzon/sweden-power-forecast/actions/workflows/<file>/dispatches` with `{"ref": "main", "inputs": {"dry_run": "false", "source": "cf-cron", "slot": "<scheduled time, UTC>"}}`. Every forecast file records what started its run (`trigger`: event, actor, source, slot).

- **Harmless twice.** First write wins: a model that already has a forecast for the day is never run again, so if GitHub's scheduler already ran, the dispatched run finds nothing to do and commits nothing. The `pipeline` concurrency group runs the two one after the other (`queue: max`: a new run never cancels one that waits), and each checks out the tip of `main`, so the second sees what the first pushed.
- **Validity does not depend on the trigger.** The official forecast is the first on-time one per model and day, whether GitHub's schedule, this Worker or a person started the run.
- **Off until launch.** The workflows run a live job only while the repository variable `SPF_LIVE` is `true`, whatever started them. Before launch, or after `SPF_LIVE` is set to `false`, a dispatched run is skipped.
- **Small.** Two cron triggers (the free plan allows five per account), seven calls a day, a few milliseconds of CPU each. Logs and traces are on; each dispatch logs one JSON line with the workflow and the HTTP status, never the token. A failed dispatch fails the invocation, which shows in the Worker's Cron Events.

## Free-plan check

- **Cron triggers:** 2 (`50 6,7,8 * * *` and `35 12,14,17,21 * * *`; a list of hours counts as one trigger). The free plan allows 5 per account, so check that other Workers on the account use at most 3.
- **CPU:** the free plan allows 10 ms per invocation; waiting for GitHub's reply does not count. The handler only builds one request.
- **Subrequests:** 1 per invocation; the free plan allows 50.

## Step by step: what Emil does

### A. Create the GitHub token (about 3 minutes)

1. Open <https://github.com/settings/personal-access-tokens/new> (Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token).
2. **Token name:** `spf-dispatch`. **Description:** `Cloudflare backup trigger: workflow_dispatch for forecast.yml and score.yml`.
3. **Resource owner:** `EmilDavidzzon`.
4. **Expiration:** Custom, `2027-12-02` (one year). The experiment needs the trigger until 2027-12-04, so the token must be replaced before it expires: see [Renewing the token](#renewing-the-token). `spf health` opens a reminder issue from 2027-11-01.
5. **Repository access:** Only select repositories, then pick `EmilDavidzzon/sweden-power-forecast`.
6. **Permissions, Repository permissions:** set **Actions** to **Read and write**. Leave every other permission at No access. GitHub adds **Metadata: Read-only** by itself; it is required. **Account permissions:** none.
7. **Generate token.** GitHub shows it once: keep the page open until step B6, and paste it nowhere else.

### B. Set up the Worker on Cloudflare (about 10 minutes)

1. Sign up for a free Cloudflare account at <https://dash.cloudflare.com/sign-up> if you do not have one, and verify the e-mail address.
2. If the account already has Workers: Workers & Pages, open each one, Settings, Triggers, and count the cron triggers. This Worker needs 2 of the 5 free ones.
3. In a terminal, from the repository:

   ```bash
   cd ops/dispatch-worker
   ```

4. Log in; a browser window asks you to allow Wrangler:

   ```bash
   npx wrangler login
   ```

5. Deploy. The output should list both schedules. Until step 6, a trigger that fires only logs a 401 and does nothing:

   ```bash
   npx wrangler deploy
   ```

6. Store the token. Paste it at the prompt; it is stored encrypted on Cloudflare and never in the repository:

   ```bash
   npx wrangler secret put DISPATCH_TOKEN
   ```

7. Close the GitHub page with the token.

### C. Check it worked

- Cloudflare dashboard, Workers & Pages, `spf-dispatch`, Settings, Triggers: two cron triggers.
- After the next trigger time (forecast 06:50, 07:50, 08:50 UTC; score 12:35, 14:35, 17:35, 21:35 UTC), on GitHub:

  ```bash
  gh run list --workflow score.yml --event workflow_dispatch --limit 3
  ```

  Before launch the run shows as skipped: the dispatch worked, and the `SPF_LIVE` gate stopped the live job, as intended. The Worker's Logs tab shows `{"message":"dispatch","workflow":"score.yml","slot":"...","status":204}` (or `200`). A `401` means the token is wrong or missing, `403` that it lacks Actions write, `404` that it is not scoped to this repository.

## Renewing the token

The token expires on 2027-12-02, two days before day 365. After that the forecasts depend on GitHub's own schedule, which starts runs many hours late: the monthly audit says on how many mornings one came in time. Renew it in November 2027, in about 5 minutes. Start after 09:00 UTC, so that the score run at 12:35 UTC shows whether it works before the next morning's forecast.

1. Create a new token exactly as in part A, but name it `spf-dispatch-2` and set the expiration to `2027-12-31`. The old token keeps working meanwhile.
2. Store it. This replaces the old one at once; nothing needs to be deployed:

   ```bash
   cd ops/dispatch-worker
   npx wrangler login
   npx wrangler secret put DISPATCH_TOKEN
   ```

3. After the next trigger time, check that a run started at that minute:

   ```bash
   gh run list --workflow score.yml --event workflow_dispatch --limit 3
   ```

   If none did, the Worker's Logs tab shows why (part C). Repeat steps 1 and 2 with another new token.
4. Delete the old token `spf-dispatch` at <https://github.com/settings/personal-access-tokens> and close the reminder issue.

## Switching it off

`npx wrangler delete` from this folder, or set `"crons": []` in `wrangler.jsonc` and deploy again (commenting the crons out does not remove them). Revoking the token at GitHub also stops it.

## If GitHub's schedule misses mornings

GitHub's hourly runs of `forecast.yml` are the backup for this Worker. The monthly audit (`audit.yml`) counts the mornings on which one of them started between 06:30 UTC and gate closure, over the last 31 mornings. If more than one in five had none, it opens the issue "Backup: GitHub's schedule misses the morning forecast". Nothing is lost while this Worker runs, but then it runs without a backup.

1. Is the workflow still on? `Forecast` must be `active`. If it is not: `gh workflow enable forecast.yml`.

   ```bash
   gh workflow list --all
   ```

2. When do the runs start?

   ```bash
   gh run list --workflow forecast.yml --event schedule --limit 48
   ```

   Runs every hour or so, but none in the morning: GitHub is later than before, and there is nothing to repair here. No runs at all: change the minute in `forecast.yml` and `config/settings.yaml` and push, which makes GitHub read the schedule again.

The issue closes itself at the next audit that passes. To check at once, start the audit by hand: `gh workflow run audit.yml -f replay=1`.
