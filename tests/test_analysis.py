"""Tests for the analysis methods on small hand-made data (no database needed)."""
import numpy as np
import pandas as pd

from analysis.early_warning import add_expected, Z_THRESHOLD
from analysis.staffing_forecast import backtest


def make_weekly(spike=None, plant_wave_weeks=()):
    """6 shop/shift groups x 30 weeks, 1,000 planned days each, ~5% absence with small noise."""
    rng = np.random.default_rng(0)
    rows = []
    for g in range(6):
        for w in range(30):
            rate = 0.05 + rng.normal(0, 0.003)
            if w in plant_wave_weeks:
                rate += 0.04                       # flu wave: the whole plant goes up together
            if spike == (g, w):
                rate += 0.10                       # one group, one week
            rows.append({"week_start": pd.Timestamp("2025-01-06") + pd.Timedelta(weeks=w),
                         "shop": f"S{g}", "shift": "A", "planned": 1000.0, "absent": round(rate * 1000)})
    df = pd.DataFrame(rows)
    df["rate"] = df.absent / df.planned
    return df


def alerts(df):
    out = add_expected(df)
    return {(r.shop, r.week_start) for r in out[out.z_corrected > Z_THRESHOLD].itertuples()}


def test_local_spike_is_flagged():
    df = make_weekly(spike=(2, 20))
    assert ("S2", pd.Timestamp("2025-01-06") + pd.Timedelta(weeks=20)) in alerts(df)


def test_plant_wide_wave_alone_raises_no_alert():
    """A flu wave hits every group equally: that is the season, not a local problem."""
    df = make_weekly(plant_wave_weeks=range(12, 16))
    assert alerts(df) == set()


def make_shop_weeks(n=20):
    weeks = [pd.Timestamp("2025-01-06") + pd.Timedelta(weeks=w) for w in range(n)]
    df = pd.DataFrame({"week_start": weeks, "shop": "Body", "scheduled": 500.0, "vacation": 50.0,
                       "absence_rate": 0.06})
    df["present"] = (df.scheduled - df.vacation) * (1 - df.absence_rate)
    df["required"] = 0.76 * df.scheduled
    return df


def test_forecast_uses_no_future_absence():
    """Changing absence AFTER the origin week must not change forecasts made at that origin."""
    base = backtest(make_shop_weeks())
    changed = make_shop_weeks()
    changed.loc[15:, "absence_rate"] = 0.30
    after = backtest(changed)
    origin = pd.Timestamp("2025-01-06") + pd.Timedelta(weeks=12)
    pick = lambda bt: bt[(bt.origin_week == origin)].sort_values("horizon")["naive"].to_numpy()
    assert np.allclose(pick(base), pick(after))


def test_forecast_uses_the_vacation_plan():
    df = make_shop_weeks()
    df.loc[16, "vacation"] = 200.0                     # a big approved vacation block in week 16
    bt = backtest(df)
    row = bt[(bt.target_week == df.week_start[16]) & (bt.horizon == 4)].iloc[0]
    assert row.naive < row.required                    # flagged as understaffed 4 weeks ahead