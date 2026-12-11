# Auto Ontology × Olist E-Commerce — Project & Implementation Plan

## 1. What Is This Project?

This project is a structured, end-to-end **evaluation workbench** in `/Users/adeli/Documents/projects/auto-ontology` to test how effective and practically useful **[NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology)** is on an unbiased, real-world multi-table database: the **[Olist Brazilian E-Commerce Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)** (9 relational tables, ~100k orders).

Rather than relying on NVIDIA's own pre-tuned sample (`Wide World Importers`), we will:
1. Stand up the full `NVIDIA/auto-ontology` stack locally (Web UI, Text-to-SQL API, Ingestion/Semantic Compilation service, MCP server, and PostgreSQL 17 + `pgvector`).
2. Ingest Olist into PostgreSQL as a realistic enterprise analytics database.
3. Evaluate both **auto-compiled ontology quality** and **downstream Text-to-SQL accuracy** against a baseline LLM using controlled A/B testing.

---

## 2. Why Do This? (Objectives & Decision Criteria)

Building and maintaining semantic layers (dbt MetricFlow, LookML, Cube, knowledge graphs) is expensive. `NVIDIA/auto-ontology` promises to **automatically draft and compile a graph-based semantic layer** from schemas, metadata, and query history to make AI analytics more accurate and explainable.

This experiment answers four concrete questions:
1. **Ontology Quality:** Does Semantic Compilation accurately discover entity grain, join paths, and business metrics—or does it hallucinate relationships and require heavy manual cleanup?
2. **Real Accuracy Lift:** On tricky, multi-table business questions with real SQL traps, how much does Auto Ontology improve result accuracy over a plain LLM given raw table DDL?
3. **Human-in-the-Loop Leverage:** How easy is it in the Web UI to fix semantic errors (e.g., defining "net revenue" or clarifying `customer_id` vs. `customer_unique_id`), and does a small curation pass yield a big accuracy jump?
4. **Operational Overhead:** What is the latency, token/API cost, and engineering friction (setup, compile time, MCP usability) for real team adoption?

---

## 3. Dataset: Olist Brazilian E-Commerce & Its Semantic Traps

Olist consists of **9 CSV files** representing an end-to-end Brazilian marketplace (~99k orders, 2016–2018):

```mermaid
erDiagram
    olist_customers ||--o{ olist_orders : "customer_id (1:1 per order!)"
    olist_orders ||--o{ olist_order_items : "order_id (1:N)"
    olist_orders ||--o{ olist_order_payments : "order_id (1:N)"
    olist_orders ||--o{ olist_order_reviews : "order_id (1:N)"
    olist_products ||--o{ olist_order_items : "product_id (1:N)"
    olist_sellers ||--o{ olist_order_items : "seller_id (1:N)"
    product_category_name_translation ||--o{ olist_products : "product_category_name"
    olist_geolocation }o--o{ olist_customers : "zip_code_prefix (M:N trap!)"
    olist_geolocation }o--o{ olist_sellers : "zip_code_prefix (M:N trap!)"
```

### Why Olist Is an Ideal Stress Test (7 Built-In Real-World Traps)
| # | Trap Category | Specific Olist Quirk | Typical Failure Mode Without Good Semantics |
|---|---|---|---|
| 1 | **Misleading ID Grain** | `customers.customer_id` is unique *per order*; `customer_unique_id` is the actual person. | `COUNT(DISTINCT customer_id)` reports 0% repeat buyers. |
| 2 | **Multi-Fact Fan-Out** | One order can have $N$ rows in `order_items` **and** $M$ rows in `order_payments`. | Joining both tables directly multiplies rows ($N \times M$) and silently inflates GMV/payment totals. |
| 3 | **Zip Code Row Explosion** | `geolocation` has hundreds of lat/lng rows per `geolocation_zip_code_prefix`. | Direct join on zip prefix explodes row counts by 100×+. |
| 4 | **Metric Definition Ambiguity** | `order_status` includes `delivered`, `canceled`, `unavailable`, `invoiced`, `shipped`, etc. | Unfiltered revenue sums include canceled/undelivered orders; mixing `price` vs. `price + freight_value` vs. `payment_value`. |
| 5 | **Bilingual & Missing Lookups** | `products.product_category_name` is in Portuguese, contains `NULL`s, and has categories missing from the English translation table. | `INNER JOIN` to translation table silently drops orders/revenue. |
| 6 | **Multiple Date/SLA Columns** | 5 order timestamps + `order_items.shipping_limit_date`. | Confusing customer late delivery (`delivered_customer_date > estimated_delivery_date`) with seller late dispatch (`delivered_carrier_date > shipping_limit_date`). |
| 7 | **Schema Imperfections** | Source CSV typos: `product_name_lenght`, `product_description_lenght`; duplicate `review_id` across orders. | Column name hallucinations or duplicate review aggregation errors. |

---

## 4. Evaluation Methodology

