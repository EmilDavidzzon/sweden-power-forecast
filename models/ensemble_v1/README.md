# ensemble_v1

**What it is.** The hour-by-hour mean of the `lear_v1` and `gbm_v1` P50 forecasts.

**Why it is here.** Averages of different models are hard to beat in many fields (Timmermann 2006).

**Missing data.** If either member has no forecast for a day, the ensemble has none either. It never silently falls back to a single member.

**Recipe.** `config/models/ensemble_v1.yaml`, pinned by hash in `models/registry.yaml`.
