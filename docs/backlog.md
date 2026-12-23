# Backlog: ideas for later versions

Nothing here is built. A `v1` recipe never changes, so every model idea is a new version that runs next to the old one and is analysed separately. At most one new version per model family every 28 days, announced in [CHANGELOG.md](../CHANGELOG.md) at least a day ahead; none can take effect before 2027-01-02. New versions never replace `v1` in H1 to H7. The evidence is in [audit/2026-12.md](audit/2026-12.md).

"Value" is a guess, not a result. More versions also mean more comparisons, so one good idea per family is better than several.

## Model ideas

| Idea | Family | Evidence | Value (guess) |
|---|---|---|---|
| **`gbm_v2`: predict the change in price, not the level.** Train on the price minus yesterday's (or last week's) price at the same hour, or scale prices as LEAR does. | GBM | `gbm_v1` is too low when prices rise: in the backtest the price was above its P50 in 56% to 62% of hours. `gbm_adaptive_v1`'s recency weights reduce the bias; its MAE is lower in the backtest but higher over the first 20 live days. | High. The largest known weakness, with a standard remedy. |
| **Compute `wind3` as `x * x * x`.** | GBM | numpy's `x ** 3` rounds differently with and without AVX-512, so single hours can differ by several EUR/MWh between processors. | None for accuracy, high for reproducibility. Costs nothing if done together with the row above. |
| **Asymmetric conformal intervals:** one adjustment for each end. | GBM | Live and in the backtest, `gbm_v1` misses above P90 more often than below P10 (live SE2: 26% against 3%). One common adjustment cannot fix that. | Medium. Needs more days, because each end is estimated from fewer misses. |
| **`claude_v2`: a more tolerant parser.** Accept `00` for `00:00`. | Claude | 2 of 20 forecasts needed a second answer only for that label, and the second answer had other numbers. | Low for accuracy. Fewer retries, less cost. |
| **`claude_v2`: the successor model**, if `claude-sonnet-5-5` is retired. | Claude | Retirement is "not sooner than September 28, 2027"; day 365 is 2027-12-04. | Needed if it happens before day 365. |
| **LEAR without the two short windows.** | LEAR | The 56-day window keeps about 5 of 107 inputs. In the backtest the 364-day window alone was as good as the average of all four (MAE 19.41 against 19.40). | Low for accuracy, but simpler and faster. |
| **More inputs:** load, wind and nuclear forecasts, hydro reservoir levels, fuel and carbon prices. | all | The largest live errors are days with a price jump and little wind, which today's inputs explain only in part. | Possibly high, but each source needs a check of licence and publication time first. |
| **Order between zones.** | all | SE1 was dearer than SE4 in 1.7% of live hours, and no model forecast it. | Low. Too rare to learn from now. |

## Operations

- **Pin actions to commit hashes.** They are pinned to version tags, and a tag can be moved. `astral-sh/setup-uv` is the only one not made by GitHub, and it runs in the jobs that can push.
- **Pin the runner image.** `ubuntu-latest` changes over time. Python and all packages are locked, so the risk is small.
- **Quarter-hour prices** as a target (METHODOLOGY.md, section 10).
