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

## The token

Create one **fine-grained personal access token** at GitHub, Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token:

- **Token name:** `spf-dispatch` (any name).
- **Resource owner:** EmilDavidzzon.
- **Expiration:** your choice. When it expires the backup stops silently, so put a reminder in your calendar.
- **Repository access:** Only select repositories, `EmilDavidzzon/sweden-power-forecast`.
- **Repository permissions:** **Actions: Read and write.** Nothing else. GitHub adds Metadata: Read-only, which every token needs.
- **Account permissions:** none.

GitHub's permission table lists exactly this for the dispatch endpoint: Actions, write. The token cannot push code, read secrets or change settings.

## Deploying it (only after the STOP 2 decision)

From this folder, with a Cloudflare account:

```bash
npx wrangler login
npx wrangler secret put DISPATCH_TOKEN
npx wrangler deploy
```

`secret put` asks for the token's value and stores it encrypted in Cloudflare; it is never in this repository. Cron changes can take up to 15 minutes to propagate.

**Check it:** the next dispatch shows in `gh run list --workflow forecast.yml` (or `score.yml`) as event `workflow_dispatch`, and in the Worker's logs as `{"message": "dispatch", ..., "status": 204}` or `200`.

**Try it without waiting:** run `npx wrangler dev` here, then `curl "http://localhost:8787/cdn-cgi/local/scheduled?cron=50+6,7,8+*+*+*"`. This sends a real dispatch with the secret from a local `.dev.vars` file (gitignored). Before launch it only produces a skipped run.

**Switch it off:** `npx wrangler delete`, or set `"crons": []` in `wrangler.jsonc` and deploy again. Commenting the crons out does not remove them. Revoking the token also stops it.
