# When a model ends

For `claude_v1`, if Anthropic retires `claude-sonnet-5-5` (not before 28 September 2027). New forecasts stop; everything it has done stays. Easiest: open Claude Code here and write "claude_v1 ends, follow docs/when-a-model-ends.md".

1. **Find the retirement date** under "Model status" on [Anthropic's page](https://platform.claude.com/docs/en/about-claude/model-deprecations). They also send an email at least 60 days before. "Not sooner than" is not a date yet: do nothing until the model is listed as deprecated or retired.
2. **Set the last delivery day: the same date as the retirement.** A forecast is made the morning before its delivery day. If the model is retired on 28 September, the last safe call is on the morning of 27 September, and it forecasts 28 September. Run `git pull` and add one line to `models/registry.yaml`, under `claude_v1`, below `effective_from`. Leave `status: active`.

   ```yaml
       last_delivery_day: 2027-09-28
   ```

   *Already retired, and forecasts have failed?* Use the date in "Claude's note" on the dashboard, the last day with a forecast. The failed days stay on record. Never delete a file.
3. **Add an entry at the top of `CHANGELOG.md`:** the retirement date, the last delivery day, and that no day is filled in (amendment 7).
4. **Check and push** the evening before the retirement date at the latest, but not between 06:30 and 09:00 or between 12:20 and 13:00 UTC (Swedish summer time: 08:30 to 11:00 and 14:20 to 15:00). If the first command does not answer `verify: ok`, do not push: the next morning's forecasts would be lost for every model.

   ```bash
   uv run spf verify
   git add models/registry.yaml CHANGELOG.md
   git commit -m "registry: last delivery day of claude_v1"
   git push
   ```

**Afterwards** the morning job says 6/6 models, Claude is not called and no alarm opens (an open one closes by itself). The last day is scored as usual, and H5 at day 365 uses the days on which Claude was scored. When it suits you, ask Claude Code to correct the sentence in section 1 of the report that says seven models forecast every morning. A successor is a new version (`claude_v2`) and never part of H5.
