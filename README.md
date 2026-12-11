# NVIDIA Auto Ontology × Olist E-Commerce Experiment

An independent, hands-on evaluation of **[NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology)** on the **[Olist Brazilian E-Commerce Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)** (9 relational tables, ~99k orders).

Instead of relying on NVIDIA's pre-tuned sample (`Wide World Importers`), this repo provides:
- Automated Olist dataset download & profiling (`scripts/fetch_olist.py`)
- Fast PostgreSQL schema creation & `COPY` loader with an optional `--no-fks` ablation (`scripts/load_olist_pg.py`)
- Live data verification highlighting 7 real-world SQL/semantic traps (`scripts/verify_olist.py`)
- A 20-question ground-truth Text-to-SQL benchmark (`eval/questions.yaml`)
- A controlled A/B evaluation harness comparing **Baseline LLM (raw DDL)** vs. **Auto Ontology** (`scripts/run_ab_eval.py`)

See [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) for the full methodology, Olist ER diagram, semantic traps, and 7-phase runbook.

---

## Quick Start

### 1. Set Up Python Environment (`uv`)
```bash
uv sync
```

### 2. Clone & Launch `NVIDIA/auto-ontology`
```bash
git clone https://github.com/NVIDIA/auto-ontology.git upstream
cp upstream/.env.example upstream/.env
# Edit upstream/.env: set DEFAULT_MODELS_API_KEY, AUTH_SECRET, and admin credentials
cd upstream && docker compose up -d --wait
```

### 3. Download & Load Olist Data into PostgreSQL
```bash
# Option A: Automated via Kaggle credentials
uv run python scripts/fetch_olist.py --profile

# Option B: Manual ZIP downloaded from Kaggle
uv run python scripts/fetch_olist.py --zip-path ~/Downloads/archive.zip --profile

# Load into Postgres (creates the `olist` database by default)
cp .env.example .env
uv run python scripts/load_olist_pg.py
uv run python scripts/verify_olist.py
```

### 4. Compile Ontology & Run Evaluation
1. Open the Auto Ontology Web UI at `http://localhost:3000`.
2. Connect your `olist` PostgreSQL database and enable **Semantic Compilation**.
3. Complete the audit checklist in `eval/ontology_audit_template.md`.
4. Validate ground-truth SQL and run the A/B benchmark:
```bash
uv run python scripts/verify_questions.py
uv run python scripts/run_ab_eval.py --arm baseline
uv run python scripts/run_ab_eval.py --arm auto-ontology --label zero-touch
```
