# M1: Data quality

Source: `orders.csv`, 340,249 raw rows. Fixes are applied in the order below (`src/01_clean.py`).

## Issues and fixes

| Issue | Raw rows affected | Fix |
|---|---|---|
| Two time zones: `legacy_pos` rows are UTC (ending in Z), `app` rows are IST | 102,224 | Added 5 h 30 min to UTC rows before anything else |
| City names spelled 13 ways (for example Bombay, BLR, Hyd, lower case, trailing spaces) | 102,359 not in the standard spelling | Mapped to Bengaluru, Mumbai, Gurugram, Hyderabad |
| Duplicate rows for the same order and status | 3,702 extra rows | Kept one per `(order_id, status)`, preferring the app row |
| Test orders (`is_test` true, customer `C_TEST_QA`, GMV ₹1) | 917 (900 left after removing duplicates) | Removed |
| Refunds stored as separate negative rows, `order_id` ending in -R | 10,128 (10,005 after cleaning) | Removed suffix and joined the amount to the original order; all matched |
| Cancelled orders (not a data error, out of scope) | 8,793 (8,661 after cleaning) | Excluded from delivered orders |

## Counts before and after

| Step | Rows before | Rows after |
|---|---|---|
| Convert timestamps | 340,249 | 340,249 |
| Standardise cities | 340,249 | 340,249 |
| Remove duplicates | 340,249 | 336,547 |
| Remove test orders | 336,547 | 335,647 |
| Keep delivered orders, attach refunds | 335,647 | 316,981 |

## Delivered rows from raw to clean

321,328 raw delivered rows - 3,447 duplicates - 900 test orders = 316,981.

## Why two of these decisions matter

- **Time zones.** Without the conversion, night orders since launch would count as 23,876 instead of 29,343. Across all 16 weeks, 15,484 delivered orders would be on the wrong side of the night boundary.
- **Duplicates.** Only 1,133 rows are exact copies of another row. Other copies differ in timestamp format or city spelling, so matching whole rows would miss them.
