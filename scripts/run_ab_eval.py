#!/usr/bin/env python3
"""Controlled A/B Text-to-SQL benchmark harness for NVIDIA Auto Ontology vs. Raw-DDL Baseline.

Arms:
  - baseline:      Queries an OpenAI-compatible LLM using live PostgreSQL CREATE TABLE DDL
                   and table row counts (no ontology).
  - auto-ontology: Queries NVIDIA Auto Ontology's stateless SSE chat endpoint
                   (`POST /api/chat/completions`) and extracts its generated SQL.

Both arms' generated SQL is executed against the same PostgreSQL `olist` database and
compared against the verified ground-truth SQL in `eval/questions.yaml`.

Usage:
    # Run Arm A (Raw-DDL Baseline)
    uv run python scripts/run_ab_eval.py --arm baseline --label nemotron

    # Run Arm B1 (Auto Ontology zero-touch)
    uv run python scripts/run_ab_eval.py --arm auto-ontology --label zero-touch

    # Run a quick subset of questions
    uv run python scripts/run_ab_eval.py --arm baseline --ids Q01,Q13,Q15

    # Compare two saved JSON result files side-by-side
    uv run python scripts/run_ab_eval.py --compare eval/results/runA.json eval/results/runB.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import psycopg
import yaml
from dotenv import load_dotenv
from openai import OpenAI
from rich.console import Console
from rich.table import Table

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUESTIONS = PROJECT_ROOT / "eval" / "questions.yaml"
DEFAULT_RESULTS_DIR = PROJECT_ROOT / "eval" / "results"
console = Console()


# ---------------------------------------------------------------------------
# PostgreSQL helpers & result comparison
# ---------------------------------------------------------------------------
def get_pg_conn(args: argparse.Namespace) -> psycopg.Connection:
    return psycopg.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        dbname=args.database,
    )


def introspect_ddl(conn: psycopg.Connection, schema: str = "public") -> str:
    """Build a clean CREATE TABLE DDL summary (columns, PKs, FKs, row counts) for Arm A."""
    lines: list[str] = []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = %s AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """,
            (schema,),
        )
        tables = [r[0] for r in cur.fetchall()]

        for tbl in tables:
            cur.execute(
                """
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
                """,
                (schema, tbl),
            )
            cols = cur.fetchall()

            cur.execute(f"SELECT COUNT(*) FROM {schema}.{tbl}")
            (row_cnt,) = cur.fetchone()

            lines.append(f"-- Table: {tbl} (~{row_cnt:,} rows)")
            lines.append(f"CREATE TABLE {tbl} (")
            col_strs = []
            for col_name, dtype, nullable in cols:
                null_str = "" if nullable == "YES" else " NOT NULL"
                col_strs.append(f"  {col_name} {dtype}{null_str}")
            lines.append(",\n".join(col_strs))
            lines.append(");\n")

        cur.execute(
            """
            SELECT
              tc.table_name,
              kcu.column_name,
              ccu.table_name AS foreign_table_name,
              ccu.column_name AS foreign_column_name
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage AS ccu
              ON ccu.constraint_name = tc.constraint_name
             AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = %s
            ORDER BY tc.table_name, kcu.column_name
            """,
            (schema,),
        )
        fks = cur.fetchall()
        if fks:
            lines.append("-- Foreign Keys:")
            for tbl, col, ftbl, fcol in fks:
                lines.append(f"-- {tbl}.{col} -> {ftbl}.{fcol}")

    return "\n".join(lines)


def execute_sql(conn: psycopg.Connection, query: str) -> tuple[list[str], list[tuple[Any, ...]]]:
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '30s'")
        cur.execute(query)
        cols = [d.name for d in (cur.description or [])]
        rows = cur.fetchall()
    conn.rollback()  # read-only hygiene
    return cols, rows


