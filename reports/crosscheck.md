# ENTSO-E vs elprisetjustnu.se cross-check

Generated 2026-12-02T12:34:16Z by `uv run spf crosscheck`. Both sources' day-ahead
prices are compared period by period (15 or 60 minutes, EUR/MWh) for a fixed set of
delivery days: hourly days, the first 15-minute day and both 2026 DST days.

- Zone-days compared: 28 of 28
- Periods compared: 1824
- Largest absolute difference: 0.0000 EUR/MWh
- Tolerance: 0.01 EUR/MWh (both publish two decimals); all within tolerance.

| Day | Zone | Expected periods | ENTSO-E | elprisetjustnu | Largest difference |
|---|---|---|---|---|---|
| 2024-06-15 | SE1 | 24 | 24 | 24 | 0.0000 |
| 2024-06-15 | SE2 | 24 | 24 | 24 | 0.0000 |
| 2024-06-15 | SE3 | 24 | 24 | 24 | 0.0000 |
| 2024-06-15 | SE4 | 24 | 24 | 24 | 0.0000 |
| 2025-01-15 | SE1 | 24 | 24 | 24 | 0.0000 |
| 2025-01-15 | SE2 | 24 | 24 | 24 | 0.0000 |
| 2025-01-15 | SE3 | 24 | 24 | 24 | 0.0000 |
| 2025-01-15 | SE4 | 24 | 24 | 24 | 0.0000 |
| 2025-09-30 | SE1 | 24 | 24 | 24 | 0.0000 |
| 2025-09-30 | SE2 | 24 | 24 | 24 | 0.0000 |
| 2025-09-30 | SE3 | 24 | 24 | 24 | 0.0000 |
| 2025-09-30 | SE4 | 24 | 24 | 24 | 0.0000 |
| 2025-10-01 | SE1 | 96 | 96 | 96 | 0.0000 |
| 2025-10-01 | SE2 | 96 | 96 | 96 | 0.0000 |
| 2025-10-01 | SE3 | 96 | 96 | 96 | 0.0000 |
| 2025-10-01 | SE4 | 96 | 96 | 96 | 0.0000 |
| 2026-03-29 | SE1 | 92 | 92 | 92 | 0.0000 |
| 2026-03-29 | SE2 | 92 | 92 | 92 | 0.0000 |
| 2026-03-29 | SE3 | 92 | 92 | 92 | 0.0000 |
| 2026-03-29 | SE4 | 92 | 92 | 92 | 0.0000 |
| 2026-10-25 | SE1 | 100 | 100 | 100 | 0.0000 |
| 2026-10-25 | SE2 | 100 | 100 | 100 | 0.0000 |
| 2026-10-25 | SE3 | 100 | 100 | 100 | 0.0000 |
| 2026-10-25 | SE4 | 100 | 100 | 100 | 0.0000 |
| 2026-12-02 | SE1 | 96 | 96 | 96 | 0.0000 |
| 2026-12-02 | SE2 | 96 | 96 | 96 | 0.0000 |
| 2026-12-02 | SE3 | 96 | 96 | 96 | 0.0000 |
| 2026-12-02 | SE4 | 96 | 96 | 96 | 0.0000 |
