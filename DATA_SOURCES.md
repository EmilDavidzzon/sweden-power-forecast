# Data sources

Every external source this project uses, what it is used for, its terms and the attribution it asks for. Terms were read on the sources' own pages on 2026-12-02; links point to them, and the pages themselves are authoritative if they change. The code that calls each source is in `src/spf/sources/`, and raw responses are kept compressed and append-only in `data/raw/`.

<!-- DRAFT (build step 13). -->

## Where attribution appears

- Dashboard footer (`site/index.html`), on every page that shows data.
- README, section "Attribution, licence and author".
- This file.

## Prices

### elprisetjustnu.se (primary truth)

- **What:** Swedish day-ahead prices per zone and day, as JSON: `https://www.elprisetjustnu.se/api/v1/prices/{YYYY}/{MM}-{DD}_{ZONE}.json`. 15-minute periods from 2025-10-01, hourly before. In our checks at build step 2 the API served history from 2021-11-01 for all four zones.
- **Used for:** the truth every forecast is scored against, the price inputs of every model, and the committed price history in `data/raw/elprisetjustnu/` (from 2024-01-01).
- **Known quirk:** on the 25-hour days 2024-10-27 and 2025-10-26 the last period before the clocks go back has a wrong `time_end` (03:00+01:00 instead of 02:00+01:00); every `time_start` is right. The parser therefore ends each period where the next one starts (`spf.sources.elpris.parse_periods`). These 8 zone-days (both days, all four zones) are the only such cases among the 4,272 committed zone-days (checked 2026-12-03).
- **Terms:** the [API page](https://www.elprisetjustnu.se/elpris-api) describes the API as completely open and free, "Fritt tillgänglig för vem som helst, för vad som helst" (freely available to anyone, for anything). No licence is named. Prices exclude VAT, surcharges and taxes. The site says it takes its data from entsoe.eu in euros, with exchange rates from exchangeratesapi.io, so prices can differ slightly from official ones.
- **Attribution:** the site asks to be credited as the source when its prices are used publicly, with this line linked to its home page:

  > Elpriser tillhandahålls av [Elpriset just nu.se](https://www.elprisetjustnu.se)

  We use it in the dashboard footer and the README.
- **Our use:** at most 2 requests per second, every response cached, and a `User-Agent` naming this repository. The page states no rate limit.

### ENTSO-E Transparency Platform (cross-check only, never stored)

- **What:** day-ahead prices (document type A44) per bidding zone, as XML, from `https://web-api.tp.entsoe.eu/api` with a free security token.
- **Used for:** the daily cross-check of the truth, and the fixed-day comparison in [reports/crosscheck.md](reports/crosscheck.md). Only the size of the difference between the two sources is recorded. ENTSO-E prices are never used as truth or as model inputs, and their raw responses stay out of the repository (`data/raw/entsoe/` is in `.gitignore`): in GitHub Actions they exist only for the length of the run. The token is a GitHub Actions secret, never written to logs, and stored URLs are rebuilt without it.
- **Terms:** use is governed by the platform's [General Terms and Conditions](https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions) (approved 29 March 2023, applicable from 1 November 2023). Clause 3.1 asks every data user to mention the ENTSO-E Transparency Platform as the source of publication of the data, not to suggest any endorsement by ENTSO-E, and not to prejudice the copyright of the Primary Owner of Data, seeking the owner's prior agreement where there is a risk of that. Data on ENTSO-E's list of data available for free re-use is exempt from that agreement and licensed under CC BY 4.0 (clause 2.5).
- **Day-ahead prices are not on that list.** The current list (last modified 18 October 2023) has 35 items; the only items from Article 12.1 of Regulation (EU) 543/2013 are 12.1.a, b, c and g. Day-ahead prices (Article 12.1.d) are not included. That is why ENTSO-E prices are not republished here, and why the price history comes from elprisetjustnu.se instead.
- **Attribution:** the dashboard footer and the README name the [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) as the source of the cross-check, as clause 3.1 asks.
- **Test fixtures:** the parser is tested on synthetic files that keep the real A44 structure, including the A03 gaps, with made-up prices, labelled as such (`tests/fixtures/entsoe/README.md`). The end-to-end fixtures use elprisetjustnu.se prices. Fixtures with real ENTSO-E prices recorded in build step 2 remain in the git history up to commit `cd7519e`, which is never rewritten.

## Weather

### Open-Meteo: ECMWF IFS forecasts

- **What:** hourly forecasts from the ECMWF IFS model (9 km) for 17 locations, from three Open-Meteo APIs: the Single Runs archive (each run since 2024-03-14; the 00 UTC run of the day before delivery is used), the Previous Runs archive (the `_previous_day2` values, a fallback) and the Forecast API (a live-only fallback). Variables: temperature at 2 m, wind speed at 100 m and 10 m, shortwave radiation, cloud cover and precipitation.
- **Used for:** the weather features of every model, and the weather summary in Claude's prompt.
- **Terms:** Open-Meteo's [terms](https://open-meteo.com/en/terms) allow the free API for non-commercial use only, with fewer than 10,000 calls per day, 5,000 per hour and 600 per minute (300,000 per month). Non-commercial follows the Creative Commons NonCommercial interpretation; the examples given include non-profit websites without subscriptions or advertising, public research and educational content. This project is non-commercial, has no advertising or subscriptions, and keeps its own daily call budget below the limit (`.state/openmeteo_calls.json`). The [pricing page](https://open-meteo.com/en/pricing) lists the Single Runs and Previous Runs APIs as available on the free tier; no extra conditions are stated for them.
- **Licence:** the [licence page](https://open-meteo.com/en/licence) offers API data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It asks for appropriate credit, a link to the licence, an indication of any changes, and a link next to any place Open-Meteo data are displayed, in the form:

  > [Weather data by Open-Meteo.com](https://open-meteo.com/)

  **Changes made:** the forecasts are combined into zone features (population-weighted temperature, mean wind speed at wind sites and its clipped cube, solar radiation) and summarised for Claude's prompt.
- **Underlying model data:** Open-Meteo's licence page lists ECMWF forecasts as provided under a CC BY licence, linking to [ECMWF open data](https://www.ecmwf.int/en/forecasts/datasets/open-data). We credit ECMWF next to Open-Meteo.
- **Citation:** Open-Meteo encourages, but does not require, research to cite it: Zippenfenig, P. (2023). Open-Meteo.com Weather API [Computer software]. Zenodo. [doi:10.5281/ZENODO.7970649](https://doi.org/10.5281/ZENODO.7970649)

## Calendar and weights

### `holidays` Python package

- **What:** Swedish public holidays. Midsummer Eve and Christmas Eve are treated as holidays; bridge days and days before a holiday are derived from them (`src/spf/data/calendar.py`).
- **Licence:** MIT (package metadata of version 0.110, author: Vacanza Team). [pypi.org/project/holidays](https://pypi.org/project/holidays/)

### Statistics Sweden (SCB): municipal population

- **What:** population per municipality on 31 December 2024, table BE0101N1 of the Statistical Database, fetched 2026-12-02 and copied into `config/locations.yaml`.
- **Used for:** weights between the cities in a zone's temperature mean (only SE3 has more than one).
- **Licence:** SCB publishes the Statistical Database and its API under [CC0 1.0](https://www.scb.se/vara-tjanster/oppna-data/): no attribution is required. SCB suggests "Källa: SCB" (Source: Statistics Sweden), and asks that SCB not be named as the source of statistics someone has processed. The figures in the config file are SCB's unchanged; the weights computed from them are ours.

## Not in use

### External reference forecast (`external_unagi`, disabled)

An unofficial public forecast at `https://catch.unagieel.net/v1/forecast/{ZONE}.json`. Its licence, as published with the feed, reads "Free for personal, non-commercial use with attribution". A daily snapshot committed to a public repository and shown on a public dashboard goes beyond personal use, so nothing is fetched or published unless the author agrees. Attribution if it is ever used: Unagi, unagieel.net. See [its model card](models/external_unagi/README.md).

## Software and assets shipped with the dashboard

- [uPlot](https://github.com/leeoniya/uPlot) 1.6.32, MIT licence, copyright Leon Sorokin (`site/assets/vendor/uplot-1.6.32/LICENSE`).
- Schibsted Grotesk and Newsreader fonts, SIL Open Font License 1.1 (`site/assets/fonts/OFL-*.txt`).

## Not a data source: Claude

`claude_v1` calls the Anthropic API (`claude-sonnet-5-5`). Its prompt contains only the data listed above and no personal data; the prompts, answers, token counts and costs are logged in `logs/claude/` and `logs/claude_spend.jsonl`.
