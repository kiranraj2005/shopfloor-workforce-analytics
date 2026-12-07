"""Load the three source exports from data/raw/ into the raw schema.

Rebuilds the raw tables on every run (safe to repeat) and uses COPY, Postgres's bulk loader:
~720,000 attendance rows load in seconds instead of minutes with row-by-row INSERTs.

Usage:  python3 -m pipeline.load_raw
"""
from pathlib import Path

from pipeline.db import get_connection

RAW_DIR = Path("data/raw")
TABLES = ["employees", "attendance", "requisitions"]


def load():
    conn = get_connection()
    try:
        with conn:                                   # one transaction: all tables or none
            with conn.cursor() as cur:
                cur.execute(Path("sql/00_raw.sql").read_text())
                for table in TABLES:
                    with open(RAW_DIR / f"{table}.csv") as f:
                        cur.copy_expert(f"COPY raw.{table} FROM STDIN WITH (FORMAT csv, HEADER true)", f)
                    cur.execute(f"SELECT COUNT(*) FROM raw.{table}")
                    print(f"raw.{table:<13} {cur.fetchone()[0]:>9,} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    load()