def _norm_val(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (decimal.Decimal, float, int)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    return str(v).strip()


def _cell_equal(a: Any, b: Any, tol: float = 0.02) -> bool:
    na, nb = _norm_val(a), _norm_val(b)
    if na is None and nb is None:
        return True
    if na is None or nb is None:
        return False
    if isinstance(na, float) and isinstance(nb, float):
        return math.isclose(na, nb, rel_tol=1e-3, abs_tol=tol)
    return str(na).casefold() == str(nb).casefold()


def results_match(
    ref_rows: list[tuple[Any, ...]],
    cand_rows: list[tuple[Any, ...]],
    tol: float = 0.02,
) -> tuple[bool, str]:
    """Compare result sets (row-order tolerant if row counts match, value-based)."""
    if len(ref_rows) != len(cand_rows):
        return False, f"row_count_mismatch (expected {len(ref_rows)}, got {len(cand_rows)})"
    if not ref_rows:
        return True, "both_empty"
    if len(ref_rows[0]) != len(cand_rows[0]):
        return (
            False,
            f"col_count_mismatch (expected {len(ref_rows[0])}, got {len(cand_rows[0])})",
        )

    # First check exact row order
    exact = all(
        all(_cell_equal(a, b, tol=tol) for a, b in zip(r1, r2))
        for r1, r2 in zip(ref_rows, cand_rows)
    )
    if exact:
        return True, "exact_match"

    # Fall back to order-insensitive multiset matching
    unmatched = list(cand_rows)
    for r1 in ref_rows:
        found_idx = None
        for idx, r2 in enumerate(unmatched):
            if all(_cell_equal(a, b, tol=tol) for a, b in zip(r1, r2)):
                found_idx = idx
                break
        if found_idx is None:
            return False, "value_mismatch"
        unmatched.pop(found_idx)
    return True, "unordered_match"


# ---------------------------------------------------------------------------
# Arm A: Raw-DDL Baseline LLM
# ---------------------------------------------------------------------------
def extract_sql_from_text(text: str) -> str:
    fenced = re.findall(r"```(?:sql)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        return fenced[-1].strip()
    return text.strip()


def run_baseline_question(
    client: OpenAI,
    model: str,
    ddl: str,
    question: str,
) -> dict[str, Any]:
    system_prompt = (
        "You are an expert PostgreSQL analyst. Given the database schema below, write a "
        "single valid read-only PostgreSQL SELECT query that accurately answers the user's "
        "question. Return ONLY the SQL query inside a ```sql ... ``` code block, with no "
        "extra explanation.\n\n"
        f"{ddl}"
    )
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=model,
        temperature=0.0,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ],
    )
    latency_s = time.perf_counter() - t0
    raw = resp.choices[0].message.content or ""
    usage = getattr(resp, "usage", None)
    return {
        "sql": extract_sql_from_text(raw),
        "raw_response": raw,
        "latency_s": round(latency_s, 2),
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "error": None,
    }


# ---------------------------------------------------------------------------
# Arm B: NVIDIA Auto Ontology Stateless SSE API
# ---------------------------------------------------------------------------
def run_auto_ontology_question(
    api_url: str,
    target_db: str | None,
    question: str,
    timeout_s: float = 180.0,
) -> dict[str, Any]:
    endpoint = f"{api_url.rstrip('/')}/api/chat/completions"
    payload: dict[str, Any] = {
        "question": question,
        "prediction": False,
    }
    if target_db:
        payload["target_db"] = target_db

    t0 = time.perf_counter()
    last_sql: str | None = None
    answer_text: str | None = None
    error_msg: str | None = None
    steps: list[str] = []

    try:
        with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10.0)) as client:
            with client.stream("POST", endpoint, json=payload) as resp:
                if resp.status_code != 200:
                    body = resp.read().decode("utf-8", errors="replace")
                    return {
                        "sql": None,
                        "raw_response": body,
                        "latency_s": round(time.perf_counter() - t0, 2),
                        "steps": steps,
                        "error": f"HTTP {resp.status_code}: {body[:300]}",
                    }
                for line in resp.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[len("data:") :].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type")
                    if etype == "step":
                        steps.append(str(event.get("label") or event.get("node") or ""))
                    elif etype == "sql":
                        sql_str = (event.get("sql") or "").strip()
                        if sql_str:
                            last_sql = sql_str
                    elif etype == "result":
                        ans = event.get("answer") or {}
                        answer_text = str(ans.get("response") or "")
                        if ans.get("sql_code"):
                            last_sql = str(ans["sql_code"]).strip()
                    elif etype == "error":
                        error_msg = str(event.get("message") or "Unknown SSE error")
    except Exception as exc:
        error_msg = str(exc)

    return {
        "sql": last_sql,
        "raw_response": answer_text,
        "latency_s": round(time.perf_counter() - t0, 2),
        "steps": steps,
        "error": error_msg,
    }


