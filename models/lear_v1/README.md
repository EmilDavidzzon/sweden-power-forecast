# lear_v1

**What it is.** LEAR, the lasso-estimated autoregressive model that Lago et al. (2021) recommend as the strong statistical benchmark for day-ahead prices, adapted to Swedish zones and weather.

**Inputs (per zone and canonical hour).**
- The zone's prices for all 24 hours of T-1, T-2, T-3 and T-7 (96 inputs).
- Population-weighted temperature and wind index for the target hour, and their daily means for T (ECMWF IFS run of 00 UTC on D).
- Weekday dummies (7).

**Training rule (refit on every forecast).**
1. For each calibration window of 56, 84, 364 and 728 days that lies fully after the first point-in-time day (2024-03-15), take the window's rows with complete inputs.
2. Normalise prices with the window's median and MAD (scaled by 1.4826) and apply `asinh`; standardise all inputs.
3. Per hour, choose the lasso penalty with `LassoLarsIC(criterion="aic")`, then refit `Lasso` with it.
4. The forecast is the mean over the available windows. The 728-day window only becomes available for target days from March 2026.

**Implementation note.** In the AIC, the noise variance is the variance of the transformed target. Recent scikit-learn needs it passed explicitly when a window has fewer rows than inputs (56 and 84 days); `var(y)` is what older versions, used by Lago et al.'s epftoolbox, did implicitly.

**Known weaknesses.** Linear in its inputs, so it misses interactions (for example wind mattering more on cold days). It gives no uncertainty interval.

**Recipe.** `config/models/lear_v1.yaml`, pinned by hash in `models/registry.yaml`.
