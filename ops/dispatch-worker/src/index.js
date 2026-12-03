/**
 * Backup trigger for Sweden Power Forecast: starts forecast.yml and score.yml
 * through GitHub's workflow_dispatch API on Cloudflare Cron Triggers, in case
 * GitHub's own scheduler does not fire. Prepared, not deployed: see README.md.
 *
 * The jobs are idempotent and first write wins, so a run that GitHub's
 * scheduler also started is harmless. Each dispatch passes source "cf-cron"
 * and its scheduled slot, which the forecast files record. Live runs only
 * happen while the repository variable SPF_LIVE is "true": the workflows
 * check it, not this Worker.
 *
 * Secret: DISPATCH_TOKEN, a fine-grained GitHub token for this one repository
 * with "Actions: Read and write" only. It is never logged.
 */

// Cron expression (UTC, exactly as in wrangler.jsonc) -> workflow file.
export const SCHEDULE = {
  "50 6,7,8 * * *": "forecast.yml", // GitHub's own attempts: 06:42, 07:54, 08:48
  "35 12,14,17,21 * * *": "score.yml", // GitHub's own attempts: 12:30, 14:18, 17:44, 21:14
};

export default {
  /**
   * @param {ScheduledController} controller
   * @param {{ REPOSITORY: string, DISPATCH_TOKEN: string }} env
   */
  async scheduled(controller, env) {
    const workflow = SCHEDULE[controller.cron];
    if (!workflow) {
      console.error(JSON.stringify({ message: "unknown cron", cron: controller.cron }));
      return;
    }
    const url = `https://api.github.com/repos/${env.REPOSITORY}/actions/workflows/${workflow}/dispatches`;
    const slot = new Date(controller.scheduledTime).toISOString().replace(/\.\d{3}Z$/, "Z");
    const response = await fetch(url, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${env.DISPATCH_TOKEN}`,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "sweden-power-forecast-dispatch",
      },
      // dry_run is a boolean input that defaults to true for manual runs
      body: JSON.stringify({ ref: "main", inputs: { dry_run: "false", source: "cf-cron", slot } }),
    });
    const record = { message: "dispatch", workflow, slot, status: response.status };
    if (!response.ok) {
      record.error = (await response.text()).slice(0, 500); // GitHub's short JSON error
      console.error(JSON.stringify(record));
      throw new Error(`dispatch of ${workflow} failed with HTTP ${response.status}`);
    }
    console.log(JSON.stringify(record));
  },
};
