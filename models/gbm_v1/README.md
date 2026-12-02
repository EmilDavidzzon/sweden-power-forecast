# gbm_v1

**What it is.** Gradient-boosted trees (LightGBM) trained with the quantile loss, giving a median forecast (P50) and an 80% interval (P10 to P90) for every hour.

**Inputs.**
- Calendar: canonical hour, weekday, month, day-of-year (sine and cosine), holiday, bridge-day and day-before-holiday flags.
- Own-zone prices: the same hour on T-1, T-2 and T-7; mean, minimum, maximum and standard deviation of T-1 and T-7.
- All zones' mean price on T-1 (spreads and coupling).
- Weather for the target hour: population-weighted temperature, wind index and its cube clipped at 25 m/s, solar radiation in SE3 and SE4, wind in Hamburg and Esbjerg; the zone's daily mean temperature and wind index for T.

**Training rule (refit on every forecast).** One model per zone and quantile, all hours in one model. Expanding window from 2024-03-15, the first target day with point-in-time weather. Fixed seed, deterministic LightGBM. Quantiles are sorted afterwards so that P10 <= P50 <= P90.

**Hyperparameters.** Chosen once with `spf tune-gbm` on target days up to 2025-06-30 only (expanding-window cross-validation over March to June 2025, mean pinball loss), so the backtest window from 2025-07-01 never influenced them. Results: the table below.

**Tuning results.**

<!-- TUNING:START -->
Run of 2026-12-02 12:15 UTC. Target days 2024-03-15 to 2025-06-30 only; expanding-window
cross-validation over 2025-03, 2025-04, 2025-05, 2025-06. One setting for all zones and quantiles, scored by
mean pinball loss over P10, P50, P90 and the four zones. Rule: every setting within
1% of the best counts as equally good, and the simplest of those wins (fewest leaves,
then fewest trees).

Chosen: `n_estimators=300`, `learning_rate=0.03`, `num_leaves=15`, `min_child_samples=20` (mean pinball 4.8234; best 4.8212).

| n_estimators | learning_rate | num_leaves | min_child_samples | mean_pinball | vs_best | chosen |
|---|---|---|---|---|---|---|
| 300 | 0.0300 | 31 | 60 | 4.8212 | +0.0% |  |
| 300 | 0.0300 | 15 | 20 | 4.8234 | +0.0% | yes |
| 300 | 0.0300 | 15 | 60 | 4.8382 | +0.4% |  |
| 600 | 0.0300 | 15 | 20 | 4.8747 | +1.1% |  |
| 300 | 0.0300 | 31 | 20 | 4.8855 | +1.3% |  |
| 600 | 0.0300 | 15 | 60 | 4.9025 | +1.7% |  |
| 300 | 0.0600 | 15 | 20 | 4.9100 | +1.8% |  |
| 600 | 0.0300 | 31 | 60 | 4.9228 | +2.1% |  |
| 300 | 0.0600 | 15 | 60 | 4.9339 | +2.3% |  |
| 300 | 0.0300 | 63 | 20 | 4.9398 | +2.5% |  |
| 300 | 0.0300 | 63 | 60 | 4.9399 | +2.5% |  |
| 300 | 0.0600 | 31 | 20 | 4.9616 | +2.9% |  |
| 600 | 0.0300 | 31 | 20 | 4.9719 | +3.1% |  |
| 600 | 0.0600 | 15 | 20 | 4.9911 | +3.5% |  |
| 300 | 0.0600 | 31 | 60 | 4.9965 | +3.6% |  |
| 600 | 0.0600 | 15 | 60 | 5.0342 | +4.4% |  |
| 600 | 0.0300 | 63 | 20 | 5.0573 | +4.9% |  |
| 300 | 0.0600 | 63 | 20 | 5.0730 | +5.2% |  |
| 600 | 0.0600 | 31 | 20 | 5.0733 | +5.2% |  |
| 600 | 0.0300 | 63 | 60 | 5.1059 | +5.9% |  |
| 300 | 0.0600 | 63 | 60 | 5.1245 | +6.3% |  |
| 600 | 0.0600 | 31 | 60 | 5.1281 | +6.4% |  |
| 600 | 0.0600 | 63 | 20 | 5.1955 | +7.8% |  |
| 600 | 0.0600 | 63 | 60 | 5.2571 | +9.0% |  |

Note: the best settings sit at the lower edge of the grid (300 trees, learning rate 0.03), so an even simpler setting might do as well; the grid was not extended.
<!-- TUNING:END -->

**Option under evaluation: conformal calibration (not enabled).** `spf.models.conformal` implements conformalized quantile regression: P10/P90 move by the conformal quantile of the model's own interval misses over the trailing 56 days, using only days whose truth was public at issue time. The backtest reports its coverage and pinball loss next to the uncalibrated model; whether it becomes part of the recipe is decided before launch, never after.

**Known weaknesses.** Trees cannot extrapolate beyond prices seen in training; extreme spikes will be underestimated. Interval calibration is checked live (hypothesis H6).

**Recipe.** `config/models/gbm_v1.yaml`, pinned by hash in `models/registry.yaml`.
