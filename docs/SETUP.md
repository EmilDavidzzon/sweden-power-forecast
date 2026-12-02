# Setup checklist: Sweden Power Forecast

Things only you can do (accounts, keys, settings). About 30 minutes of your time, plus waiting for ENTSO-E.
Do step 1 today, because approval can take a few working days. Nothing else is blocked by it.

---

## 1. Request ENTSO-E API access (today)

The pipeline runs without it, but it gives you price history, a daily cross-check of the truth, and a backup source.

1. Register at https://transparency.entsoe.eu/ and verify your email.
2. Send an email to **transparency@entsoe.eu**
   - Subject: `RESTful API access`
   - Body: the email address you registered with.
3. Wait for the confirmation email (up to about 3 working days).
4. Log in, go to **My Account**, and generate a security token. Save it somewhere safe.

## 2. Anthropic API key for the Claude forecaster

1. In the Claude Console (the same place as your Emil.ai key), create a **new** key called `sweden-power-forecast`. Keep it separate from Emil.ai so you can see and cap its cost.
2. Set a monthly spend limit, for example USD 10. Expected cost is roughly USD 1 to 5 per month (one Sonnet 5.5 call per day).

## 3. Local tools

Check that you have these installed:

- `git`
- GitHub CLI: `gh auth login`
- Python 3.12
- `uv` (https://docs.astral.sh/uv/)
- Claude Code

## 4. Create the repo

```bash
gh repo create EmilDavidzzon/sweden-power-forecast --public --clone
cd sweden-power-forecast
```

Copy `SPEC.md` into this folder. It gets committed too, as a record of the design before launch.

Create a local `.env` file (Claude Code will add it to `.gitignore`; double-check that it does):

```
ANTHROPIC_API_KEY=sk-ant-...
ENTSOE_API_TOKEN=            # fill in when ENTSO-E approves you
CLAUDE_MAX_MONTHLY_USD=10
```

## 5. GitHub repo settings

On github.com, in the repo:

1. **Settings > Secrets and variables > Actions > New repository secret**
   - `ANTHROPIC_API_KEY`
   - `ENTSOE_API_TOKEN` (add later when you have it)
2. **Settings > Actions > General > Workflow permissions**: choose "Read and write permissions".
3. **Settings > Pages > Build and deployment > Source**: choose "GitHub Actions".
4. **Notifications**: click **Watch** on the repo, then **Custom**, and tick **Issues**. The pipeline opens an issue when something breaks, and this is how you'll hear about it. Also check that failed-workflow emails are on under your GitHub notification settings (Actions).

## 6. Start Claude Code

In the repo folder, start Claude Code, switch to plan mode, and paste this:

```
Read SPEC.md in full before you write any code. Then build the project it describes,
following the build order in Section 16.

Rules:
- Section 2 (Hard rules) is non-negotiable. If anything conflicts with it, stop and tell me.
- Stop at every checkpoint marked STOP, show me what it asks for, and wait for my go-ahead.
- Before writing any parser, call the live API and inspect the real response. Items marked
  VERIFY are unconfirmed. If reality differs from the spec, follow reality and tell me.
  Never invent fields, values or data.
- My API keys are in .env. Never print them, never commit them.
- Keep the code simple and readable; recruiters will read it.

Start by showing me your plan.
```

## 7. Your part during the build

- **STOP 1 to 3**: read what Claude Code shows you. If the backtest looks too good, assume a bug before you assume genius.
- **STOP 4**: write the hypotheses in `PREREGISTRATION.md` yourself. Especially H5 (does Claude lose to the GBM?): make your own call. This is your experiment, and the pre-registration only means something if the predictions are yours and were made before the data.
- **STOP 5**: open the dashboard on your phone and laptop and check the first forecast commit.

## 8. After launch

- Add the project to your portfolio site with the snippet Claude Code prints at the end (in `index.html`, Projects section).
- Never touch `forecasts/`. If something breaks, fix the pipeline. Missed days stay missed; that honesty is part of the point.
- When you want to improve a model: create a new version (for example `gbm_v2`), announce it in `CHANGELOG.md`, and let it run next to v1. At most one new version per model family every 28 days.
- First real look at results: day 30. Primary result: day 180. Don't over-read the first two weeks.
