# Evaluation Scorecard — `baseline` (nemotron)

- **Timestamp:** 20261210_235703
- **Database:** `olist`
- **Model / Endpoint:** `nvidia/nemotron-3.5-lightning-30b-a3b @ https://integrate.api.nvidia.com/v1`
- **Execution Accuracy (EX):** **15/20 (75.0%)**
- **Valid SQL Rate:** **18/20 (90.0%)**
- **Trap-Heavy Avoidance:** **5/8 (62.5%)**
- **Median Latency:** **13.97s**

## Per-Question Results

| ID | Tier | Traps | Pass | Reason | Latency (s) |
|---|---|---|---|---|---:|
| Q01 | easy | - | PASS | exact_match | 2.25 |
| Q02 | easy | - | PASS | exact_match | 2.58 |
| Q03 | easy | - | PASS | exact_match | 3.07 |
| Q04 | easy | - | PASS | exact_match | 3.44 |
| Q05 | easy | - | PASS | exact_match | 2.62 |
| Q06 | medium | order_status_filter | PASS | exact_match | 12.51 |
| Q07 | medium | order_status_filter, bilingual_category | FAIL | row_count_mismatch (expected 5, got 0) | 11.83 |
| Q08 | medium | order_status_filter, multiple_dates | FAIL | sql_exec_error: operator does not exist: interval / interval | 13.97 |
| Q09 | medium | order_status_filter | PASS | exact_match | 9.22 |
| Q10 | medium | order_status_filter, multiple_dates | PASS | exact_match | 20.04 |
| Q11 | medium | order_status_filter | PASS | exact_match | 16.02 |
| Q12 | medium | order_status_filter | PASS | exact_match | 7.39 |
| Q13 | trap_heavy | customer_grain | FAIL | value_mismatch | 20.87 |
| Q14 | trap_heavy | customer_grain, order_status_filter | PASS | exact_match | 7.89 |
| Q15 | trap_heavy | items_payments_fanout, order_status_filter | PASS | exact_match | 20.43 |
| Q16 | trap_heavy | items_payments_fanout, order_status_filter | PASS | exact_match | 19.94 |
| Q17 | trap_heavy | geolocation_explosion, order_status_filter | FAIL | sql_exec_error: function round(double precision, integer) does not exist | 31.40 |
| Q18 | trap_heavy | bilingual_category, missing_lookup_rows, order_status_filter | FAIL | value_mismatch | 15.37 |
| Q19 | trap_heavy | multiple_dates, order_status_filter | PASS | exact_match | 14.75 |
| Q20 | trap_heavy | column_typo, review_grain, order_status_filter | PASS | exact_match | 30.70 |
