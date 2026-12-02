/**
 * Backup trigger for Sweden Power Forecast: starts forecast.yml and score.yml
 * through GitHub's workflow_dispatch API on Cloudflare Cron Triggers, in case
 * GitHub's own scheduler does not fire. Prepared, not deployed: see README.md.
 *
 * The jobs are idempotent, so a run that GitHub's scheduler also started is
 * harmless. Live runs only happen while the repository variable SPF_LIVE is
 * "true": the workflows check it, not this Worker.
 *
 * Secret: DISPATCH_TOKEN, a fine-grained GitHub token for this one repository
 * with "Actions: Read and write" only. It is never logged.
 */

// Cron expression (UTC, exactly as in wrangler.jsonc) -> workflow file.
export const SCHEDULE = {
  "50 6,7,8 * * *": "forecast.yml", // after GitHub's 06:41, 07:53 and 08:47 attempts
  "35 12,14,17,21 * * *": "score.yml", // after GitHub's 12:29, 14:17, 17:43 and 21:13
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
    const response = await fetch(url, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${env.DISPATCH_TOKEN}`,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "sweden-power-forecast-dispatch",
      },
      // dry_run is a boolean input that defaults to true for manual runs
      body: JSON.stringify({ ref: "main", inputs: { dry_run: "false" } }),
    });
    const record = { message: "dispatch", workflow, cron: controller.cron, status: response.status };
    if (!response.ok) {
      record.error = (await response.text()).slice(0, 500); // GitHub's short JSON error
      console.error(JSON.stringify(record));
      throw new Error(`dispatch of ${workflow} failed with HTTP ${response.status}`);
    }
    console.log(JSON.stringify(record));
  },
};
