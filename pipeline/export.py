"""Export the marts (aggregates only) to app/data/ as CSV, so the dashboard runs without a database.

The public demo reads these small files; the full pipeline (PostgreSQL) stays local and in CI.
No exported table contains person-level data (tests/test_data_quality.py checks the marts schema).

Usage:  python3 -m pipeline.export
"""
from pathlib import Path

from pipeline.db import get_connection, read_df

OUT = Path("app/data")
TABLES = ["weekly_absence", "absence_by_weekday", "absence_by_shop_shift", "monthly_headcount",
          "early_attrition", "time_to_hire", "absence_alerts", "staffing_forecast", "model_evaluation"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    try:
        for t in TABLES:
            df = read_df(conn, f"SELECT * FROM marts.{t}")
            df.to_csv(OUT / f"{t}.csv", index=False)
            print(f"{t:<24} {len(df):>6,} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
