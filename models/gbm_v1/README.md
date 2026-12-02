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
Not run yet.
<!-- TUNING:END -->

**Known weaknesses.** Trees cannot extrapolate beyond prices seen in training; extreme spikes will be underestimated. Interval calibration is checked live (hypothesis H6).

**Recipe.** `config/models/gbm_v1.yaml`, pinned by hash in `models/registry.yaml`.