### Part A — Qualitative Ontology Audit
After running Auto Ontology's **Semantic Compilation** on Olist, inspect and score:
* **Schema & Join Accuracy:** % of inferred relationships that are valid; whether it spots the `geolocation` M:N trap and `order_items` vs. `order_payments` fan-out.
* **Semantic Term Coverage:** Quality of auto-generated business entities, descriptions, and metric definitions.
* **Curation Effort:** Time (in minutes) and number of edits needed in the Web UI to make the ontology production-trustworthy.

### Part B — Controlled A/B Text-to-SQL Benchmark (20 Questions)
We will author **`eval/questions.yaml`** containing **20 realistic business questions** with verified ground-truth SQL, grouped into:
* **5 Easy** (single-table or simple 1-hop aggregations)
* **7 Medium** (multi-table joins, date windows, English category translation, status filters)
* **8 Trap-Heavy** (repeat customer rate via `customer_unique_id`, revenue avoiding Items×Payments fan-out, seller SLA vs. delivery SLA, geo-aggregated regional metrics without zip explosion, missing category translations)

We will test **3 arms** using the **same underlying LLM** for fairness:
1. **Arm A — Baseline (Raw DDL):** LLM given only `CREATE TABLE` schemas + brief table row counts (no ontology).
2. **Arm B1 — Auto Ontology (Zero-Touch):** Auto-compiled semantic layer right after ingestion, with zero manual edits.
3. **Arm B2 — Auto Ontology (Lightly Curated):** Same stack after spending ≤30 minutes in the UI fixing obvious definitions/traps (and optionally seeding 3–5 verified SQL examples).

### Scoring Metrics
| Metric | Definition |
|---|---|
| **Execution Accuracy (EX)** | % of generated SQL queries whose result set matches ground-truth SQL (within numeric tolerance). |
| **Valid SQL Rate** | % of queries that execute cleanly on PostgreSQL without syntax/column errors. |
| **Trap Avoidance Rate** | % of the 8 Trap-Heavy questions solved without fan-out, wrong ID grain, or dropped NULLs. |
| **End-to-End Latency & Cost** | Median response time (seconds) and approximate API token usage per question. |

> [!TIP]
> **Optional Ablation (High Signal):** Load Olist into a second database schema **without explicit `FOREIGN KEY` constraints** (matching many real-world data warehouses like BigQuery/Snowflake/Databricks) to see how well Auto Ontology infers joins from column names and data distributions alone.

---

## 5. Project Structure

Everything lives cleanly under `/Users/adeli/Documents/projects/auto-ontology`, separating our `uv`-managed experiment harness from NVIDIA's upstream repo:

```text
/Users/adeli/Documents/projects/auto-ontology/
├── IMPLEMENTATION_PLAN.md       # This blueprint & runbook
├── pyproject.toml               # uv-managed Python project (data + eval harness)
├── .venv/                       # uv virtual environment (Python 3.12)
├── .env                         # Local secrets for eval scripts (gitignored)
├── upstream/                    # Cloned NVIDIA/auto-ontology repository
│   └── .env                     # Auto Ontology stack config (Docker Compose)
├── data/
│   └── raw/olist/               # 9 downloaded Olist CSV files
├── scripts/
│   ├── fetch_olist.py           # Downloads Olist dataset via kagglehub (or imports local zip)
│   ├── load_olist_pg.py         # Creates `olist` Postgres DB, tables, types, PK/FKs & loads CSVs
│   ├── verify_olist.py          # Row-count & sanity checks on loaded Postgres tables
│   └── run_ab_eval.py           # Runs Arm A vs Arm B1/B2 against eval/questions.yaml
└── eval/
    ├── questions.yaml           # 20 curated business questions + ground-truth SQL + trap tags
    └── results/                 # Timestamped JSON/Markdown comparison scorecards
```

---

## 6. Requirements & Prerequisites

### System Tools (Checked on Your Mac)
| Requirement | Status on This Machine | Purpose |
|---|---|---|
| `git` | Installed (`2.54.0`) | Clone `NVIDIA/auto-ontology` |
| `python3` | Installed (`3.12.4`) | Matches 3.12/3.13 requirement |
| `uv` | Installed (`0.13.9`) | Fast venv & Python dependency management |
| `docker` / Compose | Installed *(verify daemon is running)* | Run Auto Ontology UI, FastAPI services, MCP & Postgres 17 + `pgvector` |
| `node` | Installed (`v26.14.0`) | Only needed for non-Docker frontend dev |
| `pnpm` | Not installed *(optional)* | Only needed if modifying frontend outside Docker |

