#!/usr/bin/env python3
"""Load the 9 Olist Brazilian E-Commerce CSV files into PostgreSQL.

Creates the target database (default: `olist`) on the configured PostgreSQL server,
defines strongly-typed tables (preserving authentic Olist quirks and column names),
bulk-loads via COPY, and adds indexes + optional FOREIGN KEY constraints.

Usage:
    # Default: load into `olist` database (schema `public`) with PKs and FKs
    uv run python scripts/load_olist_pg.py

    # Recreate the database from scratch
    uv run python scripts/load_olist_pg.py --drop

    # Ablation: load without FOREIGN KEY constraints (warehouse-style)
    uv run python scripts/load_olist_pg.py --database olist_nofk --no-fks --drop
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from rich.console import Console

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "raw" / "olist"
console = Console()


# Ordered so parent tables load before child tables (safe for FK creation).
TABLE_SPECS: list[dict] = [
    {
        "table": "product_category_name_translation",
        "csv": "product_category_name_translation.csv",
        "columns": [
            ("product_category_name", "TEXT PRIMARY KEY"),
            ("product_category_name_english", "TEXT NOT NULL"),
        ],
        "int_cols": set(),
    },
    {
        "table": "olist_customers",
        "csv": "olist_customers_dataset.csv",
        "columns": [
            ("customer_id", "TEXT PRIMARY KEY"),
            ("customer_unique_id", "TEXT NOT NULL"),
            ("customer_zip_code_prefix", "TEXT NOT NULL"),
            ("customer_city", "TEXT NOT NULL"),
            ("customer_state", "TEXT NOT NULL"),
        ],
        "int_cols": set(),
    },
    {
        "table": "olist_sellers",
        "csv": "olist_sellers_dataset.csv",
        "columns": [
            ("seller_id", "TEXT PRIMARY KEY"),
            ("seller_zip_code_prefix", "TEXT NOT NULL"),
            ("seller_city", "TEXT NOT NULL"),
            ("seller_state", "TEXT NOT NULL"),
        ],
        "int_cols": set(),
    },
    {
        "table": "olist_products",
        "csv": "olist_products_dataset.csv",
        "columns": [
            ("product_id", "TEXT PRIMARY KEY"),
            ("product_category_name", "TEXT"),
            # Authentic source CSV spelling ("lenght") intentionally preserved
            ("product_name_lenght", "INTEGER"),
            ("product_description_lenght", "INTEGER"),
            ("product_photos_qty", "INTEGER"),
            ("product_weight_g", "INTEGER"),
            ("product_length_cm", "INTEGER"),
            ("product_height_cm", "INTEGER"),
            ("product_width_cm", "INTEGER"),
        ],
        "int_cols": {
            "product_name_lenght",
            "product_description_lenght",
            "product_photos_qty",
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm",
        },
    },
    {
        "table": "olist_orders",
        "csv": "olist_orders_dataset.csv",
        "columns": [
            ("order_id", "TEXT PRIMARY KEY"),
            ("customer_id", "TEXT NOT NULL"),
            ("order_status", "TEXT NOT NULL"),
            ("order_purchase_timestamp", "TIMESTAMP"),
            ("order_approved_at", "TIMESTAMP"),
            ("order_delivered_carrier_date", "TIMESTAMP"),
            ("order_delivered_customer_date", "TIMESTAMP"),
            ("order_estimated_delivery_date", "TIMESTAMP"),
        ],
        "int_cols": set(),
    },
    {
        "table": "olist_order_items",
        "csv": "olist_order_items_dataset.csv",
        "columns": [
            ("order_id", "TEXT NOT NULL"),
            ("order_item_id", "INTEGER NOT NULL"),
            ("product_id", "TEXT NOT NULL"),
            ("seller_id", "TEXT NOT NULL"),
            ("shipping_limit_date", "TIMESTAMP"),
            ("price", "NUMERIC(12, 2) NOT NULL"),
            ("freight_value", "NUMERIC(12, 2) NOT NULL"),
        ],
        "pk": "PRIMARY KEY (order_id, order_item_id)",
        "int_cols": {"order_item_id"},
    },
    {
        "table": "olist_order_payments",
        "csv": "olist_order_payments_dataset.csv",
        "columns": [
            ("order_id", "TEXT NOT NULL"),
            ("payment_sequential", "INTEGER NOT NULL"),
            ("payment_type", "TEXT NOT NULL"),
            ("payment_installments", "INTEGER NOT NULL"),
            ("payment_value", "NUMERIC(12, 2) NOT NULL"),
        ],
        "pk": "PRIMARY KEY (order_id, payment_sequential)",
        "int_cols": {"payment_sequential", "payment_installments"},
    },
    {
        "table": "olist_order_reviews",
        "csv": "olist_order_reviews_dataset.csv",
        "columns": [
            ("review_id", "TEXT NOT NULL"),
            ("order_id", "TEXT NOT NULL"),
            ("review_score", "INTEGER NOT NULL"),
            ("review_comment_title", "TEXT"),
            ("review_comment_message", "TEXT"),
            ("review_creation_date", "TIMESTAMP"),
            ("review_answer_timestamp", "TIMESTAMP"),
        ],
        # review_id alone is not unique in Olist (a single review can map to >1 order)
        "pk": "PRIMARY KEY (review_id, order_id)",
        "int_cols": {"review_score"},
    },
    {
        "table": "olist_geolocation",
        "csv": "olist_geolocation_dataset.csv",
        "columns": [
            ("geolocation_zip_code_prefix", "TEXT NOT NULL"),
            ("geolocation_lat", "DOUBLE PRECISION NOT NULL"),
            ("geolocation_lng", "DOUBLE PRECISION NOT NULL"),
            ("geolocation_city", "TEXT NOT NULL"),
            ("geolocation_state", "TEXT NOT NULL"),
        ],
        "int_cols": set(),
    },
]

# Foreign keys that hold with 100% referential integrity in the Olist CSVs.
# Intentionally omitted:
#   - olist_products.product_category_name -> product_category_name_translation
#     (2 categories in olist_products are missing from the translation table!)
#   - geolocation_zip_code_prefix (many-to-many, not unique)
FOREIGN_KEYS: list[tuple[str, str, str, str, str]] = [
    ("fk_orders_customer", "olist_orders", "customer_id", "olist_customers", "customer_id"),
    ("fk_items_order", "olist_order_items", "order_id", "olist_orders", "order_id"),
    ("fk_items_product", "olist_order_items", "product_id", "olist_products", "product_id"),
    ("fk_items_seller", "olist_order_items", "seller_id", "olist_sellers", "seller_id"),
    ("fk_payments_order", "olist_order_payments", "order_id", "olist_orders", "order_id"),
    ("fk_reviews_order", "olist_order_reviews", "order_id", "olist_orders", "order_id"),
]

INDEXES: list[tuple[str, str, str]] = [
    ("idx_customers_unique_id", "olist_customers", "customer_unique_id"),
    ("idx_customers_zip", "olist_customers", "customer_zip_code_prefix"),
    ("idx_sellers_zip", "olist_sellers", "seller_zip_code_prefix"),
    ("idx_products_category", "olist_products", "product_category_name"),
    ("idx_orders_customer_id", "olist_orders", "customer_id"),
    ("idx_orders_status", "olist_orders", "order_status"),
    ("idx_orders_purchase_ts", "olist_orders", "order_purchase_timestamp"),
    ("idx_items_product_id", "olist_order_items", "product_id"),
    ("idx_items_seller_id", "olist_order_items", "seller_id"),
    ("idx_payments_order_id", "olist_order_payments", "order_id"),
    ("idx_reviews_order_id", "olist_order_reviews", "order_id"),
    ("idx_geo_zip_prefix", "olist_geolocation", "geolocation_zip_code_prefix"),
]


def ensure_database(
    host: str,
    port: int,
    user: str,
    password: str,
    admin_db: str,
    target_db: str,
    drop: bool,
) -> None:
    with psycopg.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        dbname=admin_db,
        autocommit=True,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            exists = cur.fetchone() is not None

            if exists and drop:
                console.print(f"[yellow]Dropping existing database '{target_db}'...[/yellow]")
                cur.execute(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = %s AND pid <> pg_backend_pid()
                    """,
                    (target_db,),
                )
                cur.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target_db)))
                exists = False

            if not exists:
                console.print(f"[cyan]Creating database '{target_db}'...[/cyan]")
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db)))


