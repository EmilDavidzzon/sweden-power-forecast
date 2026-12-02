# naive_sd

**What it is.** The similar-day rule of Lago et al. (2021): for a Tuesday to Friday, use yesterday's price for the same hour; for a Saturday, Sunday or Monday, use the same hour one week earlier.

**Why it is here.** A stronger naive benchmark than `naive_d7`, and the reference in hypotheses H1 to H3 of the pre-registration.

**Inputs.** The zone's hourly prices of T-1 or T-7.

**Training.** None.

**Known weaknesses.** Holidays falling on weekdays look like ordinary weekdays; no weather.

**Recipe.** `config/models/naive_sd.yaml`, pinned by hash in `models/registry.yaml`.
