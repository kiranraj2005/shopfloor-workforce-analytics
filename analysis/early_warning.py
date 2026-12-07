"""Early warning: flag shop/shift weeks with unusually high absence, then MEASURE the alerts
against the absence spikes planted in ground_truth.json.

Three methods are compared:
  naive     alert when the weekly absence rate is above a fixed threshold (10%)
  adjusted  alert when absence is far above what this shop/shift would normally have THIS week:
            expected = (its usual level relative to the plant, from the previous 8 weeks)
                       x (the plant-wide rate this week, which already contains the flu season)
            and "far above" = more than 3 standard errors (binomial), so small groups need
            stronger evidence than large ones.
  corrected the adjusted method, with the standard error widened by the data's own overdispersion:
            real absence varies more than a pure coin-flip model says (the same people are off
            repeatedly; weeks differ in weekday mix). The widening factor is estimated from ALL
            shop/shift weeks (robust spread of the z-scores), never from the planted answers.
The methods only use information available at the end of the week being checked.

Usage:  python3 -m analysis.early_warning
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from psycopg2.extras import execute_values

from pipeline.evaluation import save_evaluation
from pipeline.db import get_connection, read_df

NAIVE_THRESHOLD = 0.10
Z_THRESHOLD = 3.0
BASELINE_WEEKS = 8


def load_weekly(conn):
    df = read_df(conn, """
        SELECT week_start, shop, shift, absent, scheduled - vacation AS planned
        FROM marts.weekly_absence WHERE scheduled - vacation > 0
        ORDER BY shop, shift, week_start""")
    df[["absent", "planned"]] = df[["absent", "planned"]].astype(float)
    df["rate"] = df.absent / df.planned
    return df


def add_expected(df):
    plant = df.groupby("week_start")[["absent", "planned"]].sum()
    df = df.merge(plant, left_on="week_start", right_index=True, suffixes=("", "_plant"))
    # Plant-wide rate this week WITHOUT the cell itself, so a spike cannot raise its own baseline
    df["plant_rate"] = (df.absent_plant - df.absent) / (df.planned_plant - df.planned)
    df["ratio"] = df.rate / df.plant_rate
    # Usual level of this shop/shift relative to the plant: median of the PREVIOUS 8 weeks
    df["usual_ratio"] = (df.groupby(["shop", "shift"]).ratio
                           .transform(lambda s: s.shift(1).rolling(BASELINE_WEEKS, min_periods=4).median()))
    df["expected"] = df.usual_ratio * df.plant_rate
    df["z"] = (df.absent - df.planned * df.expected) / np.sqrt(df.planned * df.expected * (1 - df.expected))
    df = df.dropna(subset=["z"]).copy()
    # Overdispersion: robust standard deviation of all z-scores (MAD x 1.4826); 1.0 would mean "pure binomial"
    dispersion = 1.4826 * np.median(np.abs(df.z - df.z.median()))
    df["z_corrected"] = (df.z - df.z.median()) / dispersion
    df.attrs["dispersion"] = dispersion
    return df


def planted_spikes():
    truth = json.loads(Path("data/raw/ground_truth.json").read_text())
    return {(pd.Timestamp(s["week"].split("/")[0]).date(), s["shop"], s["shift"])
            for s in truth["absence_spikes"]}


def score(name, alerts, truth, checkable):
    found = {k for k in alerts if k in truth}
    truth_in_scope = {k for k in truth if k in checkable}
    false_alarms = len(alerts) - len(found)
    print(f"{name:<10} alerts {len(alerts):>3}  planted spikes found {len(found)}/{len(truth_in_scope)}  "
          f"false alarms {false_alarms}")
    return [(name, "alerts", len(alerts)), (name, "spikes_found", len(found)),
            (name, "spikes_planted", len(truth_in_scope)), (name, "false_alarms", false_alarms)]


def main():
    conn = get_connection()
    try:
        df = add_expected(load_weekly(conn))
        key = lambda r: (r.week_start, r.shop, r.shift)
        checkable = {key(r) for r in df.itertuples()}
        truth = planted_spikes()

        naive = {key(r) for r in df.itertuples() if r.rate > NAIVE_THRESHOLD}
        adjusted = {key(r) for r in df[df.z > Z_THRESHOLD].itertuples()}
        alerts_df = df[df.z_corrected > Z_THRESHOLD]
        corrected = {key(r) for r in alerts_df.itertuples()}

        print(f"Checked {len(checkable):,} shop/shift weeks against {len(truth)} planted spikes")
        print(f"Overdispersion factor estimated from the data: {df.attrs['dispersion']:.2f}\n")
        results = (score("naive", naive, truth, checkable)
                   + score("adjusted", adjusted, truth, checkable)
                   + score("corrected", corrected, truth, checkable)
                   + [("corrected", "overdispersion", round(df.attrs["dispersion"], 3))])
        missed = sorted(truth - corrected)
        if missed:
            print("\nMissed by the corrected method:", missed)

        with conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DROP TABLE IF EXISTS marts.absence_alerts;
                    CREATE TABLE marts.absence_alerts (
                      week_start DATE, shop TEXT, shift TEXT,
                      absence_rate NUMERIC(6,4), expected_rate NUMERIC(6,4), z_score NUMERIC(6,2))""")
                execute_values(cur, "INSERT INTO marts.absence_alerts VALUES %s",
                               [(r.week_start, r.shop, r.shift, round(r.rate, 4), round(r.expected, 4),
                                 round(r.z_corrected, 2)) for r in alerts_df.itertuples()])
        save_evaluation(conn, "early_warning", results)
        print(f"\nWrote {len(alerts_df)} alerts to marts.absence_alerts")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
