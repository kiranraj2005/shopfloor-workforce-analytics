"""Build the staging and marts layers, then reconcile every cleaning count against ground_truth.json.

The reconciliation is the point: each planted error must be found, and any difference must be
explained by a known overlap (e.g. a duplicate whose copy also lost its shift code).

Usage:  python3 -m pipeline.build
"""
import json
import sys
from pathlib import Path

from pipeline.db import get_connection
from pipeline.evaluation import save_evaluation

SQL_FILES = ["sql/10_staging.sql", "sql/20_marts.sql"]
TRUTH = Path("data/raw/ground_truth.json")

# quarantine reason in staging -> error name in ground_truth.json
REASON_TO_ERROR = {
    "after_termination": "attendance_after_termination",
    "future_date": "future_dates",
    "impossible_hours": "hours_over_24",
}


def build(cur):
    for path in SQL_FILES:
        cur.execute(Path(path).read_text())
        print(f"Built {path}")


def reconcile(cur):
    planted = json.loads(TRUTH.read_text())["data_errors"]
    q = lambda sql: (cur.execute(sql), cur.fetchone()[0])[1]

    found = {}
    cur.execute("SELECT reject_reason, COUNT(*) FROM staging.attendance_quarantine GROUP BY 1")
    for reason, n in cur.fetchall():
        found[REASON_TO_ERROR.get(reason, reason)] = n
    found["duplicate_records"] = (q("SELECT COUNT(*) FROM raw.attendance")
                                  - q("SELECT COUNT(*) FROM staging.attendance_quarantine")
                                  - q("SELECT COUNT(*) FROM staging.attendance"))

    # Missing shift codes end up in one of three places; together they must add up
    filled = q("SELECT COUNT(*) FROM staging.attendance WHERE shift_code_filled")
    kept_other_copy = q("""
        SELECT COUNT(*) FROM raw.attendance r
        JOIN staging.attendance s USING (employee_id, date)
        WHERE r.shift_code IS NULL AND NOT s.shift_code_filled""")
    quarantined = q("SELECT COUNT(*) FROM staging.attendance_quarantine WHERE shift_code_filled")
    found["missing_shift_code"] = filled + kept_other_copy + quarantined

    print(f"\n{'Planted error':<30}{'planted':>9}{'found':>8}")
    ok = True
    rows = []
    for name, n_planted in planted.items():
        n_found = found.get(name, 0)
        mark = "OK" if n_found == n_planted else "MISMATCH"
        ok &= n_found == n_planted
        print(f"{name:<30}{n_planted:>9,}{n_found:>8,}  {mark}")
        rows += [(name, "planted", n_planted), (name, "found", n_found)]
    print(f"\nMissing shift codes: {filled} filled from HR master data, "
          f"{kept_other_copy} covered by a duplicate copy that still had its code, {quarantined} quarantined")
    clean = q("SELECT COUNT(*) FROM staging.attendance")
    rows += [("raw_rows", "count", q("SELECT COUNT(*) FROM raw.attendance")), ("clean_rows", "count", clean)]
    print(f"Clean attendance rows: {clean:,}")
    return ok, rows


def main():
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                build(cur)
                ok, rows = reconcile(cur)
        save_evaluation(conn, "data_quality", rows)
    finally:
        conn.close()
    if not ok:
        sys.exit("Reconciliation failed: a planted error was not found exactly.")


if __name__ == "__main__":
    main()
