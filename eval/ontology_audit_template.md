# Phase 5 — Qualitative Ontology Audit Checklist

Complete this audit right after running **Semantic Compilation** on the `olist` database in the Auto Ontology Web UI (`http://localhost:3000`).

- **Date:** YYYY-MM-DD
- **Auto Ontology commit / version:**
- **Reasoning / Extraction Model:**
- **Embedding Model:**
- **Database Mode:** `[ ] With FKs (olist)` / `[ ] Without FKs (olist_nofk)`
- **Semantic Compilation Runtime:** ___ minutes ___ seconds

---

## 1. Automated Schema & Join Discovery

| Relationship | Expected | Auto-Discovered? | Notes / Hallucinations |
|---|---|---|---|
| `olist_orders.customer_id` → `olist_customers.customer_id` | Valid 1:1 (order-level) | `[ ] Yes / [ ] No` | |
| `olist_order_items.order_id` → `olist_orders.order_id` | Valid N:1 | `[ ] Yes / [ ] No` | |
| `olist_order_items.product_id` → `olist_products.product_id` | Valid N:1 | `[ ] Yes / [ ] No` | |
| `olist_order_items.seller_id` → `olist_sellers.seller_id` | Valid N:1 | `[ ] Yes / [ ] No` | |
| `olist_order_payments.order_id` → `olist_orders.order_id` | Valid N:1 | `[ ] Yes / [ ] No` | |
| `olist_order_reviews.order_id` → `olist_orders.order_id` | Valid N:1 | `[ ] Yes / [ ] No` | |
| `olist_products.product_category_name` → `product_category_name_translation` | Valid (with missing rows!) | `[ ] Yes / [ ] No` | |
| `olist_geolocation` zip prefix joins | **Trap: M:N!** | `[ ] Flagged / [ ] Bad join / [ ] Ignored` | |

**Hallucinated or Incorrect Joins Found:**
- (list any)

---

## 2. Semantic Trap Detection (Zero-Touch)

Did Auto Ontology surface or document any of the 7 Olist traps without human help?

| Trap | Detected? | What Auto Ontology Generated |
|---|---|---|
| 1. `customer_id` (per-order) vs. `customer_unique_id` (person) | `[ ] Yes / [ ] Partial / [ ] No` | |
| 2. `order_items` × `order_payments` fan-out risk | `[ ] Yes / [ ] Partial / [ ] No` | |
| 3. `olist_geolocation` M:N zip-prefix explosion | `[ ] Yes / [ ] Partial / [ ] No` | |
| 4. `order_status` filtering for delivered revenue | `[ ] Yes / [ ] Partial / [ ] No` | |
| 5. Missing/NULL English category translations | `[ ] Yes / [ ] Partial / [ ] No` | |
| 6. Seller dispatch SLA vs. customer delivery SLA timestamps | `[ ] Yes / [ ] Partial / [ ] No` | |
| 7. Raw column typos (`lenght`) & composite review grain | `[ ] Yes / [ ] Partial / [ ] No` | |

---

## 3. UI Curation Effort (Before Arm B2 Run)

- **Time spent curating terms/rules/descriptions in UI:** ___ minutes
- **Changes made (list terms, rules, or SQL attributes added/fixed):**
  1.
  2.
  3.
- **UX friction / rough edges observed:**
  -
