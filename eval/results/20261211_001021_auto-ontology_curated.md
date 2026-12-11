# Evaluation Scorecard — `auto-ontology` (curated)

- **Timestamp:** 20261211_001021
- **Database:** `olist`
- **Model / Endpoint:** `http://localhost:3001 (target_db=olist)`
- **Execution Accuracy (EX):** **17/20 (85.0%)**
- **Valid SQL Rate:** **19/20 (95.0%)**
- **Trap-Heavy Avoidance:** **6/8 (75.0%)**
- **Median Latency:** **32.69s**

## Per-Question Results

| ID | Tier | Traps | Pass | Reason | Latency (s) |
|---|---|---|---|---|---:|
| Q01 | easy | - | PASS | exact_match | 6.69 |
| Q02 | easy | - | PASS | exact_match | 13.51 |
| Q03 | easy | - | PASS | exact_match | 46.33 |
| Q04 | easy | - | PASS | exact_match | 49.38 |
| Q05 | easy | - | PASS | exact_match | 20.89 |
| Q06 | medium | order_status_filter | PASS | exact_match | 42.26 |
| Q07 | medium | order_status_filter, bilingual_category | PASS | exact_match | 13.72 |
| Q08 | medium | order_status_filter, multiple_dates | FAIL | no_sql_generated | 113.95 |
| Q09 | medium | order_status_filter | PASS | exact_match | 32.80 |
| Q10 | medium | order_status_filter, multiple_dates | PASS | exact_match | 25.16 |
| Q11 | medium | order_status_filter | PASS | exact_match | 21.92 |
| Q12 | medium | order_status_filter | PASS | exact_match | 26.93 |
| Q13 | trap_heavy | customer_grain | PASS | exact_match | 40.78 |
| Q14 | trap_heavy | customer_grain, order_status_filter | PASS | exact_match | 32.69 |
| Q15 | trap_heavy | items_payments_fanout, order_status_filter | FAIL | value_mismatch | 35.04 |
| Q16 | trap_heavy | items_payments_fanout, order_status_filter | PASS | exact_match | 32.39 |
| Q17 | trap_heavy | geolocation_explosion, order_status_filter | FAIL | value_mismatch | 135.47 |
| Q18 | trap_heavy | bilingual_category, missing_lookup_rows, order_status_filter | PASS | exact_match | 21.29 |
| Q19 | trap_heavy | multiple_dates, order_status_filter | PASS | exact_match | 21.81 |
| Q20 | trap_heavy | column_typo, review_grain, order_status_filter | PASS | exact_match | 37.19 |
