# naive_d7

**What it is.** Tomorrow's price for each hour is the price of the same hour one week earlier.

**Why it is here.** It is the yardstick: rMAE divides every model's error by this model's error on the same days (Lago et al. 2021). A model that cannot beat it has learned nothing useful.

**Inputs.** The zone's hourly prices of T-7, public since the auction of T-8.

**Training.** None.

**Known weaknesses.** Ignores everything that changed in the last week: weather, holidays, fuel prices.

**Recipe.** `config/models/naive_d7.yaml`, pinned by hash in `models/registry.yaml`.
