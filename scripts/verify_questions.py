#!/usr/bin/env python3
"""Validate that all ground-truth reference SQL queries in eval/questions.yaml execute cleanly.

Usage:
    uv run python scripts/verify_questions.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUESTIONS_PATH = PROJECT_ROOT / "eval" / "questions.yaml"
console = Console()


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(description="Validate eval/questions.yaml SQL against Postgres.")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_PATH)
    parser.add_argument("--host", default=os.getenv("OLIST_PG_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OLIST_PG_PORT", "5432")))
    parser.add_argument("--user", default=os.getenv("OLIST_PG_USER", "postgres"))
    parser.add_argument("--password", default=os.getenv("OLIST_PG_PASSWORD", "change-me"))
    parser.add_argument("--database", default=os.getenv("OLIST_PG_DB", "olist"))
    args = parser.parse_args()

    data = yaml.safe_load(args.questions.read_text(encoding="utf-8"))
    questions = data["questions"]

    try:
        conn = psycopg.connect(
            host=args.host,
            port=args.port,
            user=args.user,
            password=args.password,
            dbname=args.database,
        )
    except psycopg.OperationalError as exc:
        console.print(f"[red]Cannot connect to PostgreSQL:[/red] {exc}")
        sys.exit(1)

    tbl = Table(title=f"Ground-Truth SQL Validation ({len(questions)} questions)")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Tier")
    tbl.add_column("Status")
    tbl.add_column("Rows", justify="right")
    tbl.add_column("Sample First Row", overflow="fold")

    failures = 0
    with conn, conn.cursor() as cur:
        for q in questions:
            qid = q["id"]
            try:
                cur.execute(q["reference_sql"])
                rows = cur.fetchall()
                if not rows:
                    failures += 1
                    tbl.add_row(qid, q["tier"], "[yellow]EMPTY[/yellow]", "0", "")
                else:
                    sample = str(rows[0])[:90]
                    tbl.add_row(qid, q["tier"], "[green]OK[/green]", str(len(rows)), sample)
            except Exception as exc:
                conn.rollback()
                failures += 1
                tbl.add_row(qid, q["tier"], "[red]ERROR[/red]", "-", str(exc)[:90])

    console.print(tbl)
    if failures:
        console.print(f"\n[red]{failures} reference queries failed validation.[/red]")
        sys.exit(1)
    console.print(f"\n[bold green]All {len(questions)} reference SQL queries passed![/bold green]")


if __name__ == "__main__":
    main()
