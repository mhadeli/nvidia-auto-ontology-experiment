# NVIDIA Auto Ontology × Olist E-Commerce Experiment

An independent, hands-on evaluation of **[NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology)** on the **[Olist Brazilian E-Commerce Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)** (9 relational tables, ~99k orders).

Instead of relying on NVIDIA's pre-tuned sample (`Wide World Importers`), this repo provides:
- Automated Olist dataset download & profiling (`scripts/fetch_olist.py`)
- Fast PostgreSQL schema creation & `COPY` loader with an optional `--no-fks` ablation (`scripts/load_olist_pg.py`)
- Live data verification highlighting 7 real-world SQL/semantic traps (`scripts/verify_olist.py`)
- A 20-question ground-truth Text-to-SQL benchmark (`eval/questions.yaml`)
- A controlled A/B evaluation harness comparing **Baseline LLM (raw DDL)** vs. **Auto Ontology** (`scripts/run_ab_eval.py`)

See [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) for the full methodology, Olist ER diagram, semantic traps, and 7-phase runbook, and [eval/results/ab_verdict_summary.md](./eval/results/ab_verdict_summary.md) for the full A/B benchmark analysis.

---

## Demo Video

> **TODO:** Replace the placeholder below with your walkthrough recording (Web UI catalog, Exploration graph, Semantic Input curation, and Chat before/after Trap 1).
>
> **Easiest way on GitHub:** Edit `README.md` directly in the GitHub web UI and drag-and-drop your `.mp4` or `.mov` file into the editor — GitHub automatically uploads and renders an inline video player (`https://github.com/user-attachments/assets/...`).
>
> *(Alternatively, link a YouTube/Loom recording or place a short GIF/screenshot in `docs/media/`.)*

<!-- Paste GitHub-hosted video URL below on its own line once uploaded: -->
`[Demo Video Coming Soon]`

---

## Key Results (`nvidia/nemotron-3.5-lightning-30b-a3b`, 20 Questions)

| Metric | Arm A: Baseline (Raw DDL) | Arm B: Auto Ontology (Curated) | Delta |
|---|---:|---:|---:|
| **Execution Accuracy (EX)** | 15 / 20 (**75.0%**) | 17 / 20 (**85.0%**) | **+10.0 pts** |
| **Trap-Heavy Tier (8 Qs)** | 5 / 8 (62.5%) | 6 / 8 (75.0%) | **+12.5 pts** |
| **Valid Executable SQL** | 18 / 20 (90.0%) | 19 / 20 (95.0%; 0 syntax errors) | **+5.0 pts** |
| **Total Runtime (20 Qs)** | 4m 31s | 12m 54s | 2.9× slower |

**Main takeaways:**
- **Zero-touch compilation is not magic:** Out of the box, Auto Ontology missed undeclared joins (`product_category_name_translation` and `olist_geolocation` stayed orphaned in Exploration) and fell into the `customer_id` vs. `customer_unique_id` grain trap (`0` repeat buyers instead of `2,997`).
- **Light human curation pays off:** Adding domain rules and glossary entries in **Settings → Semantic Input** fixed the grain trap (`2,997 / 96,096 = 3.12%` exact match), eliminated PostgreSQL syntax crashes, and delivered a **+10% accuracy lift** over raw-DDL prompting — at the cost of ~2.5–3× higher query latency.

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
2. Confirm `olist` is connected under **Settings → Connections** and enable **Semantic Compilation** under **Settings → Management**.
3. Complete the audit checklist in `eval/ontology_audit_template.md` (and optionally add Custom Prompts/Glossary entries in **Settings → Semantic Input**).
4. Validate ground-truth SQL and run the A/B benchmark:
```bash
uv run python scripts/verify_questions.py
uv run python scripts/run_ab_eval.py --arm baseline --label nemotron
uv run python scripts/run_ab_eval.py --arm auto-ontology --label curated
```
