# Pre-registration: Sweden Power Forecast

<!--
SKELETON for Emil (STOP 4). Every prediction is left blank on purpose: the
direction of H1 to H7 (H5 especially) and the H6 coverage range are Emil's to
write. Each blank has the wording of SPEC.md Section 13 next to it as a comment,
for reference only. The comments and this note are removed when the file is
finalised.

After it is committed before the first live forecast, this file is append-only:
changes go only in the dated Amendments section (hard rule 11). The one
fill-in allowed later is the first official delivery day, recorded at launch.
-->

Registered: <!-- TODO STOP4: date and commit SHA of the commit that adds the final version of this file -->
First official delivery day (launch): <!-- TODO launch (build step 14): the first T whose forecast the scheduled run produced on time -->

## Primary endpoint

SE3 hourly MAE of `gbm_v1` compared with `naive_sd` over the first 180 delivery days on which both have on-time forecasts.

<!-- SPEC wording, unchanged. Emil: keep or edit. -->

## Hypotheses

<!-- SPEC: "Hypotheses (directional unless stated)". For each, write the
direction (which model has the lower MAE), or "two-sided" / "exploratory". -->

H1. `gbm_v1` vs `naive_sd`, MAE in SE3: ______
<!-- SPEC: H1  gbm_v1 has lower MAE than naive_sd in SE3. -->

H2. `gbm_v1` vs `naive_sd`, MAE in SE4: ______
<!-- SPEC: H2  gbm_v1 has lower MAE than naive_sd in SE4. -->

H3. `lear_v1` vs `naive_sd`, MAE in SE3: ______
<!-- SPEC: H3  lear_v1 has lower MAE than naive_sd in SE3. -->

H4. `gbm_v1` vs `lear_v1`, MAE in SE3: ______
<!-- SPEC: H4  gbm_v1 vs lear_v1 in SE3: no directional prediction (two-sided). -->

H5. `claude_v1` vs `gbm_v1`, MAE in SE3: ______
<!-- SPEC: H5  claude_v1 has higher MAE than gbm_v1 in SE3.   <- Emil: keep or flip, your call -->

H6. `gbm_v1` 80% interval coverage in SE3 is between ____% and ____%.
<!-- SPEC: H6  gbm_v1 80% interval coverage in SE3 is between 75% and 85%. -->

H7. `gbm_adaptive_v1` vs `gbm_v1`: ______
<!-- SPEC: H7  gbm_adaptive_v1 vs gbm_v1: exploratory, two-sided. -->

## Tests

Multivariate L1 Diebold-Mariano test (Lago et al. 2021), alpha = 0.05, Holm correction across H1 to H5. H6 and H7 are exploratory.

<!-- SPEC wording, unchanged. Emil: check it still matches the directions above
(a directional hypothesis uses the one-sided test in its direction; a two-sided
one uses both tails), and which hypotheses form the Holm family. -->

## Checkpoints

- Day 30: first descriptive look, no tests.
- Day 90: interim, descriptive plus tests labelled interim.
- Day 180: primary analysis.
- Day 365: final analysis. The experiment runs at least 365 days.

<!-- "Day N" counts delivery days from the first official delivery day. SPEC wording otherwise unchanged. -->

## Exclusions

Late forecasts; days without confirmed auction results; documented source outages. All exclusions are listed in the monthly reports.

## Change rules

New model versions follow the change budget in SPEC.md Section 2. They are analysed separately from their effective date and never replace v1 in H1 to H7.

## What would count as a negative result

If H1 fails at day 180, the conclusion is that this ML setup does not beat a naive benchmark on live Swedish prices, and that will be reported as the headline.

<!-- SPEC wording, unchanged; it assumes H1 is directional. Emil: adjust if your H1 differs. -->

## Amendments

(none)
