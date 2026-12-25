# Night-order forecast by city

Each of the next 4 post-launch weeks is forecast using the mean night-order count for that city over the latest four observed post-launch weeks (5-8). Values are weekly averages, so they may be fractional.

| City | Post-launch week | Week starting | Forecast night orders |
| --- | --- | --- | --- |
| Bengaluru | 9 | 2026-11-23 | 1,211.00 |
| Bengaluru | 10 | 2026-11-30 | 1,211.00 |
| Bengaluru | 11 | 2026-12-07 | 1,211.00 |
| Bengaluru | 12 | 2026-12-14 | 1,211.00 |
| Gurugram | 9 | 2026-11-23 | 641.75 |
| Gurugram | 10 | 2026-11-30 | 641.75 |
| Gurugram | 11 | 2026-12-07 | 641.75 |
| Gurugram | 12 | 2026-12-14 | 641.75 |
| Hyderabad | 9 | 2026-11-23 | 612.75 |
| Hyderabad | 10 | 2026-11-30 | 612.75 |
| Hyderabad | 11 | 2026-12-07 | 612.75 |
| Hyderabad | 12 | 2026-12-14 | 612.75 |
| Mumbai | 9 | 2026-11-23 | 1,104.50 |
| Mumbai | 10 | 2026-11-30 | 1,104.50 |
| Mumbai | 11 | 2026-12-07 | 1,104.50 |
| Mumbai | 12 | 2026-12-14 | 1,104.50 |

## Backtest

The backtest uses the average from post-launch weeks 3-6 as the prediction for each city in weeks 7 and 8. The city-week table shows absolute percentage error; the summary averages those two errors to give MAPE by city.

| City | Predicted week | Actual night orders | Prediction (weeks 3-6 average) | Absolute percentage error |
| --- | --- | --- | --- | --- |
| Bengaluru | 7 | 1,174 | 1,246.00 | 6.13% |
| Bengaluru | 8 | 1,223 | 1,246.00 | 1.88% |
| Gurugram | 7 | 662 | 657.25 | 0.72% |
| Gurugram | 8 | 619 | 657.25 | 6.18% |
| Hyderabad | 7 | 623 | 626.75 | 0.60% |
| Hyderabad | 8 | 585 | 626.75 | 7.14% |
| Mumbai | 7 | 1,108 | 1,101.50 | 0.59% |
| Mumbai | 8 | 1,111 | 1,101.50 | 0.86% |

| City | MAPE for weeks 7-8 |
| --- | --- |
| Bengaluru | 4.01% |
| Gurugram | 3.45% |
| Hyderabad | 3.87% |
| Mumbai | 0.72% |

**Overall city-week MAPE:** 3.01%.
