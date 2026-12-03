# Backup trigger (prepared, not deployed)

A Cloudflare Worker that starts `forecast.yml` and `score.yml` through GitHub's `workflow_dispatch` API on its own cron schedule, in case GitHub's scheduler does not fire. Whether to deploy it is decided at STOP 2, from the probe data.

## What it does

| Cron (UTC) | Workflow | Runs after GitHub's own attempts at |
|---|---|---|
| `50 6,7,8 * * *` (06:50, 07:50, 08:50) | `forecast.yml` | 06:41, 07:53, 08:47 |
| `35 12,14,17,21 * * *` (12:35, 14:35, 17:35, 21:35) | `score.yml` | 12:29, 14:17, 17:43, 21:13 |

Every forecast dispatch is before the earliest gate closure (10:00 UTC in summer). Each call is `POST /repos/EmilDavidzzon/sweden-power-forecast/actions/workflows/<file>/dispatches` with `{"ref": "main", "inputs": {"dry_run": "false"}}`.

- **Harmless twice.** Both jobs are idempotent: if GitHub's scheduler already ran, the dispatched run finds nothing to do and commits nothing. The `pipeline` concurrency group keeps the two from pushing at once.
- **Off until launch.** The workflows run a live job only while the repository variable `SPF_LIVE` is `true`, whatever started them. Before launch, or after `SPF_LIVE` is set to `false`, a dispatched run is skipped.
- **Small.** Two cron triggers (the free plan allows five per account), seven calls a day, a few milliseconds of CPU each. Logs and traces are on; each dispatch logs one JSON line with the workflow and the HTTP status, never the token. A failed dispatch fails the invocation, which shows in the Worker's Cron Events.

One thing to decide before deploying: a forecast started by this Worker is a `workflow_dispatch` run, not a `schedule` run. If it ever produces the first forecasts, say whether that day counts as the first official delivery day (LAUNCH.md step 3 assumes the scheduled run).

## Free-plan check

- **Cron triggers:** 2 (`50 6,7,8 * * *` and `35 12,14,17,21 * * *`; a list of hours counts as one trigger). The free plan allows 5 per account, so check that other Workers on the account use at most 3.
- **CPU:** the free plan allows 10 ms per invocation; waiting for GitHub's reply does not count. The handler only builds one request.
- **Subrequests:** 1 per invocation; the free plan allows 50.

## Step by step: what Emil does

### A. Create the GitHub token (about 3 minutes)

1. Open <https://github.com/settings/personal-access-tokens/new> (Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token).
2. **Token name:** `spf-dispatch`. **Description:** `Cloudflare backup trigger: workflow_dispatch for forecast.yml and score.yml`.
3. **Resource owner:** `EmilDavidzzon`.
4. **Expiration:** Custom, `2027-12-02` (one year; the experiment runs at least until then). Add a calendar reminder for 2027-11-15 to replace it: when it expires, the backup stops without telling anyone.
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

  Before launch the run shows as skipped: the dispatch worked, and the `SPF_LIVE` gate stopped the live job, as intended. The Worker's Logs tab shows `{"message":"dispatch", ..., "status":204}` (or `200`). A `401` means the token is wrong or missing, `403` that it lacks Actions write, `404` that it is not scoped to this repository.

## Switching it off

`npx wrangler delete` from this folder, or set `"crons": []` in `wrangler.jsonc` and deploy again (commenting the crons out does not remove them). Revoking the token at GitHub also stops it.
