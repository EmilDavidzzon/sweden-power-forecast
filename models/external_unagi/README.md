# external_unagi (disabled)

**What it is.** A free, unofficial hourly forecast for SE1 to SE4 with 80% intervals, published by a hobbyist at `https://catch.unagieel.net/v1/forecast/{ZONE}.json` and shared on the Home Assistant community forum in July 2026. Its method is unknown.

**Status: disabled.** The feed's licence reads "Free for personal, non-commercial use with attribution". Committing a snapshot every day to a public repository and showing it on a public dashboard goes beyond personal use, so nothing is fetched or published until the author agrees. If they do, it joins as a new competitor with an `effective_from` date under the change rules (SPEC.md Section 2). It is not part of hypotheses H1 to H7.

**How it would run.** One request per zone during the morning job, before gate closure, stored raw. Only the day marked `kind: "forecast"` for T is used. Days marked `actual` contain settled prices and are never used. Values are in SEK/kWh and are converted to EUR/MWh with day D's exchange rate from elprisetjustnu.se (the latest rate known at snapshot time). If the feed is down or its format changes, the forecast is recorded as missing.

**Dashboard label.** "Unofficial reference. Method unknown. Snapshot time is ours, not theirs."

**Attribution.** Unagi — unagieel.net.
