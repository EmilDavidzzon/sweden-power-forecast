# gbm_adaptive_v1

**What it is.** The pre-registered "adjusts itself every day" model: identical to `gbm_v1` (same features, hyperparameters and seed) except that each training row is weighted by `0.5 ** (age_days / 60)`, so a day two months old counts half as much as yesterday.

**Why it is here.** It answers the experiment's third question: does adapting faster to recent data help or hurt? (Exploratory hypothesis H7.)

**Training rule.** As `gbm_v1`, with the recency weights and the same conformal calibration, from its own live forecasts. A test enforces that the two configs differ only in `half_life_days`.

**Known weaknesses.** Forgets seasonal patterns it saw a year ago; more variance after unusual weeks.

**Recipe.** `config/models/gbm_adaptive_v1.yaml`, pinned by hash in `models/registry.yaml`.