# ---------------------------------------------------------------------------
# Reporting & Comparison
# ---------------------------------------------------------------------------
def build_markdown_report(run_data: dict[str, Any]) -> str:
    meta = run_data["meta"]
    results = run_data["results"]

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    valid_sql = sum(1 for r in results if r["sql_executed"])
    trap_qs = [r for r in results if r["tier"] == "trap_heavy"]
    trap_passed = sum(1 for r in trap_qs if r["passed"])
    latencies = sorted(r["latency_s"] for r in results if r.get("latency_s") is not None)
    med_lat = latencies[len(latencies) // 2] if latencies else 0.0

    lines = [
        f"# Evaluation Scorecard — `{meta['arm']}` ({meta['label']})",
        "",
        f"- **Timestamp:** {meta['timestamp']}",
        f"- **Database:** `{meta['database']}`",
        f"- **Model / Endpoint:** `{meta['target']}`",
        f"- **Execution Accuracy (EX):** **{passed}/{total} ({100.0 * passed / max(total, 1):.1f}%)**",
        f"- **Valid SQL Rate:** **{valid_sql}/{total} ({100.0 * valid_sql / max(total, 1):.1f}%)**",
        f"- **Trap-Heavy Avoidance:** **{trap_passed}/{len(trap_qs)} ({100.0 * trap_passed / max(len(trap_qs), 1):.1f}%)**",
        f"- **Median Latency:** **{med_lat:.2f}s**",
        "",
        "## Per-Question Results",
        "",
        "| ID | Tier | Traps | Pass | Reason | Latency (s) |",
        "|---|---|---|---|---|---:|",
    ]
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        traps = ", ".join(r["traps"]) if r["traps"] else "-"
        lines.append(
            f"| {r['id']} | {r['tier']} | {traps} | {status} | {r['reason']} | {r['latency_s']:.2f} |"
        )
    return "\n".join(lines) + "\n"


def compare_runs(path_a: Path, path_b: Path) -> None:
    a = json.loads(path_a.read_text(encoding="utf-8"))
    b = json.loads(path_b.read_text(encoding="utf-8"))
    map_a = {r["id"]: r for r in a["results"]}
    map_b = {r["id"]: r for r in b["results"]}

    label_a = f"{a['meta']['arm']} ({a['meta']['label']})"
    label_b = f"{b['meta']['arm']} ({b['meta']['label']})"

    tbl = Table(title=f"A/B Comparison: {label_a} vs. {label_b}")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Tier")
    tbl.add_column(label_a, justify="center")
    tbl.add_column(label_b, justify="center")
    tbl.add_column("Delta")

    all_ids = list(dict.fromkeys([*map_a.keys(), *map_b.keys()]))
    wins_b = wins_a = ties_pass = ties_fail = 0
    for qid in all_ids:
        ra, rb = map_a.get(qid), map_b.get(qid)
        pa = bool(ra and ra["passed"])
        pb = bool(rb and rb["passed"])
        tier = (ra or rb)["tier"]
        sa = "[green]PASS[/green]" if pa else "[red]FAIL[/red]"
        sb = "[green]PASS[/green]" if pb else "[red]FAIL[/red]"
        if pb and not pa:
            delta = "[bold green]+B WIN[/bold green]"
            wins_b += 1
        elif pa and not pb:
            delta = "[bold red]-B REGRESSION[/bold red]"
            wins_a += 1
        elif pa and pb:
            delta = "[dim]both pass[/dim]"
            ties_pass += 1
        else:
            delta = "[yellow]both fail[/yellow]"
            ties_fail += 1
        tbl.add_row(qid, tier, sa, sb, delta)

    console.print(tbl)
    console.print(
        f"\n[bold]Summary:[/bold] {label_a} = {sum(1 for r in a['results'] if r['passed'])}/{len(a['results'])} | "
        f"{label_b} = {sum(1 for r in b['results'] if r['passed'])}/{len(b['results'])} | "
        f"B wins={wins_b}, B regressions={wins_a}, both pass={ties_pass}, both fail={ties_fail}"
    )


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(description="Run A/B Text-to-SQL evaluation.")
    parser.add_argument("--arm", choices=["baseline", "auto-ontology"])
    parser.add_argument("--label", default="default", help="Short tag for this run (e.g., zero-touch, curated).")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--ids", default=None, help="Comma-separated question IDs to run (e.g., Q01,Q13,Q15).")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("RUN_A_JSON", "RUN_B_JSON"))

    # Postgres config
    parser.add_argument("--host", default=os.getenv("OLIST_PG_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OLIST_PG_PORT", "5432")))
    parser.add_argument("--user", default=os.getenv("OLIST_PG_USER", "postgres"))
    parser.add_argument("--password", default=os.getenv("OLIST_PG_PASSWORD", "change-me"))
    parser.add_argument("--database", default=os.getenv("OLIST_PG_DB", "olist"))

    # Arm A config
    parser.add_argument("--llm-base-url", default=os.getenv("BASELINE_LLM_BASE_URL"))
    parser.add_argument("--llm-api-key", default=os.getenv("BASELINE_LLM_API_KEY"))
    parser.add_argument("--llm-model", default=os.getenv("BASELINE_LLM_MODEL"))

    # Arm B config
    parser.add_argument("--ao-api-url", default=os.getenv("AUTO_ONTOLOGY_API_URL", "http://localhost:3001"))
    parser.add_argument("--ao-target-db", default=os.getenv("AUTO_ONTOLOGY_TARGET_DB", "olist"))
    args = parser.parse_args()

    if args.compare:
        compare_runs(args.compare[0], args.compare[1])
        return

    if not args.arm:
        parser.error("Provide --arm baseline|auto-ontology or --compare RUN_A RUN_B.")

    all_questions = yaml.safe_load(args.questions.read_text(encoding="utf-8"))["questions"]
    if args.ids:
        wanted = {x.strip().upper() for x in args.ids.split(",") if x.strip()}
        questions = [q for q in all_questions if q["id"].upper() in wanted]
    else:
        questions = all_questions

    conn = get_pg_conn(args)
    ddl = introspect_ddl(conn) if args.arm == "baseline" else ""

    client: OpenAI | None = None
    if args.arm == "baseline":
        if not args.llm_base_url or not args.llm_api_key or not args.llm_model:
            console.print(
                "[red]Missing BASELINE_LLM_BASE_URL / BASELINE_LLM_API_KEY / BASELINE_LLM_MODEL in .env[/red]"
            )
            sys.exit(1)
        client = OpenAI(base_url=args.llm_base_url, api_key=args.llm_api_key)
        target_desc = f"{args.llm_model} @ {args.llm_base_url}"
    else:
        target_desc = f"{args.ao_api_url} (target_db={args.ao_target_db})"

    console.print(
        f"[bold cyan]Running arm='{args.arm}' label='{args.label}' on {len(questions)} questions...[/bold cyan]"
    )

    results: list[dict[str, Any]] = []
    for q in questions:
        qid = q["id"]
        _, ref_rows = execute_sql(conn, q["reference_sql"])

        if args.arm == "baseline":
            assert client is not None
            out = run_baseline_question(client, args.llm_model, ddl, q["question"])
        else:
            out = run_auto_ontology_question(args.ao_api_url, args.ao_target_db, q["question"])

        cand_sql = out.get("sql")
        sql_executed = False
        passed = False
        reason = out.get("error") or "no_sql_generated"

        if cand_sql and not out.get("error"):
            try:
                _, cand_rows = execute_sql(conn, cand_sql)
                sql_executed = True
                passed, reason = results_match(ref_rows, cand_rows)
            except Exception as exc:
                conn.rollback()
                reason = f"sql_exec_error: {str(exc).splitlines()[0][:120]}"

        badge = "[green]PASS[/green]" if passed else "[red]FAIL[/red]"
        console.print(f"  {qid} [{q['tier']:<10}] {badge} ({out['latency_s']:.1f}s) — {reason}")

        results.append(
            {
                "id": qid,
                "tier": q["tier"],
                "traps": q.get("traps", []),
                "question": q["question"].strip(),
                "passed": passed,
                "sql_executed": sql_executed,
                "reason": reason,
                "latency_s": out["latency_s"],
                "generated_sql": cand_sql,
                "reference_sql": q["reference_sql"].strip(),
            }
        )

    conn.close()

    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    args.results_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{ts}_{args.arm}_{args.label}"
    json_path = args.results_dir / f"{stem}.json"
    md_path = args.results_dir / f"{stem}.md"

    run_payload = {
        "meta": {
            "timestamp": ts,
            "arm": args.arm,
            "label": args.label,
            "database": args.database,
            "target": target_desc,
        },
        "results": results,
    }
    json_path.write_text(json.dumps(run_payload, indent=2), encoding="utf-8")
    md_path.write_text(build_markdown_report(run_payload), encoding="utf-8")

    passed_cnt = sum(1 for r in results if r["passed"])
    console.print(
        f"\n[bold]Done:[/bold] {passed_cnt}/{len(results)} passed "
        f"({100.0 * passed_cnt / max(len(results), 1):.1f}%)."
    )
    console.print(f"  JSON: {json_path}")
    console.print(f"  Report: {md_path}")


if __name__ == "__main__":
    main()