### Credentials Needed Before Execution
1. **LLM + Embedding API Key** (for Auto Ontology and the Baseline arm):
   * **Recommended:** NVIDIA API Key (`nvapi-...`) from [build.nvidia.com](https://build.nvidia.com) — works out-of-the-box with default NIM model triplets.
   * **Alternatives:** OpenAI (`api.openai.com/v1`), Gemini OpenAI-compatible endpoint, or local Ollama (`http://localhost:11434/v1`).
2. **Olist Data Access** (pick one):
   * **Kaggle API credentials** (`~/.kaggle/kaggle.json` or `KAGGLE_USERNAME`/`KAGGLE_KEY` / `kagglehub` login) for automated download, **or**
   * **Manual download** of the ZIP from [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) placed into `data/raw/olist/`.

### Python Dependencies (Installed via `uv`)
* `kagglehub` — Automated dataset download
* `psycopg[binary]` & `sqlalchemy` — Fast `COPY` ingestion into PostgreSQL and SQL evaluation
* `pandas` — Data profiling & result-set comparison
* `pyyaml` — Benchmark question definitions
* `openai` — OpenAI-compatible client for Arm A baseline (works with NVIDIA NIM, OpenAI, Gemini, or Ollama)
* `httpx` — Querying Auto Ontology's backend API / MCP during automated evaluation
* `python-dotenv` & `rich` — Config loading & clean CLI reports

---

## 7. Step-by-Step Implementation Plan

### Phase 1: Initialize Project & `uv` Virtual Environment
1. Initialize the workspace (`pyproject.toml`, `.gitignore`, folder layout `data/`, `scripts/`, `eval/`).
2. Create a Python 3.12 virtual environment and install dependencies using `uv`:
   ```bash
   uv init --no-readme --python 3.12
   uv venv
   uv add kagglehub "psycopg[binary]" sqlalchemy pandas pyyaml openai httpx python-dotenv rich
   ```

### Phase 2: Acquire & Inspect the Olist Dataset
1. Write `scripts/fetch_olist.py` supporting both automated download via `kagglehub.dataset_download("olistbr/brazilian-ecommerce")` and a `--zip-path` fallback if you download the archive manually.
2. Verify all 9 CSV files exist in `data/raw/olist/` and print row counts, null rates, and primary/foreign key anomalies (e.g., duplicate zip prefixes in geolocation, missing English category translations).

### Phase 3: Clone & Launch `NVIDIA/auto-ontology`
1. Clone the repository into `upstream/`:
   ```bash
   git clone https://github.com/NVIDIA/auto-ontology.git upstream
   ```
2. Inspect `upstream/.env.example` and `upstream/docker-compose.yml` to verify exact service names, ports (`3000` UI, `3001` API, `3002` Ingestion, `3003` MCP), and PostgreSQL connection details.
3. Copy `upstream/.env.example` → `upstream/.env`, generate `AUTH_SECRET` (`openssl rand -base64 32`), configure your chosen LLM/embedding provider triplet and admin login credentials.
4. Start the stack:
   ```bash
   cd upstream && docker compose up -d --wait
   ```
5. Verify health of UI (`http://localhost:3000`) and backend services.

### Phase 4: Load Olist into PostgreSQL & Connect to Auto Ontology
1. Create a dedicated `olist` database inside the running PostgreSQL container (keeping it cleanly isolated from Auto Ontology's internal catalog/vector tables).
2. Write and run `scripts/load_olist_pg.py`:
   * Creates properly typed tables (`TIMESTAMP`, `NUMERIC(10,2)`, `INTEGER`, `TEXT`) for all 9 Olist CSVs.
   * Bulk loads via PostgreSQL `COPY` (completes in a few seconds even for the ~1M-row geolocation table).
   * Adds primary keys, indexes, and foreign key constraints where valid (with a `--no-fks` flag for the optional schema ablation test).
3. Run `scripts/verify_olist.py` to confirm row counts and referential integrity.
4. Register `postgres://<user>:<pass>@<pg-host>:5432/olist` in Auto Ontology (via the Web UI Settings or `CONNECTION_STRINGS` in `upstream/.env`).

### Phase 5: Run Semantic Compilation & Qualitative Ontology Audit
1. Sign in to the Web UI at `http://localhost:3000`.
2. Enable **Semantic Compilation** for the `olist` data source and track compilation time + logs.
3. Inspect the compiled **Data Catalog & Ontology Graph** and document findings in `eval/ontology_audit.md`:
   * Entities & column descriptions generated
   * Join paths inferred (and any missed/incorrect joins)
   * Whether any of the 7 Olist traps were detected automatically
4. Test interactive questions in the **Web UI Chat** to inspect step-by-step reasoning and generated SQL.

### Phase 6: Author & Validate the 20-Question Benchmark (`eval/questions.yaml`)
1. Write 20 business questions (5 Easy, 7 Medium, 8 Trap-Heavy) with reference SQL queries and trap tags.
2. Execute all 20 ground-truth SQL queries against the `olist` PostgreSQL database to guarantee every reference query executes cleanly and returns expected non-empty results.

### Phase 7: Run Controlled A/B Benchmark & Produce Verdict Report
1. Build `scripts/run_ab_eval.py` to run all 20 questions across:
   * **Arm A:** Baseline LLM (raw DDL prompt)
   * **Arm B1:** Auto Ontology (zero-touch compiled ontology)
   * **Arm B2:** Auto Ontology (after ≤30 min UI curation of key Olist rules)
2. Compare result sets automatically against ground truth, log SQL errors and failure categories (fan-out, wrong grain, bad filter, syntax error), and write a final scorecard report to `eval/results/summary.md` answering whether `NVIDIA/auto-ontology` is worth adopting for your use cases.
