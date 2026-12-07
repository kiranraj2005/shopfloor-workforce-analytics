"""Generate a synthetic workforce dataset for a FICTIONAL electric-vehicle plant.

Everything here is invented. The generator plants known patterns (absence peaks, a flu wave,
vacation clusters, early attrition, a problem shop, short absence spikes) and known data errors,
and writes them to ground_truth.json. Later steps can then MEASURE whether the analysis finds them.

Output (data/raw/), shaped like three source systems:
  employees.csv      HR master data, one row per employee
  attendance.csv     time-tracking records, one row per employee and scheduled workday
  requisitions.csv   recruiting, one row per filled position (for time-to-hire)
  ground_truth.json  the planted patterns and errors

Usage:  python3 -m generator.generate            (fixed seed: the same data every time)
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
YEAR = 2025
OUT_DIR = Path("data/raw")

SHOPS = {                      # share of headcount, absence multiplier, attrition multiplier
    "Body":             (0.22, 1.00, 1.0),
    "Paint":            (0.15, 1.45, 1.6),    # the planted "problem shop"
    "General Assembly": (0.33, 1.05, 1.1),
    "Battery":          (0.15, 0.95, 0.9),
    "Logistics":        (0.15, 1.10, 1.2),
}
SHIFTS = {"A": 1.00, "B": 1.05, "C": 1.30}   # early, late, night: absence multiplier
INITIAL_HEADCOUNT = 2700
HIRING_WAVES = {3: 220, 9: 260}              # month -> extra hires
STEADY_HIRES_PER_MONTH = 25

BASE_SICK_RATE = 0.045
WEEKDAY_FACTOR = {0: 1.40, 1: 0.95, 2: 0.90, 3: 0.95, 4: 1.25}   # Mon..Fri
FLU_EXTRA = {1: 0.025, 2: 0.035, 3: 0.010, 12: 0.015}            # month -> extra sick probability
UNEXCUSED_RATE = 0.003
VACATION_DAYS = 30
SHUTDOWN_DAYS = list(pd.date_range(f"{YEAR}-08-04", f"{YEAR}-08-08")) + \
                list(pd.date_range(f"{YEAR}-12-22", f"{YEAR}-12-31"))

ATTRITION_EARLY = 0.040        # monthly probability of leaving in the first 90 days
ATTRITION_LATER = 0.008        # monthly probability afterwards
NO_ONBOARDING_FACTOR = 1.8     # planted: new hires without onboarding training leave more often early

N_SPIKES = 8                   # planted short absence spikes (shop, shift, week)
SPIKE_EXTRA = 0.12


def workdays():
    days = pd.bdate_range(f"{YEAR}-01-01", f"{YEAR}-12-31")
    return days[~days.isin(SHUTDOWN_DAYS)]


def make_employees(rng):
    shop_names = list(SHOPS)
    shop_p = [SHOPS[s][0] for s in shop_names]
    rows = []

    def add(n, hire_dates):
        for hire in hire_dates[:n]:
            rows.append({"shop": rng.choice(shop_names, p=shop_p),
                         "shift": rng.choice(list(SHIFTS)),
                         "hire_date": pd.Timestamp(hire).normalize()})

    # Staff employed on 1 January, hired over the previous 4 years
    start = pd.Timestamp(f"{YEAR}-01-01")
    add(INITIAL_HEADCOUNT, start - pd.to_timedelta(rng.integers(30, 4 * 365, INITIAL_HEADCOUNT), unit="D"))
    # Hires during the year: steady flow plus two hiring waves
    for month in range(1, 13):
        n = STEADY_HIRES_PER_MONTH + HIRING_WAVES.get(month, 0)
        month_days = pd.bdate_range(f"{YEAR}-{month:02d}-01", periods=20)
        add(n, rng.choice(month_days, n))

    emp = pd.DataFrame(rows)
    emp.insert(0, "employee_id", [f"E{i:05d}" for i in range(1, len(emp) + 1)])

    emp["onboarding_training_completed"] = rng.random(len(emp)) < 0.85

    # Attrition: month by month, higher in the first 90 days, in the problem shop and without onboarding
    end = pd.Timestamp(f"{YEAR}-12-31")
    term = []
    for _, e in emp.iterrows():
        left = pd.NaT
        month_start = max(e.hire_date, pd.Timestamp(f"{YEAR}-01-01"))
        while month_start <= end:
            tenure = (month_start - e.hire_date).days
            p = (ATTRITION_EARLY if tenure < 90 else ATTRITION_LATER) * SHOPS[e.shop][2]
            if tenure < 90 and not e.onboarding_training_completed:
                p *= NO_ONBOARDING_FACTOR
            if rng.random() < p:
                left = month_start + pd.Timedelta(days=int(rng.integers(0, 28)))
                break
            month_start += pd.DateOffset(months=1)
        term.append(left if pd.isna(left) or left <= end else pd.NaT)
    emp["termination_date"] = term
    return emp


def plant_spikes(rng, days):
    weeks = sorted(set(days.to_period("W-SUN").astype(str)))
    spikes = []
    for _ in range(N_SPIKES):
        spikes.append({"shop": str(rng.choice(list(SHOPS))),
                       "shift": str(rng.choice(list(SHIFTS))),
                       "week": str(rng.choice(weeks[4:-4])),     # not at the very start or end
                       "extra_sick_probability": SPIKE_EXTRA})
    return spikes


def vacation_plan(rng, days):
    """Each employee: a 2-week summer block (most people), a 1-week block, single days."""
    days = pd.DatetimeIndex(days)
    summer = days[(days.month >= 6) & (days.month <= 8)]
    summer_mondays = summer[summer.day_of_week == 0]
    mondays = days[days.day_of_week == 0]
    plan = set()
    if rng.random() < 0.75:
        start = rng.choice(summer_mondays)
        plan |= set(days[(days >= start)][:10])
    start = rng.choice(mondays)
    plan |= set(days[(days >= start)][:5])
    while len(plan) < VACATION_DAYS:
        plan.add(rng.choice(days))
    return plan


def make_attendance(rng, emp, days, spikes):
    grid = emp[["employee_id", "shop", "shift", "hire_date", "termination_date"]].merge(
        pd.DataFrame({"date": days}), how="cross")
    end = pd.Timestamp(f"{YEAR}-12-31")
    active = (grid.date >= grid.hire_date) & (grid.date <= grid.termination_date.fillna(end))
    grid = grid[active].reset_index(drop=True)

    # Sick probability: base x shop x shift x weekday + flu season + planted spikes
    p = (BASE_SICK_RATE
         * grid.shop.map({s: v[1] for s, v in SHOPS.items()})
         * grid["shift"].map(SHIFTS)
         * grid.date.dt.day_of_week.map(WEEKDAY_FACTOR))
    p = p + grid.date.dt.month.map(FLU_EXTRA).fillna(0)
    week = grid.date.dt.to_period("W-SUN").astype(str)
    for s in spikes:
        hit = (grid.shop == s["shop"]) & (grid["shift"] == s["shift"]) & (week == s["week"])
        p = p + hit * s["extra_sick_probability"]

    vacation = set()
    for e in emp.employee_id:
        vacation |= {(e, d) for d in vacation_plan(rng, days)}
    is_vacation = pd.Series([(e, d) in vacation for e, d in zip(grid.employee_id, grid.date)])

    r = rng.random(len(grid))
    status = np.where(is_vacation, "vacation",
             np.where(r < p, "sick",
             np.where(r < p + UNEXCUSED_RATE, "unexcused", "present")))
    hours = np.where(status == "present", np.round(rng.normal(8.0, 0.4, len(grid)), 2), 0.0)

    return pd.DataFrame({"employee_id": grid.employee_id, "date": grid.date.dt.date,
                         "shift_code": grid["shift"], "status": status, "hours_worked": hours})


def make_requisitions(rng, emp):
    hires = emp[emp.hire_date >= pd.Timestamp(f"{YEAR}-01-01")]
    shop_days = {"Battery": 62, "Paint": 48}        # planted: slower hiring for Battery
    rows = []
    for i, e in enumerate(hires.itertuples(), 1):
        mean = shop_days.get(e.shop, 40)
        days_open = int(np.clip(rng.lognormal(np.log(mean), 0.35), 7, 180))
        rows.append({"requisition_id": f"R{i:05d}", "shop": e.shop,
                     "opened_date": (e.hire_date - pd.Timedelta(days=days_open)).date(),
                     "filled_date": e.hire_date.date(), "employee_id": e.employee_id})
    return pd.DataFrame(rows)


def plant_errors(rng, emp, att):
    """Typical source-system problems, with exact counts for the ground truth."""
    errors = {}
    # 1. Duplicate records (double badge swipe exported twice)
    dup = att.sample(n=1500, random_state=SEED)
    errors["duplicate_records"] = len(dup)
    # 2. Missing shift code
    idx = rng.choice(att.index, 900, replace=False)
    att.loc[idx, "shift_code"] = None
    errors["missing_shift_code"] = len(idx)
    # 3. Attendance after termination (time system not updated)
    leavers = emp.dropna(subset=["termination_date"]).sample(n=60, random_state=SEED)
    after = []
    for e in leavers.itertuples():
        for k in range(1, 4):
            d = (e.termination_date + pd.Timedelta(days=k)).date()
            after.append({"employee_id": e.employee_id, "date": d, "shift_code": e.shift,
                          "status": "present", "hours_worked": 8.0})
    errors["attendance_after_termination"] = len(after)
    # 4. Impossible values: future dates and more than 24 hours
    bad = att.sample(n=40, random_state=SEED + 1).copy()
    bad["date"] = date(YEAR + 2, 1, 15)
    errors["future_dates"] = len(bad)
    hrs = att[att.status == "present"].sample(n=30, random_state=SEED + 2).index
    att.loc[hrs, "hours_worked"] = 25.0
    errors["hours_over_24"] = len(hrs)

    att = pd.concat([att, dup, pd.DataFrame(after), bad], ignore_index=True)
    att = att.sample(frac=1, random_state=SEED).reset_index(drop=True)   # source exports are unordered
    return att, errors


def main():
    rng = np.random.default_rng(SEED)
    days = workdays()
    emp = make_employees(rng)
    spikes = plant_spikes(rng, days)
    att = make_attendance(rng, emp, days, spikes)
    req = make_requisitions(rng, emp)
    att, errors = plant_errors(rng, emp, att)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cols = ["employee_id", "shop", "shift", "hire_date", "termination_date", "onboarding_training_completed"]
    emp.assign(hire_date=emp.hire_date.dt.date, termination_date=emp.termination_date.dt.date)[cols] \
       .to_csv(OUT_DIR / "employees.csv", index=False)
    att.to_csv(OUT_DIR / "attendance.csv", index=False)
    req.to_csv(OUT_DIR / "requisitions.csv", index=False)

    truth = {
        "note": "Synthetic data for a fictional plant. These are the patterns and errors planted on purpose.",
        "seed": SEED, "year": YEAR,
        "patterns": {
            "problem_shop": "Paint (absence x1.45, attrition x1.6)",
            "night_shift_absence_multiplier": SHIFTS["C"],
            "weekday_factor": WEEKDAY_FACTOR,
            "flu_extra_by_month": FLU_EXTRA,
            "early_attrition_monthly": ATTRITION_EARLY, "later_attrition_monthly": ATTRITION_LATER,
            "no_onboarding_early_attrition_multiplier": NO_ONBOARDING_FACTOR,
            "hiring_waves": HIRING_WAVES,
            "slow_hiring": "Battery (mean 62 days), Paint (48), others (40)",
            "shutdown_days": [d.date().isoformat() for d in SHUTDOWN_DAYS],
        },
        "absence_spikes": spikes,
        "data_errors": errors,
    }
    (OUT_DIR / "ground_truth.json").write_text(json.dumps(truth, indent=2))

    print(f"Employees: {len(emp):,} ({emp.termination_date.notna().sum():,} left during {YEAR})")
    print(f"Attendance records: {len(att):,}")
    print(f"Requisitions: {len(req):,}")
    print("Status mix:", att.status.value_counts(normalize=True).round(3).to_dict())
    print("Planted errors:", errors)
    print(f"Planted absence spikes: {len(spikes)}")


if __name__ == "__main__":
    main()
