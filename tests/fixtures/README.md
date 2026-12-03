# Test fixtures

API responses recorded on 2026-12-02, used so tests never touch the network. Two folders hold synthetic values instead, marked below.

| Folder | Source | What |
|---|---|---|
| `elprisetjustnu/` | elprisetjustnu.se | Day files: a normal 15-minute day, the last hourly day (2025-09-30), both 2026 DST days, and the 25-hour days 2024-10-27 and 2025-10-26, whose real responses carry a wrong `time_end` before the clocks go back |
| `openmeteo/` | Open-Meteo (CC BY 4.0) | ECMWF IFS 00 UTC single run of 2026-12-01 and `_previous_day2` values for 2026-11-28 to 30, all 17 locations |
| `entsoe/` | **Synthetic** | The real structure of A44 responses for the same kinds of days, including the curve A03 gaps, with made-up prices (see its README), and a real "no data" acknowledgement. ENTSO-E prices are not open for re-use |
| `e2e/` | elprisetjustnu.se and Open-Meteo | Raw-store files for end-to-end dry runs: prices for March, October and November 2026 plus 1-2 December, all four zones, and the 00 UTC runs of 2026-03-28, 2026-10-24 and 2026-12-01 |
| `external/` | **Synthetic** | The external feed's observed schema with made-up values. The feed's own numbers are not published here (licence: personal use only) |

No file contains a key or token. Data remain under each source's terms (see `DATA_SOURCES.md`).
