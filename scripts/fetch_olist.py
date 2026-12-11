#!/usr/bin/env python3
"""Download (or unpack) and profile the Olist Brazilian E-Commerce dataset.

Usage:
    # Download automatically via Kaggle (requires Kaggle credentials)
    uv run python scripts/fetch_olist.py --profile

    # Or unpack a manually downloaded Kaggle ZIP archive
    uv run python scripts/fetch_olist.py --zip-path ~/Downloads/archive.zip --profile
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.table import Table

DATASET_SLUG = "olistbr/brazilian-ecommerce"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = PROJECT_ROOT / "data" / "raw" / "olist"

EXPECTED_FILES = [
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
]

console = Console()


def copy_csvs_from_dir(source_dir: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    found = {p.name: p for p in source_dir.rglob("*.csv")}
    missing = [name for name in EXPECTED_FILES if name not in found]
    if missing:
        raise FileNotFoundError(
            f"Missing expected Olist CSV files in {source_dir}: {missing}"
        )
    for name in EXPECTED_FILES:
        dest = out_dir / name
        if found[name].resolve() != dest.resolve():
            shutil.copy2(found[name], dest)


def fetch_from_kaggle(out_dir: Path) -> None:
    import kagglehub

    console.print(f"[cyan]Downloading {DATASET_SLUG} via kagglehub...[/cyan]")
    cache_path = Path(kagglehub.dataset_download(DATASET_SLUG))
    copy_csvs_from_dir(cache_path, out_dir)
    console.print(f"[green]Copied all 9 CSV files to {out_dir}[/green]")


def extract_from_zip(zip_path: Path, out_dir: Path) -> None:
    if not zip_path.exists():
        raise FileNotFoundError(f"ZIP file not found: {zip_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    console.print(f"[cyan]Extracting {zip_path} to {out_dir}...[/cyan]")
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            filename = Path(member).name
            if filename in EXPECTED_FILES:
                with zf.open(member) as src, open(out_dir / filename, "wb") as dst:
                    shutil.copyfileobj(src, dst)

    missing = [f for f in EXPECTED_FILES if not (out_dir / f).exists()]
    if missing:
        raise FileNotFoundError(
            f"ZIP archive did not contain all expected Olist CSVs. Missing: {missing}"
        )
    console.print(f"[green]Extracted all 9 CSV files to {out_dir}[/green]")


def verify_files(out_dir: Path) -> None:
    missing = [f for f in EXPECTED_FILES if not (out_dir / f).exists()]
    if missing:
        console.print(f"[red]Missing CSV files in {out_dir}:[/red] {missing}")
        console.print(
            "Run with no arguments (if Kaggle auth is configured) or pass "
            "[bold]--zip-path /path/to/archive.zip[/bold]."
        )
        sys.exit(1)


def profile_dataset(out_dir: Path) -> None:
    verify_files(out_dir)

    table = Table(title="Olist Raw CSV Summary")
    table.add_column("CSV File", style="cyan")
    table.add_column("Rows", justify="right", style="green")
    table.add_column("Cols", justify="right")
    table.add_column("Null Cells", justify="right", style="yellow")

    dfs: dict[str, pd.DataFrame] = {}
    for name in EXPECTED_FILES:
        df = pd.read_csv(out_dir / name)
        dfs[name] = df
        table.add_row(
            name,
            f"{len(df):,}",
            str(len(df.columns)),
            f"{int(df.isna().sum().sum()):,}",
        )
    console.print(table)

    # Highlight built-in Olist semantic traps directly from the raw CSVs
    customers = dfs["olist_customers_dataset.csv"]
    orders = dfs["olist_orders_dataset.csv"]
    items = dfs["olist_order_items_dataset.csv"]
    payments = dfs["olist_order_payments_dataset.csv"]
    reviews = dfs["olist_order_reviews_dataset.csv"]
    products = dfs["olist_products_dataset.csv"]
    translations = dfs["product_category_name_translation.csv"]
    geo = dfs["olist_geolocation_dataset.csv"]

    multi_item_orders = set(items.groupby("order_id").size().loc[lambda s: s > 1].index)
    multi_pay_orders = set(payments.groupby("order_id").size().loc[lambda s: s > 1].index)
    fanout_orders = multi_item_orders & multi_pay_orders

    untranslated_cats = (
        set(products["product_category_name"].dropna().unique())
        - set(translations["product_category_name"].dropna().unique())
    )

    console.print("\n[bold magenta]Built-in Semantic Traps Verified in Raw Data:[/bold magenta]")
    console.print(
        f"  1. [bold]Customer grain:[/bold] {customers['customer_id'].nunique():,} unique customer_id "
        f"vs. {customers['customer_unique_id'].nunique():,} unique customer_unique_id "
        f"(orders={len(orders):,})"
    )
    console.print(
        f"  2. [bold]Items × Payments fan-out:[/bold] {len(multi_item_orders):,} multi-item orders, "
        f"{len(multi_pay_orders):,} multi-payment orders, {len(fanout_orders):,} orders with BOTH"
    )
    console.print(
        f"  3. [bold]Geolocation M:N explosion:[/bold] {len(geo):,} rows for only "
        f"{geo['geolocation_zip_code_prefix'].nunique():,} unique zip prefixes "
        f"(avg {len(geo) / geo['geolocation_zip_code_prefix'].nunique():.1f} rows/zip)"
    )
    console.print(
        f"  4. [bold]Order statuses:[/bold] "
        + ", ".join(f"{k}={v:,}" for k, v in orders["order_status"].value_counts().items())
    )
    console.print(
        f"  5. [bold]Category lookup gaps:[/bold] {int(products['product_category_name'].isna().sum()):,} "
        f"NULL categories; {len(untranslated_cats)} categories missing from translation table: "
        f"{sorted(untranslated_cats)}"
    )
    console.print(
        f"  6. [bold]Duplicate review_ids:[/bold] {len(reviews):,} review rows vs. "
        f"{reviews['review_id'].nunique():,} unique review_id"
    )
    typo_cols = [c for c in products.columns if "lenght" in c]
    console.print(f"  7. [bold]Raw column typos preserved:[/bold] {typo_cols}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and profile the Olist dataset.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Destination folder for the 9 Olist CSV files.",
    )
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=None,
        help="Optional local Kaggle archive.zip to unpack instead of downloading via kagglehub.",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip downloading/unpacking and only validate/profile existing CSVs.",
    )
    parser.add_argument(
        "--profile",
        action="store_true",
        help="Print row counts and verify Olist semantic traps after fetching.",
    )
    args = parser.parse_args()

    if not args.skip_download:
        if args.zip_path is not None:
            extract_from_zip(args.zip_path.expanduser(), args.out_dir)
        else:
            try:
                fetch_from_kaggle(args.out_dir)
            except Exception as exc:
                console.print(f"[red]Automated Kaggle download failed:[/red] {exc}")
                console.print(
                    "\n[yellow]Fallback:[/yellow] Download the ZIP manually from "
                    "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce and run:\n"
                    "  uv run python scripts/fetch_olist.py --zip-path ~/Downloads/archive.zip --profile"
                )
                sys.exit(1)

    if args.profile:
        profile_dataset(args.out_dir)
    else:
        verify_files(args.out_dir)
        console.print(f"[green]All 9 Olist CSV files verified in {args.out_dir}[/green]")


if __name__ == "__main__":
    main()
