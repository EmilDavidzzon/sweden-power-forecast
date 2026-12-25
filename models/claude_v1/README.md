# claude_v1

**What it is.** Claude Sonnet 5.5 (`claude-sonnet-5-5`) asked to forecast tomorrow's hourly prices, with a median and an 80% interval for every zone and hour, plus a rationale of at most 80 words.

**Why it is here.** It answers the experiment's second question: does a general-purpose LLM, given exactly the same information, forecast as well as purpose-built models? Because the forecasts are made before the auction, Claude cannot have memorised the answers. It is never backtested (hard rule 7): its training data may contain historical prices.

**Inputs.** Only data, through the frozen prompt `prompts/claude_v1.md`:
- hourly prices of all four zones for the 14 days T-14 to T-1;
- the hourly weather forecast for T (zone temperature and wind index, solar radiation in SE3 and SE4, wind in Hamburg and Esbjerg), from the same ECMWF run as the other models;
- calendar facts (weekday, holiday, bridge day, day before a holiday) for T and the 14 days before.

It never sees another model's forecast, and it has no tools or web access.

**How the answer is checked.** The reply is constrained by a JSON schema (structured outputs) and then checked in code: the right local hours in the right order (23, 24 or 25), finite numbers, P10 <= P50 <= P90, values between -500 and 5000 EUR/MWh, and at most 80 words of rationale. On failure Claude gets one retry with the error appended; after that the forecast is recorded as failed. A refusal fails the forecast directly.

**Settings.** Adaptive thinking (always on for this model) at effort `high`, `max_tokens` 16000. Sonnet 5.5 does not accept sampling parameters, so two calls with the same prompt can give different answers: this model is not deterministic.

**No model swaps.** The API can fall back to another model when one refuses; that is switched off here, because a silent swap would change the recipe. If `claude-sonnet-5-5` is retired, `claude_v1` ends with a last delivery day in `models/registry.yaml` ([docs/when-a-model-ends.md](../../docs/when-a-model-ends.md)). Its record stays, and a successor is a new version (`claude_v2`).

**Cost.** Every real API call, live or dry run, including failed attempts, is appended to `logs/claude_spend.jsonl` with its tokens, estimated cost (list price $2 input / $10 output per million tokens, thinking counted as output) and a `dry_run` flag. The monthly cap `CLAUDE_MAX_MONTHLY_USD` counts all of it, because test runs spend the same money; when it is reached, the model skips with status `skipped_budget`. Live forecasts also keep their full call log (prompt, reply, latency) in `logs/claude/{T}.json`, the live record; dry runs never write there. Without `ANTHROPIC_API_KEY` the model skips with `skipped_no_key`, so forks of the repository still run.

**Known weaknesses.** No memory between days; it cannot learn from its own errors. Hourly detail may be smoother than real prices.

**Recipe.** `config/models/claude_v1.yaml` and `prompts/claude_v1.md`, both pinned by hash in `models/registry.yaml`.