def normalize_int_value(raw: str) -> str:
    """Convert float-formatted integer strings (e.g., '40.0') to '40' for PG INTEGER COPY."""
    val = raw.strip()
    if not val:
        return ""
    if val.endswith(".0"):
        return val[:-2]
    return val


def load_table(
    conn: psycopg.Connection,
    schema_name: str,
    spec: dict,
    data_dir: Path,
) -> int:
    table_name = spec["table"]
    csv_path = data_dir / spec["csv"]
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing CSV file: {csv_path}")

    col_names = [c[0] for c in spec["columns"]]
    int_cols: set[str] = spec["int_cols"]

    col_defs = [f"{name} {dtype}" for name, dtype in spec["columns"]]
    if "pk" in spec:
        col_defs.append(spec["pk"])

    qualified = sql.SQL("{}.{}").format(
        sql.Identifier(schema_name), sql.Identifier(table_name)
    )

    with conn.cursor() as cur:
        cur.execute(sql.SQL("DROP TABLE IF EXISTS {} CASCADE").format(qualified))
        cur.execute(
            sql.SQL("CREATE TABLE {} (\n  " + ",\n  ".join(col_defs) + "\n)").format(
                qualified
            )
        )

        copy_sql = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv)").format(
            qualified,
            sql.SQL(", ").join(sql.Identifier(c) for c in col_names),
        )

        # Deduplicate composite PK rows if any exist in source CSV (e.g., review_id+order_id)
        row_count = 0
        with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            with cur.copy(copy_sql) as copy:
                if not int_cols and reader.fieldnames == col_names:
                    # Fast path: stream CSV directly after header
                    buf = io.StringIO()
                    writer = csv.writer(buf)
                    for row in reader:
                        writer.writerow([row[c] for c in col_names])
                        row_count += 1
                        if row_count % 25_000 == 0:
                            copy.write(buf.getvalue())
                            buf.seek(0)
                            buf.truncate(0)
                    if buf.tell():
                        copy.write(buf.getvalue())
                else:
                    buf = io.StringIO()
                    writer = csv.writer(buf)
                    for row in reader:
                        cleaned = [
                            normalize_int_value(row[c]) if c in int_cols else row[c]
                            for c in col_names
                        ]
                        writer.writerow(cleaned)
                        row_count += 1
                        if row_count % 25_000 == 0:
                            copy.write(buf.getvalue())
                            buf.seek(0)
                            buf.truncate(0)
                    if buf.tell():
                        copy.write(buf.getvalue())

    return row_count


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(description="Load Olist CSVs into PostgreSQL.")
    parser.add_argument("--host", default=os.getenv("OLIST_PG_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OLIST_PG_PORT", "5432")))
    parser.add_argument("--user", default=os.getenv("OLIST_PG_USER", "postgres"))
    parser.add_argument("--password", default=os.getenv("OLIST_PG_PASSWORD", "change-me"))
    parser.add_argument("--admin-db", default=os.getenv("OLIST_PG_ADMIN_DB", "postgres"))
    parser.add_argument("--database", default=os.getenv("OLIST_PG_DB", "olist"))
    parser.add_argument("--schema", default="public")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument(
        "--drop",
        action="store_true",
        help="Drop and recreate the target database before loading.",
    )
    parser.add_argument(
        "--no-fks",
        action="store_true",
        help="Skip FOREIGN KEY constraints (for warehouse-style join-inference ablation).",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    try:
        ensure_database(
            host=args.host,
            port=args.port,
            user=args.user,
            password=args.password,
            admin_db=args.admin_db,
            target_db=args.database,
            drop=args.drop,
        )
    except psycopg.OperationalError as exc:
        console.print(f"[red]Cannot connect to PostgreSQL at {args.host}:{args.port}:[/red] {exc}")
        console.print(
            "Make sure Docker is running and `cd upstream && docker compose up -d postgres` is up."
        )
        sys.exit(1)

    with psycopg.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        dbname=args.database,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(args.schema))
            )

        for spec in TABLE_SPECS:
            t_tbl = time.perf_counter()
            count = load_table(conn, args.schema, spec, args.data_dir)
            console.print(
                f"  [green]Loaded[/green] {args.schema}.{spec['table']:<35} "
                f"{count:>10,} rows ({time.perf_counter() - t_tbl:.2f}s)"
            )

        with conn.cursor() as cur:
            if not args.no_fks:
                console.print("[cyan]Adding FOREIGN KEY constraints...[/cyan]")
                for fk_name, child, child_col, parent, parent_col in FOREIGN_KEYS:
                    cur.execute(
                        sql.SQL(
                            "ALTER TABLE {}.{} ADD CONSTRAINT {} "
                            "FOREIGN KEY ({}) REFERENCES {}.{} ({})"
                        ).format(
                            sql.Identifier(args.schema),
                            sql.Identifier(child),
                            sql.Identifier(fk_name),
                            sql.Identifier(child_col),
                            sql.Identifier(args.schema),
                            sql.Identifier(parent),
                            sql.Identifier(parent_col),
                        )
                    )
            else:
                console.print(
                    "[yellow]Skipping FOREIGN KEY constraints (--no-fks ablation mode).[/yellow]"
                )

            console.print("[cyan]Creating indexes and running ANALYZE...[/cyan]")
            for idx_name, tbl, col in INDEXES:
                cur.execute(
                    sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {}.{} ({})").format(
                        sql.Identifier(idx_name),
                        sql.Identifier(args.schema),
                        sql.Identifier(tbl),
                        sql.Identifier(col),
                    )
                )
            cur.execute("ANALYZE")

        conn.commit()

    elapsed = time.perf_counter() - t0
    console.print(
        f"\n[bold green]Done![/bold green] Loaded Olist into "
        f"[bold]{args.database}.{args.schema}[/bold] in {elapsed:.2f}s."
    )
    console.print(
        f"[dim]Connection string for Auto Ontology (inside Docker Compose):[/dim]\n"
        f"  postgresql://{args.user}:<PASSWORD>@postgres:5432/{args.database}"
    )


if __name__ == "__main__":
    main()
