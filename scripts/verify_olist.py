#!/usr/bin/env python3
"""Verify the loaded Olist PostgreSQL database and demonstrate its 7 semantic traps.

Usage:
    uv run python scripts/verify_olist.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

PROJECT_ROOT = Path(__file__).resolve().parent.parent
console = Console()

TABLES = [
    "olist_customers",
    "olist_orders",
    "olist_order_items",
    "olist_order_payments",
    "olist_order_reviews",
    "olist_products",
    "olist_sellers",
    "olist_geolocation",
    "product_category_name_translation",
]


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(description="Verify Olist Postgres tables & traps.")
    parser.add_argument("--host", default=os.getenv("OLIST_PG_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OLIST_PG_PORT", "5432")))
    parser.add_argument("--user", default=os.getenv("OLIST_PG_USER", "postgres"))
    parser.add_argument("--password", default=os.getenv("OLIST_PG_PASSWORD", "change-me"))
    parser.add_argument("--database", default=os.getenv("OLIST_PG_DB", "olist"))
    args = parser.parse_args()

    try:
        conn = psycopg.connect(
            host=args.host,
            port=args.port,
            user=args.user,
            password=args.password,
            dbname=args.database,
        )
    except psycopg.OperationalError as exc:
        console.print(f"[red]Connection failed:[/red] {exc}")
        sys.exit(1)

    with conn, conn.cursor() as cur:
        tbl = Table(title=f"PostgreSQL Database '{args.database}' — Table Counts")
        tbl.add_column("Table", style="cyan")
        tbl.add_column("Rows", justify="right", style="green")

        for name in TABLES:
            cur.execute(f"SELECT COUNT(*) FROM {name}")
            (cnt,) = cur.fetchone()
            tbl.add_row(name, f"{cnt:,}")
        console.print(tbl)

        # Demonstrate Traps live on Postgres
        console.print("\n[bold magenta]Live Semantic Trap Diagnostics:[/bold magenta]")

        cur.execute("""
            SELECT COUNT(DISTINCT customer_id), COUNT(DISTINCT customer_unique_id)
            FROM olist_customers
        """)
        cid, cuid = cur.fetchone()
        console.print(
            f"  • [bold]Trap 1 (Customer grain):[/bold] distinct customer_id={cid:,} vs. "
            f"distinct customer_unique_id={cuid:,} ({cid - cuid:,} repeat orders)"
        )

        cur.execute("""
            SELECT
                (SELECT SUM(price) FROM olist_order_items) AS true_item_price,
                (
                    SELECT SUM(oi.price)
                    FROM olist_order_items oi
                    JOIN olist_order_payments op ON oi.order_id = op.order_id
                ) AS fanout_item_price
        """)
        true_p, fanout_p = cur.fetchone()
        inflation_pct = ((fanout_p - true_p) / true_p) * 100
        console.print(
            f"  • [bold]Trap 2 (Items × Payments fan-out):[/bold] true SUM(price)={true_p:,.2f} vs. "
            f"naive join={fanout_p:,.2f} ([red]+{inflation_pct:.2f}% inflation![/red])"
        )

        cur.execute("""
            SELECT
                (SELECT COUNT(*) FROM olist_customers) AS true_customers,
                (
                    SELECT COUNT(*)
                    FROM olist_customers c
                    JOIN olist_geolocation g
                      ON c.customer_zip_code_prefix = g.geolocation_zip_code_prefix
                ) AS exploded_rows
        """)
        true_c, exploded_c = cur.fetchone()
        console.print(
            f"  • [bold]Trap 3 (Geolocation M:N explosion):[/bold] {true_c:,} customers → "
            f"[red]{exploded_c:,} rows ({exploded_c / true_c:.1f}× explosion!)[/red]"
        )

        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE p.product_category_name IS NULL) AS null_cats,
                COUNT(*) FILTER (
                    WHERE p.product_category_name IS NOT NULL
                      AND t.product_category_name IS NULL
                ) AS unmapped_cats
            FROM olist_products p
            LEFT JOIN product_category_name_translation t
              ON p.product_category_name = t.product_category_name
        """)
        null_cats, unmapped_cats = cur.fetchone()
        console.print(
            f"  • [bold]Trap 5 (Category translation gaps):[/bold] {null_cats:,} NULL-category products, "
            f"{unmapped_cats:,} unmapped Portuguese-category products"
        )

        cur.execute("""
            SELECT COUNT(*)
            FROM information_schema.table_constraints
            WHERE constraint_type = 'FOREIGN KEY' AND table_schema = 'public'
        """)
        (fk_count,) = cur.fetchone()
        console.print(f"  • [bold]Declared FOREIGN KEY constraints:[/bold] {fk_count}")


if __name__ == "__main__":
    main()
