# NVIDIA Auto Ontology × Olist E-Commerce — Final A/B Verdict

**Experiment Date:** 2026-12-10  
**Dataset:** Olist Brazilian E-Commerce (9 PostgreSQL tables, ~1.55M rows, 7 built-in semantic traps)  
**Model (Both Arms):** `nvidia/nemotron-3.5-lightning-30b-a3b` via NVIDIA NIM (`integrate.api.nvidia.com/v1`)  
**Benchmark:** 20 curated questions (`eval/questions.yaml`: 5 Easy, 7 Medium, 8 Trap-Heavy)

---

## 1. Headline Scorecard

| Metric | Arm A: Baseline (Raw DDL) | Arm B: Auto Ontology (Curated*) | Delta |
|---|---:|---:|---:|
| **Execution Accuracy (EX)** | **15 / 20 (75.0%)** | **17 / 20 (85.0%)** | **+10.0 pts (+2)** |
| **Easy Tier (Q01–Q05)** | 5 / 5 (100%) | 5 / 5 (100%) | 0 |
| **Medium Tier (Q06–Q12)** | 5 / 7 (71.4%) | 6 / 7 (85.7%) | **+14.3 pts (+1)** |
| **Trap-Heavy Tier (Q13–Q20)** | 5 / 8 (62.5%) | 6 / 8 (75.0%) | **+12.5 pts (+1)** |
| **Valid Executable SQL** | 18 / 20 (90.0%) | 19 / 20 (95.0%; 0 syntax errors) | **+5.0 pts** |
| **Total Runtime (20 Qs)** | **4m 31s** | **12m 54s** | **2.9× slower** |
| **Median Latency / Question** | **~13.3s** | **~32.6s** | **~2.5× slower** |

*\*Arm B includes the compiled semantic layer + the Custom Prompt & Glossary entries added in `/settings/semantic-input`. In an interactive Zero-Touch test before curation, Auto Ontology failed Trap 1 (`Q13`: returned `0` repeat buyers instead of `2,997`) and left `product_category_name_translation` and `olist_geolocation` as disconnected orphan nodes in Exploration.*

---

## 2. Question-by-Question Divergence Analysis

| ID | Tier | Baseline (Arm A) | Auto Ontology (Arm B) | Root Cause |
|---|---|---|---|---|
| **Q07** | Medium | FAIL (0 rows) | **PASS** | **Arm B Win:** Arm A guessed `order_status = 'Delivered'` (wrong case); Auto Ontology knew `'delivered'` is lowercase from catalog/semantic context. |
| **Q13** | Trap-Heavy | FAIL (`0` repeat buyers) | **PASS** (`2,997` / `3.12%`) | **Arm B Win (Curation):** Arm A (and zero-touch Auto Ontology!) grouped by `customer_id`; curated Custom Prompt + Glossary fixed it to `customer_unique_id`. |
| **Q18** | Trap-Heavy | FAIL (all statuses) | **PASS** | **Arm B Win:** Arm A forgot to join `olist_orders` and filter `order_status = 'delivered'`; Auto Ontology applied both the status filter and `LEFT JOIN`. |
| **Q15** | Trap-Heavy | **PASS** | FAIL (`MIN(freight_value)`) | **Arm B Regression:** Auto Ontology avoided Items×Payments fan-out, but mistakenly aggregated freight with `MIN(freight_value)` instead of `SUM(freight_value)`. |
| **Q08** | Medium | FAIL (PG syntax error) | FAIL (`no_sql_generated`, 114s) | **Both Fail:** Arm A hit `interval / interval` Postgres error; Auto Ontology retried for ~2 min and aborted without returning SQL. |
| **Q17** | Trap-Heavy | FAIL (`round(double, int)`) | FAIL (unweighted zip avg, 135s) | **Both Fail:** Arm A crashed on `ROUND(double precision, 4)`; Auto Ontology fixed Postgres casting and avoided the 151× explosion, but deduplicated `(state, zip)` before averaging instead of weighting by delivered orders. |

---

## 3. Honest Verdict: How Effective & Useful Is `NVIDIA/auto-ontology`?

### What Works Really Well
1. **Self-correcting SQL execution loop:** Auto Ontology produced **zero PostgreSQL syntax errors** (vs. 2 syntax crashes in raw one-shot prompting) and caught case-sensitive filter values like `'delivered'` (`Q07`).
2. **Human-in-the-loop curation genuinely works:** Adding a concise Custom Prompt + Glossary in `/settings/semantic-input` immediately flipped `Q13` from a silent `0%` bug to the exact `2,997` (`3.12%`) truth and lifted overall accuracy to **85%**.
3. **Full-stack packaging:** Out-of-the-box Next.js UI, FastAPI backend, `pgvector` catalog, Better Auth/RBAC, and MCP server (`:3003`) make it far more complete than a raw script or notebook prototype.

### Real Limitations Found
1. **Zero-touch magic has clear limits:** Without manual curation, Semantic Compilation **did not** catch the `customer_id` vs. `customer_unique_id` grain trap, and **missed undeclared joins** — leaving `product_category_name_translation` (an exact-name PK match!) and `olist_geolocation` as disconnected orphan nodes in Exploration.
2. **No direct UI "draw/add join" editor:** Fixing missing graph relationships requires Model Import/Export JSON (`semantic_fks`), Custom Prompts, or verified SQL Attributes rather than clicking two tables in Exploration.
3. **Latency & failure tail:** Nearly **3× slower** than raw prompting (~33s median, 114s–135s tail on hard queries like Q08/Q17), and subtle metric-grain hallucinations (`MIN(freight_value)` on Q15) can still slip through.

### Bottom Line
`NVIDIA/auto-ontology` is **genuinely useful as a managed semantic/Text-to-SQL platform when paired with light human curation** (domain prompts, glossary, certified descriptions, and SQL attributes) — especially if you want a UI + MCP server over multi-table databases with strict FKs. However, **do not expect zero-touch compilation alone** to eliminate subtle business-grain traps or infer every missing foreign key in warehouse-style schemas.
