import os
import sqlite3
from pathlib import Path
from typing import Tuple
import pandas as pd

# Resolve database path relative to project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "enterprise_gold_dw.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Returns a SQLite connection with foreign-key enforcement enabled."""
    os.makedirs(db_path.parent, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_and_seed_warehouse(force_reset: bool = False) -> None:
    """
    Creates an enterprise Gold-layer Star Schema (3 Dimensions + 1 Fact table)
    and seeds realistic B2B cloud/software revenue records.
    """
    if force_reset and DB_PATH.exists():
        DB_PATH.unlink()

    conn = get_connection()
    cursor = conn.cursor()

    # 1. Create Dimension & Fact Tables (Star Schema)
    cursor.executescript(
        """
        CREATE TABLE IF NOT EXISTS dim_regions (
            region_id INTEGER PRIMARY KEY,
            region_name TEXT NOT NULL,
            country TEXT NOT NULL,
            vp_director TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS dim_customers (
            customer_id INTEGER PRIMARY KEY,
            company_name TEXT NOT NULL,
            industry TEXT NOT NULL,
            tier TEXT NOT NULL,
            region_id INTEGER NOT NULL,
            FOREIGN KEY (region_id) REFERENCES dim_regions(region_id)
        );

        CREATE TABLE IF NOT EXISTS dim_products (
            product_id INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit_price REAL NOT NULL,
            unit_cost REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS fact_sales (
            sale_id INTEGER PRIMARY KEY,
            order_date TEXT NOT NULL,
            customer_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            discount_pct REAL NOT NULL,
            total_revenue REAL NOT NULL,
            total_cost REAL NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id),
            FOREIGN KEY (product_id) REFERENCES dim_products(product_id)
        );
        """
    )

    # Check if already seeded so initialization stays idempotent
    existing_rows = cursor.execute("SELECT COUNT(*) FROM fact_sales;").fetchone()[0]
    if existing_rows > 0:
        conn.close()
        return

    # 2. Seed Dimension Tables
    regions = [
        (1, "APAC", "India", "Ananya Rao"),
        (2, "North America", "USA", "Marcus Vance"),
        (3, "EMEA", "UK", "Elena Rostova"),
        (4, "APAC", "Singapore", "David Tan"),
    ]
    cursor.executemany("INSERT INTO dim_regions VALUES (?, ?, ?, ?);", regions)

    customers = [
        (101, "FinEdge Capital", "Financial Services", "Enterprise", 1),
        (102, "MedCore Health", "Healthcare", "Enterprise", 2),
        (103, "AeroLogistics Global", "Supply Chain", "Mid-Market", 3),
        (104, "RetailPulse Corp", "E-Commerce", "Enterprise", 1),
        (105, "NordicGrid Energy", "Energy", "Enterprise", 3),
        (106, "PacificBio Labs", "Healthcare", "Mid-Market", 4),
        (107, "ApexAuto Mobility", "Automotive", "Mid-Market", 2),
        (108, "Kaveri Cloud Retail", "E-Commerce", "SMB", 1),
    ]
    cursor.executemany("INSERT INTO dim_customers VALUES (?, ?, ?, ?, ?);", customers)

    products = [
        (501, "Azure Lakehouse Accelerator", "Data Engineering", 12000.0, 3500.0),
        (502, "Enterprise RAG Copilot", "Generative AI", 18000.0, 5200.0),
        (503, "Real-Time Streaming Pipeline", "Data Engineering", 9500.0, 2800.0),
        (504, "Automated Data Quality Suite", "Governance", 7000.0, 1900.0),
        (505, "Multi-Agent Workflow Engine", "Generative AI", 22000.0, 6800.0),
    ]
    cursor.executemany("INSERT INTO dim_products VALUES (?, ?, ?, ?, ?);", products)

    # 3. Seed Fact Sales (Q1-Q4 2026 transactions)
    raw_orders = [
        (1, "2026-01-15", 101, 502, 3, 0.10),
        (2, "2026-01-28", 102, 501, 2, 0.05),
        (3, "2026-02-10", 103, 503, 4, 0.15),
        (4, "2026-02-22", 104, 505, 2, 0.00),
        (5, "2026-03-05", 105, 504, 5, 0.10),
        (6, "2026-03-19", 101, 501, 2, 0.00),
        (7, "2026-04-08", 106, 502, 2, 0.05),
        (8, "2026-04-25", 107, 503, 3, 0.10),
        (9, "2026-05-12", 102, 505, 3, 0.08),
        (10, "2026-06-03", 108, 504, 2, 0.15),
        (11, "2026-06-27", 104, 502, 4, 0.12),
        (12, "2026-07-14", 105, 501, 3, 0.05),
        (13, "2026-08-09", 101, 505, 2, 0.00),
        (14, "2026-09-21", 103, 502, 2, 0.10),
        (15, "2026-10-11", 106, 504, 4, 0.05),
        (16, "2026-11-02", 107, 505, 1, 0.00),
    ]

    price_lookup = {p[0]: (p[3], p[4]) for p in products}
    fact_rows = []
    for sale_id, order_date, cust_id, prod_id, qty, disc in raw_orders:
        unit_price, unit_cost = price_lookup[prod_id]
        revenue = round(unit_price * qty * (1.0 - disc), 2)
        cost = round(unit_cost * qty, 2)
        fact_rows.append((sale_id, order_date, cust_id, prod_id, qty, disc, revenue, cost))

    cursor.executemany(
        "INSERT INTO fact_sales VALUES (?, ?, ?, ?, ?, ?, ?, ?);", fact_rows
    )

    conn.commit()
    conn.close()


def get_schema_context() -> str:
    """
    Extracts exact CREATE TABLE definitions and sample rows so the LLM
    writes accurate SQL without guessing table or column names.
    """
    init_and_seed_warehouse()
    conn = get_connection()
    cursor = conn.cursor()

    tables = cursor.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
    ).fetchall()

    schema_parts = []
    for table_name, create_sql in tables:
        sample_df = pd.read_sql_query(f"SELECT * FROM {table_name} LIMIT 3;", conn)
        schema_parts.append(
            f"-- Table: {table_name}\n{create_sql};\n/* Sample rows:\n{sample_df.to_string(index=False)}\n*/"
        )

    conn.close()
    return "\n\n".join(schema_parts)


def execute_read_query(sql: str) -> Tuple[pd.DataFrame, str]:
    """Executes a validated SELECT query and returns (DataFrame, error_message)."""
    conn = get_connection()
    try:
        df = pd.read_sql_query(sql, conn)
        return df, ""
    except Exception as exc:
        return pd.DataFrame(), str(exc)
    finally:
        conn.close()


if __name__ == "__main__":
    init_and_seed_warehouse(force_reset=True)
    print("Gold Star Schema seeded successfully at:", DB_PATH)
    print("\n--- Extracted Schema Context ---\n")
    print(get_schema_context())