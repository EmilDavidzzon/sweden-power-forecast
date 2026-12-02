# Test fixtures

Real API responses recorded on 2026-12-02, used so tests never touch the network.

| Folder | Source | What |
|---|---|---|
| `elprisetjustnu/` | elprisetjustnu.se | Day files: a normal 15-minute day, the last hourly day (2025-09-30), both 2026 DST days |
| `openmeteo/` | Open-Meteo (CC BY 4.0) | ECMWF IFS 00 UTC single run of 2026-12-01 and `_previous_day2` values for 2026-11-28 to 30, all 17 locations |
| `entsoe/` | ENTSO-E Transparency Platform | A44 day-ahead prices for the same kinds of days, and a "no data" acknowledgement |

The ENTSO-E files were checked to contain no security token. Data remain under each source's terms (see `DATA_SOURCES.md` once written).
