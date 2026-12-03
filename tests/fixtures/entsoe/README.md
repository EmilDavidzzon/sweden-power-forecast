# ENTSO-E test fixtures: synthetic prices

ENTSO-E's day-ahead prices are not on its list of data open for re-use (see `DATA_SOURCES.md`), so no real ENTSO-E prices are kept in this repository.

The five `synthetic_A44_*.xml` files keep the exact structure of real A44 responses recorded from the ENTSO-E API in build step 2: the document and time-series elements, the period intervals, the resolution (60 or 15 minutes), the positions, and the curve type A03 gaps, where a position is left out because its price repeats the previous one. Only the prices are made up: the k-th listed point (k = 0, 1, ...) has `round(50 + 60 * sin(k / 3) - k / 7, 2)` EUR/MWh, so consecutive listed points always differ and some prices are negative. Each file says so in an XML comment at the top, and the document `mRID` is `synthetic`.

| File | Day | Resolution | Points listed | Periods |
|---|---|---|---|---|
| `synthetic_A44_2025-09-30_SE3.xml` | last hourly day | 60 min | 24 | 24 |
| `synthetic_A44_2025-10-01_SE3.xml` | first 15-minute day | 15 min | 95 | 96 |
| `synthetic_A44_2026-03-29_SE1.xml` | 23-hour day | 15 min | 91 | 92 |
| `synthetic_A44_2026-10-25_SE3.xml` | 25-hour day | 15 min | 86 | 100 |
| `synthetic_A44_2026-12-02_SE3.xml` | ordinary day | 15 min | 96 | 96 |

`ack_no_data.xml` is a real acknowledgement for a day not yet auctioned. It contains no prices.

The earlier fixtures with real prices remain in the git history up to commit `cd7519e`; history is never rewritten.
