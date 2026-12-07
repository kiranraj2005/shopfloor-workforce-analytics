"""Staffing forecast: how many people per shop will actually be at work in each of the next 8 weeks,
and which weeks fall below minimum staffing?

What is known in advance and what is not:
  known      the roster (who is employed) and approved vacation: both are planned weeks ahead
  uncertain  sickness and unexcused absence: this is the part that has to be forecast

Forecast of available staff per day = (roster - approved vacation) x (1 - forecast absence rate)

Backtest: for every week in 2025 (from week 10), forecast the following 1-8 weeks using only data up
to that week, then compare with what actually happened. Three methods:
  last_week   assume the next weeks look like this week (what you do without a plan)
  naive       use the plan, with this week's absence rate
  trailing8   use the plan, with the average absence rate of the last 8 weeks

The stored forecast uses "naive": it had the lowest error in the backtest. Absence moves with the
season, so the most recent week tracks it better than an 8-week average. With several years of
history, a seasonal model would be the next thing to test.

Usage:  python3 -m analysis.staffing_forecast
"""
import numpy as np
import pandas as pd
from psycopg2.extras import execute_values

from pipeline.evaluation import save_evaluation
from pipeline.db import get_connection, read_df

HORIZON = 8
MIN_HISTORY = 10
MIN_STAFFING_SHARE = 0.76      # assumption: each shop needs 76% of its roster at work to run normally


def load_weekly(conn):
    df = read_df(conn, """
        SELECT date_trunc('week', date)::date AS week_start, shop,
               COUNT(DISTINCT date) AS days,
               SUM(scheduled) AS scheduled, SUM(vacation) AS vacation,
               SUM(present) AS present, SUM(sick + unexcused) AS absent
        FROM marts.daily_attendance
        GROUP BY 1, 2 ORDER BY 2, 1""")
    for c in ["scheduled", "vacation", "present", "absent"]:
        df[c] = df[c].astype(float) / df.days          # people per day, so short weeks compare fairly
    df["absence_rate"] = df.absent / (df.scheduled - df.vacation)
    df["required"] = MIN_STAFFING_SHARE * df.scheduled
    return df


def backtest(df):
    rows = []
    for shop, g in df.groupby("shop"):
        g = g.reset_index(drop=True)
        for t in range(MIN_HISTORY - 1, len(g) - 1):
            naive_rate = g.absence_rate[t]
            trailing_rate = g.absence_rate[max(0, t - 7): t + 1].mean()
            for h in range(1, HORIZON + 1):
                if t + h >= len(g):
                    break
                target = g.iloc[t + h]
                planned = target.scheduled - target.vacation
                rows.append({
                    "origin_week": g.week_start[t], "target_week": target.week_start, "shop": shop,
                    "horizon": h, "actual": target.present, "required": target.required,
                    "last_week": g.present[t],
                    "naive": planned * (1 - naive_rate),
                    "trailing8": planned * (1 - trailing_rate),
                })
    return pd.DataFrame(rows)


def evaluate(bt):
    methods = ["last_week", "naive", "trailing8"]
    results = []
    print("Mean absolute error, people per day per shop (all origins, horizons 1-8):")
    for m in methods:
        mae = np.mean(np.abs(bt[m] - bt.actual))
        results.append((m, "mae", round(mae, 2)))
        print(f"  {m:<10} {mae:6.1f}")
    print("\nBy horizon (weeks ahead):  " + "  ".join(f"{h:>5}" for h in range(1, HORIZON + 1)))
    for m in methods:
        by_h = bt.groupby("horizon").apply(lambda g: np.mean(np.abs(g[m] - g.actual)), include_groups=False)
        print(f"  {m:<24}" + "  ".join(f"{v:5.1f}" for v in by_h))

    short_actual = bt.actual < bt.required
    print(f"\nUnderstaffed shop-weeks (actual < {MIN_STAFFING_SHARE:.0%} of roster), flagged in advance:")
    for m in methods:
        flagged = bt[m] < bt.required
        hits = (flagged & short_actual).sum()
        false_alarms = (flagged & ~short_actual).sum()
        results += [(m, "understaffed_caught", hits), (m, "understaffed_total", short_actual.sum()),
                    (m, "false_alarms", false_alarms)]
        print(f"  {m:<10} caught {hits}/{short_actual.sum()} ({hits / short_actual.sum():.0%}), "
              f"false alarms {false_alarms}")
    return results


def save(conn, bt):
    with conn:
        with conn.cursor() as cur:
            cur.execute("""
                DROP TABLE IF EXISTS marts.staffing_forecast;
                CREATE TABLE marts.staffing_forecast (
                  origin_week DATE, target_week DATE, shop TEXT, horizon INT,
                  actual NUMERIC(8,1), required NUMERIC(8,1),
                  forecast NUMERIC(8,1), forecast_last_week NUMERIC(8,1))""")
            execute_values(cur, "INSERT INTO marts.staffing_forecast VALUES %s",
                           [(r.origin_week, r.target_week, r.shop, r.horizon, round(r.actual, 1),
                             round(r.required, 1), round(r.naive, 1), round(r.last_week, 1))
                            for r in bt.itertuples()])
    print(f"\nWrote {len(bt):,} forecast rows to marts.staffing_forecast")


def main():
    conn = get_connection()
    try:
        bt = backtest(load_weekly(conn))
        save_evaluation(conn, "staffing_forecast", evaluate(bt))
        save(conn, bt)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
