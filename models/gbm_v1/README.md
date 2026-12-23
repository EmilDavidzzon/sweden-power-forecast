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
Target days 2024-03-15 to 2025-06-30 only; expanding-window cross-validation over
2025-03, 2025-04, 2025-05, 2025-06. One setting for all zones and quantiles, scored by mean pinball loss over
P10, P50, P90 and the four zones. Rule: every setting within 1% of the best (over all
rounds) counts as equally good, and the simplest of those wins (fewest leaves, then
fewest trees). Round 2 extended the grid toward fewer trees and a lower learning rate,
because round 1's best settings sat at its lowest corner. Settings that appear in both
rounds scored the same (deterministic training). Round 2 was the last round.

Chosen: `n_estimators=300`, `learning_rate=0.02`, `num_leaves=15`, `min_child_samples=60` (mean pinball 4.8151; best 4.7714). Last run 2026-12-02 12:32 UTC.

Round 1:

| n_estimators | learning_rate | num_leaves | min_child_samples | mean_pinball | vs_best | chosen |
|---|---|---|---|---|---|---|
| 300 | 0.0300 | 31 | 60 | 4.8212 | +1.0% |  |
| 300 | 0.0300 | 15 | 20 | 4.8234 | +1.1% |  |
| 300 | 0.0300 | 15 | 60 | 4.8382 | +1.4% |  |
| 600 | 0.0300 | 15 | 20 | 4.8747 | +2.2% |  |
| 300 | 0.0300 | 31 | 20 | 4.8855 | +2.4% |  |
| 600 | 0.0300 | 15 | 60 | 4.9025 | +2.7% |  |
| 300 | 0.0600 | 15 | 20 | 4.9100 | +2.9% |  |
| 600 | 0.0300 | 31 | 60 | 4.9228 | +3.2% |  |
| 300 | 0.0600 | 15 | 60 | 4.9339 | +3.4% |  |
| 300 | 0.0300 | 63 | 20 | 4.9398 | +3.5% |  |
| 300 | 0.0300 | 63 | 60 | 4.9399 | +3.5% |  |
| 300 | 0.0600 | 31 | 20 | 4.9616 | +4.0% |  |
| 600 | 0.0300 | 31 | 20 | 4.9719 | +4.2% |  |
| 600 | 0.0600 | 15 | 20 | 4.9911 | +4.6% |  |
| 300 | 0.0600 | 31 | 60 | 4.9965 | +4.7% |  |
| 600 | 0.0600 | 15 | 60 | 5.0342 | +5.5% |  |
| 600 | 0.0300 | 63 | 20 | 5.0573 | +6.0% |  |
| 300 | 0.0600 | 63 | 20 | 5.0730 | +6.3% |  |
| 600 | 0.0600 | 31 | 20 | 5.0733 | +6.3% |  |
| 600 | 0.0300 | 63 | 60 | 5.1059 | +7.0% |  |
| 300 | 0.0600 | 63 | 60 | 5.1245 | +7.4% |  |
| 600 | 0.0600 | 31 | 60 | 5.1281 | +7.5% |  |
| 600 | 0.0600 | 63 | 20 | 5.1955 | +8.9% |  |
| 600 | 0.0600 | 63 | 60 | 5.2571 | +10.2% |  |

Round 2:

| n_estimators | learning_rate | num_leaves | min_child_samples | mean_pinball | vs_best | chosen |
|---|---|---|---|---|---|---|
| 300 | 0.0200 | 31 | 60 | 4.7714 | +0.0% |  |
| 200 | 0.0300 | 31 | 60 | 4.7821 | +0.2% |  |
| 200 | 0.0200 | 31 | 60 | 4.8074 | +0.8% |  |
| 300 | 0.0200 | 15 | 60 | 4.8151 | +0.9% | yes |
| 200 | 0.0300 | 15 | 60 | 4.8210 | +1.0% |  |
| 300 | 0.0300 | 31 | 60 | 4.8212 | +1.0% |  |
| 300 | 0.0300 | 15 | 20 | 4.8234 | +1.1% |  |
| 200 | 0.0300 | 15 | 20 | 4.8245 | +1.1% |  |
| 300 | 0.0200 | 15 | 20 | 4.8298 | +1.2% |  |
| 300 | 0.0300 | 15 | 60 | 4.8382 | +1.4% |  |
| 300 | 0.0200 | 31 | 20 | 4.8421 | +1.5% |  |
| 200 | 0.0300 | 31 | 20 | 4.8605 | +1.9% |  |
| 100 | 0.0300 | 31 | 60 | 4.8838 | +2.4% |  |
| 300 | 0.0300 | 31 | 20 | 4.8855 | +2.4% |  |
| 200 | 0.0200 | 15 | 60 | 4.8862 | +2.4% |  |
| 300 | 0.0100 | 31 | 60 | 4.8863 | +2.4% |  |
| 200 | 0.0200 | 31 | 20 | 4.8908 | +2.5% |  |
| 200 | 0.0200 | 15 | 20 | 4.9069 | +2.8% |  |
| 300 | 0.0100 | 31 | 20 | 4.9466 | +3.7% |  |
| 100 | 0.0300 | 31 | 20 | 4.9780 | +4.3% |  |
| 300 | 0.0100 | 15 | 60 | 4.9949 | +4.7% |  |
| 100 | 0.0300 | 15 | 60 | 4.9960 | +4.7% |  |
| 300 | 0.0100 | 15 | 20 | 5.0072 | +4.9% |  |
| 100 | 0.0300 | 15 | 20 | 5.0142 | +5.1% |  |
| 100 | 0.0200 | 31 | 60 | 5.0578 | +6.0% |  |
| 200 | 0.0100 | 31 | 60 | 5.0634 | +6.1% |  |
| 200 | 0.0100 | 31 | 20 | 5.1373 | +7.7% |  |
| 100 | 0.0200 | 31 | 20 | 5.1475 | +7.9% |  |
| 100 | 0.0200 | 15 | 60 | 5.1798 | +8.6% |  |
| 200 | 0.0100 | 15 | 60 | 5.1878 | +8.7% |  |
| 100 | 0.0200 | 15 | 20 | 5.2091 | +9.2% |  |
| 200 | 0.0100 | 15 | 20 | 5.2141 | +9.3% |  |
| 100 | 0.0100 | 31 | 60 | 5.5615 | +16.6% |  |
| 100 | 0.0100 | 31 | 20 | 5.6439 | +18.3% |  |
| 100 | 0.0100 | 15 | 60 | 5.6758 | +19.0% |  |
| 100 | 0.0100 | 15 | 20 | 5.7030 | +19.5% |  |
<!-- TUNING:END -->

**Conformal calibration (part of the recipe, decided before launch).** P10 and P90 move apart or together by the conformal quantile of the model's own interval misses over the trailing 56 days (CQR, `spf.pipeline.calibration`), using only its on-time live forecasts whose truth was public at issue time. P50 never changes. With fewer than 28 such days nothing is adjusted, so the first calibrated delivery day is normally day 29. Each file keeps the raw interval (`p10_raw`, `p90_raw`) and the adjustment.

**Known weaknesses.** Trees cannot extrapolate beyond prices seen in training; extreme spikes will be underestimated. Old, cheaper days count as much as new ones, so forecasts are too low when prices rise. The last digits of the wind feature depend on the processor, which can move single hours by several EUR/MWh (METHODOLOGY.md, section 8). Interval calibration is checked live (hypothesis H6).

**Recipe.** `config/models/gbm_v1.yaml`, pinned by hash in `models/registry.yaml`.
